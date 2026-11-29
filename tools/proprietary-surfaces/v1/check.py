#!/usr/bin/env python3
"""Census proprietary tool surfaces in committed root-declared reference trees."""
from __future__ import annotations

import argparse
import configparser
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
from functools import lru_cache
import fnmatch
import json
from collections import namedtuple
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shlex
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
from evidence_redaction import ShortEvidenceCredentialError, require_evidence_credentials, sanitized

SCHEMA = 'mcpcli-proprietary-surface-census/v1'
PROJECT = re.compile(r'\.(?:cs|fs|vb)proj\Z', re.I)
IDENTITY = re.compile(r'(?:^|[./_-])(?:mcp|cli)(?:[./_-]|$)', re.I)
REGISTRATION = re.compile(r'\b(?:Add\w*Mcp\w*|Map\w*Mcp\w*|With(?:StdioServer|Http)Transport|McpServerTool\w*|McpServerResource\w*|McpServerPrompt\w*)\s*(?:\(|\]|<|>)|\bMcpServer\s*\.\s*Create\s*\(|\bnew\s+(?:[A-Za-z_][\w]*\s*\.\s*)*(?:StdioServerTransport|StreamableHttpServerTransport|SseServerTransport)\s*\(')
COMMAND = re.compile(r'\bSystem\.CommandLine\b')
DOTNET_INVOCATION = re.compile(r"(?<![\w])(?:[\"']dotnet[\"']|dotnet)[ \t]+(?:publish|pack|run)\b")
SHA = re.compile(r'[0-9a-f]{40}\Z')
HASH = re.compile(r'[0-9a-f]{64}\Z')


class CensusError(ValueError):
    """A coverage or metadata failure, safe to retain without source snippets."""

    def __init__(self, message, target=None):
        super().__init__(message)
        self.target = target


class ManifestRows(tuple):
    """Ordered string fields selected from one immutable committed JSON input."""


def require(condition, message):
    if not condition:
        raise CensusError(message)


def safe_path(value):
    require(isinstance(value, str) and bool(value) and not re.search(r'[\x00-\x1f\x7f\\]', value), 'unsafe-path')
    path = PurePosixPath(value)
    require(not path.is_absolute() and all(part not in ('', '.', '..') for part in value.split('/')), 'unsafe-path')
    return value


def safe_label(value):
    """A safe path, optionally behind leading '..' segments that mark a workspace label."""
    require(isinstance(value, str), 'unsafe-path')
    parts = value.split('/')
    depth = next((index for index, part in enumerate(parts) if part != '..'), len(parts))
    safe_path('/'.join(parts[depth:]))
    return value


def nonblank(value):
    return isinstance(value, str) and bool(value.strip()) and not re.search(r'[\x00-\x1f\x7f]', value)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(raw, label):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f'duplicate-json-key:{label}')
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (ValueError, UnicodeError) as error:
        if isinstance(error, CensusError):
            raise
        raise CensusError(f'malformed-json:{label}') from None


@lru_cache(maxsize=1)
def repository_variables():
    """Name the variables Git treats as repository-local; inherited values redirect reads.

    This is the one census Git call that reads no repository or object, so it
    runs without the object-read protections, with no inherited GIT_ variable.
    """
    result = subprocess.run(['git', 'rev-parse', '--local-env-vars'], capture_output=True, check=False,
                            env={key: value for key, value in os.environ.items() if not key.upper().startswith('GIT_')})
    require(result.returncode == 0, 'git-unavailable')
    return frozenset(result.stdout.decode('utf-8', errors='strict').split())


def git(repo, *args, raw=False, input=None):
    # Object reads never fetch or substitute: a partial clone's missing object
    # stays missing on every Git version, replace refs are ignored and inherited
    # repository variables cannot redirect `-C` to another object store.
    environment = {key: value for key, value in os.environ.items() if key not in repository_variables()}
    environment.update({'GIT_NO_LAZY_FETCH': '1', 'GIT_NO_REPLACE_OBJECTS': '1'})
    environment['GIT_ALLOW_PROTOCOL'] = ''  # An empty allow list overrides protocol.<name>.allow and inheritance.
    result = subprocess.run(['git', '-c', 'core.quotePath=false', '-c', 'protocol.allow=never', '-C', str(repo), *args],
                            input=input, capture_output=True, check=False, env=environment)
    require(result.returncode == 0, 'git-object-unavailable')
    return result.stdout if raw else result.stdout.decode('utf-8', errors='strict').strip()


class Tree:
    """Read only committed blobs, never files in an inspected worktree."""

    def __init__(self, repo, revision):
        self.repo, self.revision = Path(repo), revision
        self.entries, self.cache, self.paths = {}, {}, None
        raw = git(repo, 'ls-tree', '-rz', '--full-tree', revision, raw=True)
        for row in raw.split(b'\0'):
            if not row:
                continue
            head, path = row.split(b'\t', 1)
            mode, kind, oid = head.decode().split()
            try:
                path = path.decode('utf-8')
            except UnicodeError:
                raise CensusError('unsafe-path') from None
            safe_path(path)
            self.entries[path] = (mode, kind, oid)

    def blob(self, path):
        require(path in self.entries and self.entries[path][0] in ('100644', '100755'), f'regular-committed-blob-required:{path}')
        if path not in self.cache:
            self.cache[path] = git(self.repo, 'cat-file', 'blob', self.entries[path][2], raw=True)
        return self.cache[path]

    def text(self, path):
        try:
            raw = self.blob(path)
            return raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
        except UnicodeError:
            raise CensusError(f'malformed-text:{path}') from None

    def index(self):
        """Committed directories, plus case-folded entries, directories, gitlinks and links."""
        if self.paths is None:
            directories, folded, folded_directories, unopened = set(), set(), set(), set()
            for path, entry in self.entries.items():
                parts = path.split('/')
                directories.update('/'.join(parts[:end]) for end in range(1, len(parts)))
                folded.add(path.lower())
                folded_directories.update('/'.join(parts[:end]).lower() for end in range(1, len(parts)))
                if entry[0] in ('160000', '120000'):
                    unopened.add(path.lower())  # Gitlinks and links: their targets are not in this tree.
            self.paths = directories, folded, folded_directories, unopened
        return self.paths

    def present(self, inner, directory=False):
        """A committed regular blob or directory at this exact spelling; never the tree root."""
        if directory:
            return inner in self.index()[0]  # A trailing separator names a directory only.
        entry = self.entries.get(inner)
        return entry[0] in REGULAR if entry is not None else inner in self.index()[0]

    def opaque(self, inner):
        """A proper prefix, ignoring case, is a gitlink or link whose contents this tree does not hold."""
        parts = inner.lower().split('/')
        return any('/'.join(parts[:end]) in self.index()[3] for end in range(1, len(parts)))

    def absent(self, inner):
        """No committed entry or directory matches, ignoring case; a path below a gitlink or link is unknown."""
        _, folded, folded_directories, _ = self.index()
        lowered = inner.lower()
        return (bool(inner) and lowered != '.' and lowered not in folded and lowered not in folded_directories
                and not self.opaque(inner))

    def preload(self, paths):
        paths = [p for p in paths if self.entries[p][0] in ('100644', '100755')]
        if not paths:
            return
        output = git(self.repo, 'cat-file', '--batch', raw=True,
                     input=('\n'.join(self.entries[p][2] for p in paths) + '\n').encode())
        offset = 0
        for path in paths:
            end = output.index(b'\n', offset)
            header = output[offset:end].split()
            if len(header) == 2 and header[1] == b'missing':
                offset = end + 1
                continue
            require(len(header) == 3 and header[1] == b'blob', 'git-object-unavailable')
            size = int(header[2])
            offset = end + 1
            self.cache[path] = output[offset:offset + size]
            offset += size + 1


def declarations(parent):
    require('.gitmodules' in parent.entries, 'root-declarations-missing')
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        parser.read_string(parent.text('.gitmodules'))
    except configparser.Error:
        raise CensusError('malformed-root-declarations') from None
    roots = {}
    for section in parser.sections():
        require(re.fullmatch(r'submodule "[^"\r\n]+"', section) is not None, 'malformed-root-declarations')
        path = safe_path(parser.get(section, 'path', fallback=''))
        require(path not in roots and nonblank(parser.get(section, 'url', fallback='')), 'malformed-root-declarations')
        entry = parent.entries.get(path)
        require(entry is not None and entry[:2] == ('160000', 'commit'), f'root-gitlink-missing:{path}')
        require(not any(path.startswith(other + '/') or other.startswith(path + '/') for other in roots), 'overlapping-root-declarations')
        roots[path] = entry[2]
    require(bool(roots), 'root-declarations-empty')
    gitlinks = {p for p, entry in parent.entries.items() if entry[0] == '160000'}
    require(gitlinks == set(roots), 'undeclared-root-gitlink')
    return dict(sorted(roots.items()))


REGULAR = ('100644', '100755')
Substitution = namedtuple('Substitution', 'base tree resolution repository commit gitlink')


def submodule_urls(tree):
    """Map each declared submodule path to its URL list; malformed declarations map nothing.

    As in declarations(), every section must be `submodule "<name>"` with a safe
    path; any other section or path makes the whole declaration unusable.
    """
    try:
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        parser.read_string(tree.text('.gitmodules'))
        modules = {}
        for section in parser.sections():
            require(re.fullmatch(r'submodule "[^"\r\n]+"', section) is not None, 'malformed-nested-declarations')
            path = safe_path(parser.get(section, 'path', fallback=''))
            modules.setdefault(path, []).append(parser.get(section, 'url', fallback=None))
        return modules
    except (CensusError, configparser.Error):
        return {}


def remote_identity(url):
    """Compare remotes as declared text: trim one '/' and one '.git'; only the host ignores case."""
    if not nonblank(url) or url in ('.', '..') or url.startswith(('./', '../')):
        return None  # Relative URLs depend on a superproject remote and never match.
    url = url[:-1] if url.endswith('/') else url
    url = url[:-4] if url.endswith('.git') else url
    match = re.fullmatch(r'([A-Za-z][A-Za-z0-9+.-]*://)([^/?#]*)(.*)', url, re.S)
    if match:
        userinfo, at, host = match[2].rpartition('@')
        return match[1] + userinfo + at + host.lower() + match[3]
    match = re.fullmatch(r'([^@/:]+@)?([^/:]+):(.*)', url, re.S)
    if match and len(match[2]) > 1:
        return (match[1] or '') + match[2].lower() + ':' + match[3]
    return url


class Workspace:
    """Committed root declarations whose checkouts supply Git objects; nothing is fetched or checked out."""

    def __init__(self, path, parent, roots):
        self.path, self.parent, self.roots, self.trees = Path(path), parent, roots, {}
        urls = submodule_urls(parent)
        self.identities = {root: remote_identity((urls.get(root) or [None])[0]) for root in roots}

    def checkout(self, repository):
        location = self.path / repository
        require(location.is_dir() and not any(p.is_symlink() for p in [location, *list(location.parents)[:len(PurePosixPath(repository).parts) - 1]]), 'reference-root-unavailable-or-linked')
        # Refuse Git's upward repository discovery for an uninitialized root.
        require(not git(location, 'rev-parse', '--show-prefix'), 'reference-root-uninitialized')
        return location

    def tree(self, repository, commit):
        """Read one commit from a root checkout's own object store, caching success or failure."""
        key = (repository, commit)
        if key not in self.trees:
            try:
                location = self.checkout(repository)
                require(git(location, 'cat-file', '-t', commit) == 'commit', 'reference-pin-not-commit')
                self.trees[key] = Tree(location, commit)
            except CensusError as error:
                self.trees[key] = CensusError(str(error))
        if isinstance(self.trees[key], CensusError):
            raise CensusError(str(self.trees[key]))
        return self.trees[key]


class Refusal:
    """Build a coverage error naming the declaring metadata file and the refused label."""

    def __init__(self, rule, current, target):
        self.rule, self.current, self.target = rule, current, target

    def __call__(self, rule=None):
        return CensusError(f'{rule or self.rule}:{self.current}', target=self.target)

    def require(self, condition, rule=None):
        if not condition:
            raise self(rule)


class Resolver:
    """Map inspected-root labels to committed blobs, crossing at most one tree boundary.

    Labels are paths relative to the inspected root. A leading '..' marks a
    workspace path; a path under a nested gitlink names that nested commit.
    """

    def __init__(self, workspace, repository, tree):
        self.workspace, self.repository, self.tree = workspace, repository, tree
        self.gitlinks = sorted(p for p, entry in tree.entries.items() if entry[0] == '160000')
        self.locations, self.reads, self.modules = {}, {}, None

    @staticmethod
    def escaping(label):
        return label == '..' or label.startswith('../')

    def nested(self, label):
        return next((g for g in self.gitlinks if label == g or label.startswith(g + '/')), None)

    def canonical_label(self, label):
        """Spell each workspace path once, relative to the inspected root."""
        if self.repository is None or not self.escaping(label):
            return label
        target = posixpath.normpath(self.repository + '/' + label)
        if target.startswith(self.repository + '/'):
            return target[len(self.repository) + 1:]
        # The inspected root directory itself and paths above the parent keep their escape.
        return label if target == self.repository or self.escaping(target) else posixpath.relpath(target, self.repository)

    def local(self, label):
        return not self.escaping(label) and self.nested(label) is None

    def substitution(self, label):
        return self.locations[label][2] if label in self.locations else None

    def blob(self, label):
        """Read a local blob, or a substituted blob with its exact provenance."""
        if label not in self.locations:
            return self.tree.blob(label)
        tree, inner, substitution = self.locations[label]
        try:
            raw = tree.blob(inner)
        except CensusError:
            # The pinned tree names this blob, but its object store lacks it.
            raise CensusError(f'{substitution.resolution}-object-unavailable:{label}', target=label) from None
        record = {'requested': label, 'resolution': substitution.resolution, 'repository': substitution.repository,
                  'commit': substitution.commit, 'path': inner, 'sha256': digest(raw)}
        if substitution.gitlink:
            record['nestedGitlink'] = substitution.gitlink
        self.reads[canonical(record)] = record
        return raw

    def text(self, label):
        if label not in self.locations:
            return self.tree.text(label)
        raw = self.blob(label)
        try:
            return raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
        except UnicodeError:
            raise CensusError(f'malformed-text:{label}') from None

    def provenance(self):
        return sorted(self.reads.values(), key=lambda record: (record['requested'], canonical(record)))

    # Guard proofs model the parent workspace CI builds from: the parent tree,
    # with each root reference checked out at its pin and no nested gitlink
    # initialized. They read tree entries only, never blob content.
    def present(self, label, substitution, directory=False):
        """Prove Exists() true: a committed regular blob or directory at this exact spelling."""
        if re.search(r'[*?]', label):
            return False
        if substitution is not None:
            # One hop: only a workspace root checked out at its pin; CI never opens a nested commit.
            return (substitution.resolution == 'workspace' and label.startswith(substitution.base + '/')
                    and substitution.tree.present(label[len(substitution.base) + 1:], directory))
        if self.local(label):
            return self.tree.present(label, directory)
        if not self.escaping(label) or self.workspace is None:
            return False  # Paths under a nested gitlink are absent from non-recursive checkouts.
        target = posixpath.normpath(self.repository + '/' + label)
        root = next((r for r in self.workspace.roots if target.startswith(r + '/')), None)
        if self.escaping(target) or root is None:
            return False  # Above the parent root, a tree root itself, or outside every root.
        try:
            return self.workspace.tree(root, self.workspace.roots[root]).present(target[len(root) + 1:], directory)
        except CensusError:
            return False

    def absent(self, label, substitution):
        """Prove Exists() false: no case-insensitive match in any tree a build could read there."""
        if re.search(r'[*?]', label):
            return False
        if substitution is not None:
            # A path outside the substituted tree is a second hop and proves nothing.
            return label.startswith(substitution.base + '/') and substitution.tree.absent(label[len(substitution.base) + 1:])
        if self.local(label):
            return self.tree.absent(label)
        if not self.escaping(label):
            # A nested path is absent everywhere only when its exact nested commit lacks it.
            try:
                tree, inner, _ = self.locate(label, None, Refusal('unsafe-import-path', '', label))
            except CensusError:
                return False
            return tree.absent(inner)
        if self.workspace is None:
            return False
        target = posixpath.normpath(self.repository + '/' + label)
        if self.escaping(target):
            return False  # Above the parent root.
        root = next((r for r in self.workspace.roots if target == r or target.startswith(r + '/')), None)
        if root is None:
            # The parent tree records every root as a gitlink, so a case variant of a root is unknown.
            return self.workspace.parent.absent(target)
        try:
            return self.workspace.tree(root, self.workspace.roots[root]).absent(target[len(root) + 1:])
        except CensusError:
            return False

    def locate(self, label, substitution, refusal):
        """Return the tree, in-tree path and substitution holding one cross-tree label."""
        if substitution is not None:
            if not (label == substitution.base or label.startswith(substitution.base + '/')):
                raise refusal()  # The single permitted hop is already used.
            tree, inner = substitution.tree, label[len(substitution.base) + 1:]
        elif self.escaping(label):
            refusal.require(self.workspace is not None)
            target = posixpath.normpath(self.repository + '/' + label)
            refusal.require(not self.escaping(target))  # Above the parent root.
            root = next((r for r in self.workspace.roots if target == r or target.startswith(r + '/')), None)
            if root is None:
                return None, target, None  # A parent-tree path outside every root is never read.
            try:
                tree = self.workspace.tree(root, self.workspace.roots[root])
            except CensusError:
                raise refusal('workspace-object-unavailable') from None
            inner = target[len(root) + 1:]
            substitution = Substitution(posixpath.relpath(root, self.repository), tree, 'workspace', root, self.workspace.roots[root], None)
        else:
            gitlink = self.nested(label)
            if self.modules is None:
                self.modules = submodule_urls(self.tree)
            urls = self.modules.get(gitlink, [])
            identity = remote_identity(urls[0]) if len(urls) == 1 else None
            roots = [] if identity is None or self.workspace is None else [
                root for root, value in self.workspace.identities.items() if value == identity]
            refusal.require(len(roots) == 1, 'nested-pin-unresolvable')
            commit = self.tree.entries[gitlink][2]
            try:
                tree = self.workspace.tree(roots[0], commit)
            except CensusError:
                raise refusal('nested-object-unavailable') from None
            inner = label[len(gitlink) + 1:]
            substitution = Substitution(gitlink, tree, 'nested', roots[0], commit, gitlink)
        # A gitlink inside the substituted tree would be a second hop.
        refusal.require(not any(entry[0] == '160000' and (inner == p or inner.startswith(p + '/'))
                                for p, entry in tree.entries.items()))
        return tree, inner, substitution

    def matches(self, label, substitution, rule, current):
        """Resolve a cross-tree literal or glob; return (labels, absent literal)."""
        refusal = Refusal(rule, current, label)
        parts = label.split('/')
        wildcard = next((index for index, part in enumerate(parts) if re.search(r'[*?]', part)), None)
        directory = '/'.join(parts[:wildcard]) if wildcard is not None else label
        tree, inner, substitution = self.locate(directory, substitution, refusal)
        if tree is None:
            refusal.require(wildcard is None)  # Parent-tree directories are never listed.
            # Parent-tree blobs are never read. Exists() is also true for a directory, and a
            # case variant, a link-traversing path or the parent root itself is no absent file.
            refusal.require(self.workspace.parent.absent(inner))
            return [], True
        if wildcard is None:
            entry = tree.entries.get(inner)
            if entry is None:
                # A directory, the tree root, a case variant or a link-traversing path is no absent file.
                refusal.require(tree.absent(inner))
                return [], True
            refusal.require(entry[0] in REGULAR)
            found = [inner]
        else:
            pattern = (inner + '/' if inner else '') + '/'.join(parts[wildcard:])
            refusal.require(not glob_crosses_gitlink(tree, pattern))
            found = sorted(p for p, entry in tree.entries.items() if entry[0] in REGULAR and msbuild_glob(p, pattern))
        labels = []
        for path in found:
            resolved = substitution.base + '/' + path
            self.locations[resolved] = (tree, path, substitution)
            labels.append(resolved)
        return labels, False


def descriptor(value):
    require(isinstance(value, dict) and set(value) == {'repository', 'path', 'kind', 'identity'}, 'invalid-surface-binding')
    safe_path(value['repository'])
    safe_path(value['path'])
    require(value['kind'] in ('project', 'publication', 'configuration', 'source'), 'invalid-surface-kind')
    require(nonblank(value['identity']), 'invalid-surface-identity')
    return tuple(value[k] for k in ('repository', 'path', 'kind', 'identity'))


def validate_allowance(entry, roots):
    require(isinstance(entry, dict), 'invalid-allowance')
    descriptor(entry.get('surface'))
    require(entry['surface']['repository'] in roots, 'allowance-root-unapproved')
    require(all(nonblank(entry.get(k)) for k in ('row', 'classification', 'owner', 'reason')), 'invalid-allowance')
    require(isinstance(entry.get('signals'), list) and entry['signals'] and all(nonblank(s) for s in entry['signals']), 'invalid-allowance-signals')
    require(len(entry['signals']) == len(set(entry['signals'])), 'duplicate-allowance-signal')
    if 'sourcePrefix' in entry:
        prefix = safe_path(entry['sourcePrefix'])
        require(prefix == str(PurePosixPath(entry['surface']['path']).parent)
                and isinstance(entry.get('sources'), list) and bool(entry['sources']), 'invalid-source-closure')
        paths = [source.get('path') for source in entry['sources'] if isinstance(source, dict)]
        require(len(paths) == len(entry['sources']) and len(set(paths)) == len(paths)
                and all(isinstance(path, str) and (entry.get('compilationClosure') is True or path.startswith(prefix + '/')) for path in paths), 'invalid-source-closure')
    for source in entry.get('sources', []):
        require(isinstance(source, dict) and set(source) == {'path', 'sha256'}, 'invalid-source-binding')
        # Only a compilation closure names cross-tree members, by their requested labels.
        (safe_label if 'sourcePrefix' in entry and entry.get('compilationClosure') is True else safe_path)(source['path'])
        require(HASH.fullmatch(source['sha256']) is not None, 'invalid-source-binding')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def validate_root(row, roots):
    require(isinstance(row, dict) and set(row) == {'repository', 'gitlink', 'classification', 'owner'}
            and nonblank(row.get('classification')) and nonblank(row.get('owner')), 'invalid-root-provenance')
    path = safe_path(row.get('repository'))
    require(path not in roots
            and not any(path.startswith(other + '/') or other.startswith(path + '/') for other in roots)
            and isinstance(row.get('gitlink'), str) and SHA.fullmatch(row['gitlink']) is not None,
            'invalid-root-provenance')
    return path


def validate_approval_evidence(workspace, amendment, receipt, authorities):
    """Require an affirmative receipt bound to the exact mutation scope."""
    require(isinstance(receipt, dict) and receipt.get('decision') == 'approved'
            and receipt.get('owner') == amendment['approval']['owner'], 'amendment-evidence-not-approved')
    base_operations = ('addAllowances', 'removeAllowances', 'addExceptions', 'removeExceptions', 'addExclusions')
    all_operations = (*base_operations, 'addRoots')
    if receipt.get('schema') == 'mcpcli-census-amendment-approval/v2':
        authorization = receipt.get('authorization')
        require(isinstance(authorization, dict)
                and ('addRoots' in amendment) == ('addRoots' in authorization), 'amendment-authorization-scope-mismatch')
        operations = all_operations if 'addRoots' in amendment else base_operations
        require(set(authorization) == set(operations)
                and canonical(authorization) == canonical({key: amendment.get(key, []) for key in operations}), 'amendment-authorization-scope-mismatch')
        bindings = receipt.get('authority')
        require(isinstance(bindings, list) and bool(bindings), 'amendment-authority-missing')
        for binding in receipt['authority']:
            require(isinstance(binding, dict) and set(binding) == {'path', 'sha256'}, 'invalid-amendment-authority')
            safe_path(binding['path'])
            require(isinstance(binding['sha256'], str) and HASH.fullmatch(binding['sha256']) is not None,
                    'invalid-amendment-authority')
            # A receipt cannot nominate a new authority. Only immutable baseline
            # provenance and previously validated receipts belong to this lineage.
            require((binding['path'], binding['sha256']) in authorities, 'untrusted-amendment-authority')
            authority = authorities[(binding['path'], binding['sha256'])]
            require(authority.get('decision') == 'approved', 'invalid-amendment-authority')
        return
    # The original receipt is retained byte-for-byte. Its historical format
    # authorizes only the named fixture and its exact inspected directory bytes.
    require(receipt.get('schema') == 'mcpcli-census-amendment-approval/v1'
            and isinstance(receipt.get('fixtures'), list) and bool(receipt['fixtures'])
            and all(not amendment.get(key, []) for key in all_operations[1:])
            and 'addRoots' not in amendment, 'amendment-authorization-scope-mismatch')
    for entry in amendment['addAllowances']:
        surface = entry.get('surface', {})
        fixtures = [fixture for fixture in receipt['fixtures'] if fixture.get('repository') == surface.get('repository')
                    and fixture.get('project') == surface.get('path')]
        require(len(fixtures) == 1, 'amendment-authorization-scope-mismatch')
        fixture = fixtures[0]
        require(SHA.fullmatch(fixture.get('gitlink', '')) is not None, 'amendment-authorization-scope-mismatch')
        project = safe_path(fixture['project'])
        closure = fixture.get('sourceClosure', {})
        require(entry.get('sourcePrefix') == closure.get('prefix')
                and canonical(entry.get('sources')) == canonical(closure.get('sources'))
                and 'compilationClosure' not in entry, 'amendment-authorization-scope-mismatch')
        tree = Tree(workspace / safe_path(fixture['repository']), fixture['gitlink'])
        # No workspace context: a cross-tree path in fixture metadata is refused,
        # so policy loading fails closed instead of reading current pins.
        values, _, _, _ = project_metadata(tree, project, metadata_files(tree))
        authorized = {('project', PurePosixPath(project).stem)}
        for name, prefix in [('PackageId', 'package:'), ('ToolCommandName', 'tool:'), ('ContainerRepository', 'container:')]:
            authorized.update(('publication', prefix + value) for value in values.get(name, set()))
        require((surface.get('kind'), surface.get('identity')) in authorized, 'amendment-authorization-scope-mismatch')


def load_policy(workspace, parent, baseline_path, index_path, today):
    baseline_raw = baseline_path.read_bytes()
    policy = json_bytes(baseline_raw, 'baseline')
    require(isinstance(policy, dict) and set(policy) == {'schema', 'version', 'roots', 'allowances', 'exclusions', 'exceptions', 'provenance', 'toolIdentities'} and policy.get('schema') == SCHEMA and policy.get('version') == '1.0.0', 'invalid-baseline-version')
    for field in ('roots', 'allowances', 'exclusions', 'exceptions', 'provenance', 'toolIdentities'):
        require(isinstance(policy.get(field), list), f'invalid-baseline-{field}')
    roots = {}
    for row in policy['roots']:
        roots[validate_root(row, roots)] = row
    require(bool(roots), 'invalid-root-provenance')
    require(bool(policy['provenance']), 'missing-source-provenance')
    for source in policy['provenance']:
        require(isinstance(source, dict) and set(source) == {'path', 'sha256'}, 'invalid-source-provenance')
        safe_path(source['path'])
        require(HASH.fullmatch(source['sha256']) is not None and digest(parent.blob(source['path'])) == source['sha256'], 'source-provenance-mismatch')
    authorities = {}
    for binding in policy['provenance']:
        raw = parent.blob(binding['path'])
        if not raw.lstrip().startswith(b'{'):
            continue
        source = json_bytes(raw, binding['path'])
        if isinstance(source, dict) and source.get('decision') == 'approved':
            revisions = source.get('source_revisions')
            require(isinstance(revisions, dict) and revisions
                    and revisions == {key: row['gitlink'] for key, row in roots.items()},
                    'invalid-inventory-authority-scope')
            authorities[(binding['path'], binding['sha256'])] = source
    amendments = json_bytes(index_path.read_bytes(), 'amendment-index')
    require(isinstance(amendments, list), 'invalid-amendment-index')
    previous, version = digest(baseline_raw), policy['version']
    applied = []
    for item in amendments:
        require(isinstance(item, dict) and set(item) == {'path', 'sha256'}, 'invalid-amendment-index')
        safe_path(item['path'])
        require(HASH.fullmatch(item['sha256']) is not None, 'invalid-amendment-hash')
        file = baseline_path.parent / item['path']
        require(not file.is_symlink() and file.is_file(), 'amendment-file-missing')
        raw = file.read_bytes()
        require(digest(raw) == item['sha256'], 'amendment-hash-mismatch')
        amendment = json_bytes(raw, item['path'])
        required_keys = {
            'schema', 'fromVersion', 'toVersion', 'previousSha256', 'approval',
            'addAllowances', 'removeAllowances', 'addExceptions', 'removeExceptions'}
        require(isinstance(amendment, dict) and required_keys <= set(amendment) <= (required_keys | {'addExclusions', 'addRoots'}), 'invalid-amendment')
        target = amendment['toVersion']
        require(amendment['schema'] == SCHEMA and amendment['fromVersion'] == version
                and re.fullmatch(r'1\.0\.[1-9][0-9]*', str(target)) is not None
                and int(target.split('.')[-1]) == int(version.split('.')[-1]) + 1
                and amendment['previousSha256'] == previous, 'amendment-chain-mismatch')
        approval = amendment['approval']
        require(isinstance(approval, dict) and all(nonblank(approval.get(k)) for k in ('owner', 'reason', 'decision', 'date'))
                and approval['decision'] in ('approved', 'approved option A'), 'invalid-amendment-approval')
        try:
            require(date.fromisoformat(approval['date']).isoformat() == approval['date'], 'invalid-amendment-approval')
        except ValueError:
            raise CensusError('invalid-amendment-approval') from None
        binding = approval.get('evidence')
        require(isinstance(binding, dict) and set(binding) == {'path', 'sha256'}, 'invalid-amendment-approval')
        safe_path(binding['path'])
        evidence = workspace / binding['path']
        require(not evidence.is_symlink() and evidence.is_file()
                and HASH.fullmatch(binding['sha256']) is not None
                and digest(evidence.read_bytes()) == binding['sha256'], 'amendment-approval-mismatch')
        require(all(isinstance(amendment.get(k, []), list) for k in ('addAllowances', 'removeAllowances', 'addExceptions', 'removeExceptions', 'addExclusions', 'addRoots')), 'invalid-amendment')
        receipt = json_bytes(evidence.read_bytes(), binding['path'])
        if isinstance(receipt, dict) and receipt.get('schema') == 'mcpcli-census-amendment-approval/v1':
            require(binding['path'] in parent.entries and digest(parent.blob(binding['path'])) == binding['sha256'],
                    'legacy-amendment-evidence-not-committed')
            registry_path = baseline_path.with_name('legacy-receipts.json')
            require(registry_path.is_file() and not registry_path.is_symlink(), 'legacy-receipt-registry-required')
            registry = json_bytes(registry_path.read_bytes(), 'legacy-receipts')
            require(isinstance(registry, dict) and set(registry) == {'schema', 'baselineSha256', 'receipts'}
                    and registry['schema'] == 'mcpcli-census-legacy-receipts/v1'
                    and registry['baselineSha256'] == digest(baseline_raw)
                    and isinstance(registry['receipts'], list), 'invalid-legacy-receipt-registry')
            for retained in registry['receipts']:
                require(isinstance(retained, dict) and set(retained) == {'path', 'sha256'}
                        and isinstance(retained['sha256'], str) and HASH.fullmatch(retained['sha256']) is not None,
                        'invalid-legacy-receipt-registry')
                safe_path(retained['path'])
            require(len({canonical(retained) for retained in registry['receipts']}) == len(registry['receipts']),
                    'invalid-legacy-receipt-registry')
            require(binding in registry['receipts'], 'untrusted-legacy-amendment-evidence')
        validate_approval_evidence(workspace, amendment, receipt, authorities)
        authorities[(binding['path'], binding['sha256'])] = receipt
        for row in amendment.get('addRoots', []):
            roots[validate_root(row, roots)] = row
            policy['roots'].append(row)
        for removed in amendment['removeAllowances']:
            key = descriptor(removed)
            matches = [a for a in policy['allowances'] if descriptor(a.get('surface')) == key]
            require(len(matches) == 1, 'amendment-removal-not-exact')
            policy['allowances'].remove(matches[0])
        for removed in amendment['removeExceptions']:
            key = descriptor(removed)
            matches = [e for e in policy['exceptions'] if descriptor(e.get('surface')) == key]
            require(len(matches) == 1, 'amendment-exception-removal-not-exact')
            policy['exceptions'].remove(matches[0])
        policy['allowances'].extend(amendment['addAllowances'])
        policy['exceptions'].extend(amendment['addExceptions'])
        policy['exclusions'].extend(amendment.get('addExclusions', []))
        applied.append({'path': item['path'], 'sha256': item['sha256'], 'version': target})
        previous, version = item['sha256'], target
    tool_names = set()
    for tool in policy['toolIdentities']:
        require(isinstance(tool, dict) and set(tool) == {'identity', 'classification', 'row', 'owner', 'reason'}
                and all(nonblank(tool[k]) for k in tool), 'invalid-tool-identity')
        require(tool['identity'].lower() not in tool_names, 'duplicate-tool-identity')
        tool_names.add(tool['identity'].lower())
    allowed = {}
    for entry in policy['allowances']:
        validate_allowance(entry, roots)
        key = descriptor(entry['surface'])
        require(key not in allowed, 'duplicate-allowance')
        allowed[key] = entry
    exclusions = []
    for item in policy['exclusions']:
        require(isinstance(item, dict) and set(item) - {'sourceRevision'} in ({'repository', 'prefix', 'row', 'classification', 'owner', 'reason'},
                {'repository', 'prefix', 'row', 'classification', 'owner', 'reason', 'scope', 'sha256'},
                {'repository', 'prefix', 'row', 'classification', 'owner', 'reason', 'scope', 'sha256', 'additionalSha256'}), 'invalid-exclusion')
        if 'sourceRevision' in item:
            require(item.get('scope') == 'file' and isinstance(item['sourceRevision'], str)
                    and SHA.fullmatch(item['sourceRevision']) is not None, 'invalid-exclusion-source-revision')
        if 'scope' in item:
            require(item['scope'] == 'file' and HASH.fullmatch(item['sha256']) is not None, 'invalid-exclusion')
            extra_hashes = item.get('additionalSha256', [])
            require(isinstance(extra_hashes, list) and all(isinstance(value, str) and HASH.fullmatch(value) for value in extra_hashes)
                    and len(set([item['sha256'], *extra_hashes])) == len(extra_hashes) + 1, 'invalid-exclusion')
        require(item['repository'] in roots and all(nonblank(item[k]) for k in ('row', 'classification', 'owner', 'reason')), 'invalid-exclusion')
        safe_path(item['prefix'])
        require(item not in exclusions, 'duplicate-exclusion')
        exclusions.append(item)
    exceptions = {}
    for entry in policy['exceptions']:
        require(isinstance(entry, dict) and set(entry) == {'surface', 'owner', 'reason', 'expires'}, 'invalid-exception')
        key = descriptor(entry['surface'])
        require(key[0] in roots and key not in exceptions and nonblank(entry['owner']) and nonblank(entry['reason']), 'invalid-exception')
        try:
            expiry = date.fromisoformat(entry['expires'])
            require(expiry.isoformat() == entry['expires'], 'invalid-exception-expiry')
        except (TypeError, ValueError):
            raise CensusError('invalid-exception-expiry') from None
        require(today <= expiry, 'expired-exception')
        exceptions[key] = entry
    return policy, roots, allowed, exclusions, exceptions, {'baselineSha256': digest(baseline_raw), 'version': version, 'amendments': applied}


def xml(text, path):
    require('<!DOCTYPE' not in text.upper() and '<!ENTITY' not in text.upper(), f'unsafe-xml:{path}')
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        raise CensusError(f'malformed-project-metadata:{path}') from None


def local_name(element):
    return element.tag.rsplit('}', 1)[-1]


def resolve_path(base, value):
    require(nonblank(value) and not re.search(r'[\x00-\x1f\x7f]', value), 'unsafe-metadata-path')
    value = value.replace('\\', '/')
    require(not value.startswith('/') and re.match(r'^[A-Za-z]:', value) is None, 'unsafe-metadata-path')
    result = posixpath.normpath(posixpath.join(str(PurePosixPath(base).parent), value))
    safe_path(result)
    return result


PROPERTY_NAMES = {name.lower(): name for name in (
    'OutputType', 'PackAsTool', 'ToolCommandName', 'PackageId', 'AssemblyName',
    'ContainerRepository', 'ContainerRegistry', 'IsPackable', 'TargetName')}
UPWARD_IMPORT = re.compile(
    r'''\$\(\[MSBuild\]::GetPathOfFileAbove\(\s*(["']?)([\w.-]+)\1'''
    r'''(?:\s*,\s*(["']?)(@repo/[^"'(),;]*?)\3)?\s*\)\)''', re.I)


def attribute(element, name):
    return next((value for key, value in element.attrib.items() if key.lower() == name.lower()), None)


def expand_msbuild(value, properties, current, project, *, required=True):
    """Expand local/context properties without invoking an MSBuild evaluator."""
    context = dict(properties)
    context.update({
        'msbuildprojectname': PurePosixPath(project).stem,
        'msbuildprojectdirectory': '@repo/' + str(PurePosixPath(project).parent) + '/',
        'msbuildprojectfullpath': '@repo/' + project,
        'msbuildprojectextension': PurePosixPath(project).suffix,
        'msbuildthisfiledirectory': '@repo/' + (str(PurePosixPath(current).parent) + '/').removeprefix('./'),
        'msbuildthisfilefullpath': '@repo/' + current,
        'msbuildthisfilename': PurePosixPath(current).stem,
    })
    def substitute(text, seen):
        def replace(match):
            key = match[1].lower()
            if key not in context or key in seen:
                return match[0]
            return substitute(context[key], seen | {key})
        return re.sub(r'\$\(([A-Za-z_][\w.]*)\)', replace, text)
    value = substitute(value, set())
    # NormalizePath with literal arguments is path spelling, never invocation
    # of arbitrary property-function code from the inspected repository.
    def normalize(match):
        arguments = re.findall(r"'([^']*)'", match[1])
        remainder = re.sub(r"'[^']*'", '', match[1]).replace(',', '').strip()
        return posixpath.normpath(posixpath.join(*arguments)) if arguments and not remainder else match[0]
    value = re.sub(r"\$\(\[MSBuild\]::NormalizePath\((.*?)\)\)", normalize, value, flags=re.I)
    value = re.sub(r"\$\(\[System\.IO\.Path\]::GetFullPath\('([^']*)'\)\)",
                   lambda match: posixpath.normpath(match[1]), value, flags=re.I)
    upward = UPWARD_IMPORT.fullmatch(value)
    if upward and upward[4] is None:
        # Preserve the declaring file's directory when the lookup is carried in a property.
        value = f"$([MSBuild]::GetPathOfFileAbove('{upward[2]}', '{context['msbuildthisfiledirectory']}'))"
    if required:
        require('$(' not in value, f'unresolved-classification-metadata:{current}')
    return value


def metadata_path(current, raw, expanded):
    if expanded.startswith('@repo/'):
        target = posixpath.normpath(expanded.removeprefix('@repo/').replace('\\', '/'))
        safe_path(target)
        return target
    return resolve_path(current, expanded)


def label_path(base, expanded):
    """Normalize an MSBuild path to an inspected-root label; leading '..' segments mark an escape."""
    if expanded.startswith('@repo/'):
        label = posixpath.normpath(expanded.removeprefix('@repo/').replace('\\', '/'))
    else:
        require(nonblank(expanded) and not re.search(r'[\x00-\x1f\x7f]', expanded), 'unsafe-metadata-path')
        expanded = expanded.replace('\\', '/')
        require(not expanded.startswith('/') and re.match(r'^[A-Za-z]:', expanded) is None, 'unsafe-metadata-path')
        label = posixpath.normpath(posixpath.join(str(PurePosixPath(base).parent), expanded))
    parts = label.split('/')
    depth = next((index for index, part in enumerate(parts) if part != '..'), len(parts))
    if depth < len(parts):
        safe_path('/'.join(parts[depth:]))
    return label


def condition_conjuncts(condition):
    """Split a balanced condition at top-level `and`; [] when a top-level `or` or unbalanced text may bypass it."""
    masked, depth, quote = [], 0, None
    for char in condition:
        if quote:
            quote = None if char == quote else quote
            masked.append(' ')
        elif char in '\'"':
            quote = char
            masked.append(' ')
        elif char == '(':
            depth += 1
            masked.append(' ' if depth > 1 else char)
        elif char == ')':
            depth -= 1
            masked.append(' ' if depth > 0 else char)
            if depth < 0:
                return []
        else:
            masked.append(' ' if depth else char)
    masked = ''.join(masked)
    if quote or depth:
        return []
    operators = list(re.finditer(r'(?<![\w$.])(and|or)(?![\w.])', masked, re.I))
    if any(match[1].lower() == 'or' for match in operators):
        return []
    bounds = [0, *[edge for match in operators for edge in match.span()], len(condition)]
    return [condition[begin:end] for begin, end in zip(bounds[::2], bounds[1::2])]


def exists_arguments(condition):
    """Return Exists() arguments that a condition requires, or [] when a disjunction may bypass them."""
    arguments = []
    for conjunct in condition_conjuncts(condition):
        exists = EXISTS_GUARD.fullmatch(conjunct)  # The guard parser: an argument cannot span quotes.
        if exists and not exists[1]:
            arguments.append(exists[3])
    return arguments


# A guard conjunct is exactly Exists('…') or !Exists('…'); a quoted argument cannot span quotes.
EXISTS_GUARD = re.compile(r'''\s*(!\s*)?Exists\(\s*(["'])([^"']*)\2\s*\)\s*''', re.I)
# An inequality guard conjunct is exactly '$(Prop)' != 'literal'.
INEQUALITY_GUARD = re.compile(r'''\s*(["'])\$\(([A-Za-z_][\w.]*)\)\1\s*!=\s*(["'])([^"']*)\3\s*''')
# Properties expand_msbuild supplies for every document position.
CONTEXT_PROPERTIES = frozenset({'msbuildprojectname', 'msbuildprojectdirectory', 'msbuildprojectfullpath', 'msbuildprojectextension',
                                'msbuildthisfiledirectory', 'msbuildthisfilefullpath', 'msbuildthisfilename'})
PROPERTY_REFERENCE = re.compile(r'\$\(([A-Za-z_][\w.]*)\)')


def literal_item(value):
    """MSBuild splits at ';', trims each item and unescapes %XX: None unless one plain item remains."""
    items = [item.strip() for item in value.split(';') if item.strip()]
    return items[0] if len(items) == 1 and not re.search(r'%[0-9A-Fa-f]{2}', items[0]) else None


@lru_cache(maxsize=2048)
def msbuild_glob_pattern(pattern):
    """MSBuild ** spans zero or more directories; * stays in one segment."""
    expression, index = '', 0
    while index < len(pattern):
        if pattern[index:index + 3] == '**/':
            expression += '(?:[^/]+/)*'
            index += 3
        elif pattern[index:index + 2] == '**':
            expression += '.*'
            index += 2
        elif pattern[index] == '*':
            expression += '[^/]*'
            index += 1
        elif pattern[index] == '?':
            expression += '[^/]'
            index += 1
        else:
            expression += re.escape(pattern[index])
            index += 1
    return re.compile(expression + r'\Z')


def msbuild_glob(path, pattern):
    return msbuild_glob_pattern(pattern).fullmatch(path) is not None


def glob_directory(label):
    """Return the literal directory before a glob's first wildcard segment; '' names the tree root."""
    parts = label.split('/')
    wildcard = next((index for index, part in enumerate(parts) if re.search(r'[*?]', part)), len(parts))
    return '/'.join(parts[:wildcard])


def glob_crosses_gitlink(tree, pattern):
    """A glob can inspect only committed files outside the unopened gitlinks it reaches."""
    directory = glob_directory(pattern)
    segments = pattern.split('/')
    for path, entry in tree.entries.items():
        if entry[0] != '160000' or (directory and not path.startswith(directory + '/')):
            continue
        if '**' in pattern:
            return True
        prefix = path.split('/')
        if len(prefix) <= len(segments) and all(msbuild_glob(name, segment)
                                               for name, segment in zip(prefix, segments)):
            return True
    return False


def metadata_files(tree):
    # Import extensions have no MSBuild semantics. The caller selects imports
    # from every committed blob, and only selected XML is parsed as metadata.
    return {path for path, entry in tree.entries.items() if entry[0] in ('100644', '100755')}


def resolve_upward_import(value, current, metadata_paths, resolver, *, stop_at_root=False):
    """Find the nearest committed match, treating opaque paths as a coverage error."""
    lookup = UPWARD_IMPORT.fullmatch(value.strip())
    refusal = Refusal('unresolved-upward-import', current, value)
    refusal.require(lookup is not None and lookup[4] is not None)
    filename, start = lookup[2], lookup[4]
    refusal.require(filename not in ('.', '..') and not re.search(r'[$*?%]', start))
    directory = posixpath.dirname(label_path(current, start.rstrip('/\\') + '/' + filename)) or '.'
    substitution = resolver.substitution(current)
    while True:
        candidate = resolver.canonical_label(posixpath.normpath(directory + '/' + filename))
        if substitution is None and resolver.local(candidate):
            if candidate in metadata_paths and resolver.tree.entries[candidate][0] in REGULAR:
                return candidate
            Refusal('unavailable-local-import', current, candidate).require(resolver.tree.absent(candidate))
        elif stop_at_root and substitution is None and directory == '..':
            # A guarded GetPathOfFileAbove lookup in a standalone root stops at the
            # inspected root boundary (one step above the root) instead of reading an
            # enclosing workspace file; deeper starts like ../.. remain refused.
            return None
        else:
            found, _ = resolver.matches(candidate, substitution, 'unsafe-import-path', current)
            if found:
                return found[0]
        if resolver.workspace is not None and posixpath.normpath(resolver.repository + '/' + directory) == '.':
            return None  # The declared parent workspace is the outer boundary.
        directory = posixpath.normpath(directory + '/..')


def expanded_values(value, properties, current, project, *, required=True):
    """Retain each local conditional property alternative without executing it."""
    def expand(text, seen):
        require(len(seen) < 128, f'property-expansion-depth:{current}')
        match = next((match for match in re.finditer(r'\$\(([A-Za-z_][\w.]*)\)', text)
                      if match[1].lower() in properties and match[1].lower() not in seen), None)
        if match is None:
            return {expand_msbuild(text, {}, current, project, required=required)}
        key = match[1].lower()
        result = set()
        for choice in sorted(properties[key]):
            expression = re.compile(r'\$\(' + re.escape(key) + r'\)', re.I)
            result.update(expand(expression.sub(lambda match: choice, text), seen | {key}))
            if len(result) > 256:
                require(not required, f'ambiguous-classification-metadata:{current}')
                return {value}
        return result
    return sorted(expand(value, set()))


def project_metadata(tree, path, metadata_paths, errors=None, resolver=None, excluded_files=None):
    """Read props, project and targets in order, retaining conditional branches."""
    resolver = resolver or Resolver(None, None, tree)
    documents, visited, values, references, item_records = [], set(), {}, [], []
    properties = {'assemblyname': {PurePosixPath(path).stem}}
    declared_properties, copy_sources = set(), {}
    # Guard bookkeeping: names whose alternatives are complete at evaluation time,
    # names any Target assigns, and each value's definitions with their proofs.
    certain, target_defined, origins = set(), set(), {}
    doc_guaranteed, doc_modified, doc_opaque = {}, {}, {}

    def settled(text):
        """Every property the text names has complete evaluation-time alternatives."""
        return all((name in certain if name in properties else name in CONTEXT_PROPERTIES) and name not in target_defined
                   for name in {name.lower() for name in PROPERTY_REFERENCE.findall(text)})

    parents = list(reversed(list(PurePosixPath(path).parents)))
    props = [(ancestor / 'Directory.Build.props').as_posix() for ancestor in parents]
    targets = [(ancestor / 'Directory.Build.targets').as_posix() for ancestor in parents]
    props = [p for p in props if p in metadata_paths][-1:]
    targets = [p for p in targets if p in metadata_paths][-1:]
    initial = [p for p in props if p in metadata_paths] + [path] + [p for p in targets if p in metadata_paths]

    def visit(current, inherited_condition=False):
        if (current, inherited_condition) in visited:
            if current not in doc_guaranteed:
                return {}, set(), True  # Cyclic re-entry: treat as opaque so caller clears proofs.
            return doc_guaranteed[current], doc_modified[current], doc_opaque[current]
        visited.add((current, inherited_condition))
        document = xml(resolver.text(current), current)
        documents.append(current)
        # Target properties are assigned at execution time; their names never support a proof.
        target_defined.update(local_name(item).lower() for target in document.iter() if local_name(target).lower() == 'target'
                              for item in target.iter() if item is not target and not list(item))
        # Document-local proven property values (guaranteed if `current` itself executes,
        # derived solely from this document's own unconditional assignments and MSBuild context).
        local_proven, local_exact, local_modified, local_certain, local_opaque = {}, {}, set(), set(), False

        def local_settled(text):
            return all((name in local_certain or name in CONTEXT_PROPERTIES) and name not in target_defined
                       for name in {name.lower() for name in PROPERTY_REFERENCE.findall(text)})

        def exists_guard_truth(guard, base, *, local_only=False):
            """Return True if an Exists/!Exists conjunct is proven true, False if proven false, None if unproven."""
            if not (local_settled(guard[3]) if local_only else settled(guard[3])):
                return None  # A conditionally defined or Target-assigned property may differ.
            alternatives = [literal_item(item) for item in expanded_values(guard[3], properties, current, path, required=False)]
            if not alternatives or None in alternatives or any(re.search(r'[$@%]\(', item) for item in alternatives):
                return None  # A list, or unresolved, item or escaped text, proves nothing.
            try:
                labels = [resolver.canonical_label(label_path(base, item)) for item in alternatives]
            except CensusError:
                return None
            substitution = resolver.substitution(current)
            # A trailing separator makes Exists() true only for a directory.
            if all(resolver.present(label, substitution, item.endswith(('/', '\\')))
                   for label, item in zip(labels, alternatives)):
                return not bool(guard[1])
            if all(resolver.absent(label, substitution) for label in labels):
                return bool(guard[1])
            return None

        def refuted(conditions, base):
            """Prove an element never evaluates: a balanced top-level `and` conjunct is false."""
            for condition in conditions:
                for conjunct in condition_conjuncts(condition):
                    guard = EXISTS_GUARD.fullmatch(conjunct)
                    if guard:
                        if exists_guard_truth(guard, base) is False:
                            return True
                        continue
                    ineq = INEQUALITY_GUARD.fullmatch(conjunct)
                    if ineq:
                        prop = ineq[2].lower()
                        if prop in local_proven and prop not in target_defined and local_proven[prop].lower() == ineq[4].lower():
                            return True
            return False

        def excused(element, enclosing, raw, value):
            """Excuse an absent, otherwise refused import target; never skip or reclassify content."""
            # Import and ImportGroup conditions resolve relative paths from the declaring file.
            conditions = [condition for condition in (attribute(element, 'Condition'),
                          enclosing[1] if enclosing[0] == 'importgroup' else None) if condition is not None]
            if refuted(conditions, current):
                return True
            # A carried guard: every definition producing this exact value is proven unreachable.
            carried = re.fullmatch(r'\s*\$\(([A-Za-z_][\w.]*)\)\s*', raw)
            proofs = origins.get(carried[1].lower(), {}).get(value) if carried else None
            return bool(proofs) and all(proofs)

        def import_optional(element, label):
            # An absent path is optional only when a required Exists() names it exactly.
            for argument in exists_arguments(attribute(element, 'Condition') or ''):
                alternatives = [literal_item(item) for item in expanded_values(argument, properties, current, path, required=False)]
                alternatives = [] if None in alternatives else alternatives  # A list or escaped argument names nothing.
                try:
                    if alternatives and all('$(' not in item and resolver.canonical_label(label_path(current, item)) == label
                                            for item in alternatives):
                        return True
                except CensusError:
                    continue
            return False

        def invalidate_all():
            nonlocal local_opaque
            local_proven.clear()
            local_exact.clear()
            local_certain.clear()
            local_opaque = True

        def apply_import_effects(imp_modified, imp_opaque):
            if imp_opaque:
                invalidate_all()
            else:
                local_modified.update(imp_modified)
                for key in imp_modified:
                    local_proven.pop(key, None)
                    local_exact.pop(key, None)
                    local_certain.discard(key)

        def inspect(element, conditional=False, enclosing=(None, None), in_target=False, local_conditional=False):
            name = local_name(element).lower()
            own_conditional = attribute(element, 'Condition') is not None or name in ('when', 'otherwise')
            conditional = conditional or own_conditional
            local_conditional_self = local_conditional or own_conditional
            text = (element.text or '').strip()
            static = enclosing[0] == 'propertygroup' and not in_target
            if static and not list(element):
                local_modified.add(name)
                if not text and name not in properties and name not in PROPERTY_NAMES:
                    if not local_conditional_self:
                        local_proven[name] = ''
                        local_exact[name] = ''
                        local_certain.add(name)
                    else:
                        local_proven.pop(name, None)
                        local_exact.pop(name, None)
                        local_certain.discard(name)
            if not list(element) and (text or name in properties or name in PROPERTY_NAMES):
                declared_properties.add(name)
                local_modified.add(name)
                possibilities = set(expanded_values(text, properties, current, path, required=False))
                # Only an evaluation-time PropertyGroup definition can be proven unreachable,
                # from its own or enclosing PropertyGroup condition.
                # Its own condition resolves relative paths from the entry project; the
                # enclosing PropertyGroup condition from the declaring file.
                proof = static and (refuted([attribute(element, 'Condition') or ''], path) or refuted([enclosing[1] or ''], current))
                complete = static and settled(text)
                # Any conditional definition can be selected by a build; preserve
                # it even when another branch appears later in the document.
                if conditional:
                    properties.setdefault(name, set()).update(possibilities)
                    for possibility in possibilities:
                        origins.setdefault(name, {}).setdefault(possibility, []).append(proof)
                    if not complete:
                        certain.discard(name)
                else:
                    properties[name] = possibilities
                    origins[name] = {possibility: [proof] for possibility in possibilities}
                    (certain.add if complete else certain.discard)(name)
                if static and not local_conditional_self and len(possibilities) == 1 and local_settled(text):
                    only = next(iter(possibilities))
                    local_certain.add(name)
                    local_exact[name] = only
                    if not re.search(r'[$@%]\(', only):
                        local_proven[name] = only
                    else:
                        local_proven.pop(name, None)
                else:
                    local_proven.pop(name, None)
                    local_exact.pop(name, None)
                    local_certain.discard(name)
                if name in PROPERTY_NAMES:
                    values.setdefault(PROPERTY_NAMES[name], set()).update(possibilities)
            if name in ('packagereference', 'projectreference'):
                raw = attribute(element, 'Include') or attribute(element, 'Update') or ''
                for value in expanded_values(raw, properties, current, path, required=False):
                    references.append(('PackageReference' if name == 'packagereference' else 'ProjectReference', value, current))
            if attribute(element, 'Include') is not None or attribute(element, 'Remove') is not None:
                item_records.append((name, element, current, conditional))
            if name == 'copy':
                for output in element:
                    if local_name(output).lower() == 'output' and (attribute(output, 'TaskParameter') or '').lower() == 'destinationfiles':
                        copy_sources[id(output)] = attribute(element, 'SourceFiles')
            if name == 'output' and attribute(element, 'ItemName'):
                item_records.append((attribute(element, 'ItemName').lower(), element, current, conditional))
            if name == 'import':
                raw = attribute(element, 'Project') or ''
                require(bool(raw), f'malformed-project-metadata:{current}')
                if attribute(element, 'Sdk'):
                    invalidate_all()
                    return  # SDK imports are resolved outside this committed tree.
                substitution = resolver.substitution(current)
                expanded_targets = expanded_values(raw, properties, current, path, required=False)
                for value in expanded_targets:
                    item = literal_item(value)
                    if item is None and value.strip():
                        # MSBuild splits a ';' list and unescapes %XX: no single committed path is named.
                        try:
                            label = resolver.canonical_label(label_path(current, value.strip()))
                        except CensusError:
                            label = value.strip()
                        local = substitution is None and resolver.local(label)
                        raise CensusError(f"{'unavailable-local-import' if local else 'unsafe-import-path'}:{current}", target=label)
                    value = value if item is None else item
                    if re.search(r'\[MSBuild\]::GetPathOfFileAbove\s*\(', value, re.I):
                        condition = attribute(element, 'Condition') or ''
                        guards = exists_arguments(condition)
                        for conjunct in condition_conjuncts(condition):
                            nonempty = re.fullmatch(r'''\s*(["'])(.+)\1\s*!=\s*(["'])\3\s*''', conjunct)
                            if nonempty:
                                guards.append(nonempty[2])
                        raw_trimmed = raw.strip()
                        optional = any(
                            guard.strip() == raw_trimmed
                            or (re.fullmatch(r'\$\([A-Za-z_][\w.]*\)', raw_trimmed) and guard.strip().lower() == raw_trimmed.lower())
                            or set(expanded_values(guard, properties, current, path, required=False)) == {value}
                            for guard in guards)
                        candidate = resolve_upward_import(value, current, metadata_paths, resolver, stop_at_root=optional)
                        if candidate is not None:
                            carried = re.fullmatch(r'\s*\$\(([A-Za-z_][\w.]*)\)\s*', raw)
                            phantom = bool(carried and carried[1].lower() in local_exact and value != local_exact[carried[1].lower()])
                            _, imp_modified, imp_opaque = visit(candidate, conditional)
                            if not phantom:
                                apply_import_effects(imp_modified, imp_opaque)
                        else:
                            Refusal('unavailable-upward-import', current, value).require(optional)
                    elif '$(' not in value:
                        label = resolver.canonical_label(label_path(current, value))
                        if substitution is None and resolver.local(label):
                            target = label
                            if re.search(r'[*?]', target):
                                Refusal('unavailable-local-import', current, label).require(
                                    not glob_crosses_gitlink(resolver.tree, target))
                            matches = ([target] if target in metadata_paths else []) if not re.search(r'[*?]', target) else sorted(
                                candidate for candidate in metadata_paths if msbuild_glob(candidate, target))
                            if not matches and not re.search(r'[*?]', target):
                                if excluded_files and target in excluded_files:
                                    invalidate_all()
                                    continue
                                # A build follows a committed link; its target is no absent file.
                                Refusal('unavailable-local-import', current, label).require(not resolver.tree.opaque(label))
                                require(import_optional(element, label) or excused(element, enclosing, raw, value),
                                        f'unavailable-local-import:{current}')
                        else:
                            # Workspace and nested paths resolve at committed pins, one hop at most.
                            matches, absent = resolver.matches(label, substitution, 'unsafe-import-path', current)
                            if absent:
                                Refusal('unsafe-import-path', current, label).require(
                                    import_optional(element, label) or excused(element, enclosing, raw, value))
                        # Evaluate guard eligibility before visiting `candidate` so mutations inside
                        # `candidate` cannot retroactively alter the import's own condition proof.
                        proven_single = (not in_target and not local_conditional and len(expanded_targets) == 1
                                         and len(matches) == 1 and local_settled(raw)
                                         and not re.search(r'[*?]', label) and resolver.present(label, substitution))
                        proven_mode, proven_ineq = None, None
                        if proven_single:
                            import_cond = attribute(element, 'Condition')
                            if import_cond is None:
                                proven_mode = 'all'
                            else:
                                conjuncts = condition_conjuncts(import_cond)
                                inequalities, unproved = [], not conjuncts
                                for conjunct in conjuncts:
                                    guard = EXISTS_GUARD.fullmatch(conjunct)
                                    if guard and exists_guard_truth(guard, current, local_only=True) is True:
                                        continue
                                    ineq = INEQUALITY_GUARD.fullmatch(conjunct)
                                    if ineq:
                                        inequalities.append((ineq[2].lower(), ineq[4]))
                                        continue
                                    unproved = True
                                    break
                                if not unproved and not inequalities:
                                    proven_mode = 'all'
                                elif not unproved and len(inequalities) == 1:
                                    proven_mode = 'one'
                                    proven_ineq = inequalities[0]
                        # A present target is always visited, whatever its guards prove.
                        for candidate in matches:
                            imp_proven, imp_modified, imp_opaque = visit(candidate, conditional)
                            apply_import_effects(imp_modified, imp_opaque)
                            if not imp_opaque:
                                if proven_mode == 'all':
                                    local_proven.update(imp_proven)
                                elif proven_mode == 'one':
                                    prop, expected = proven_ineq
                                    if prop in imp_proven and prop not in target_defined and imp_proven[prop].lower() == expected.lower():
                                        local_proven[prop] = imp_proven[prop]
                    elif substitution is not None:
                        # A substituted file's unresolved import names no inspected-root metadata.
                        try:
                            label = resolver.canonical_label(label_path(current, value))
                        except CensusError:
                            label = value
                        raise CensusError(f'unsafe-import-path:{current}', target=label)
                    else:
                        invalidate_all()
                        names = set(re.findall(r'[A-Za-z0-9_.-]+\.[A-Za-z0-9]+', value))
                        for candidate in sorted(metadata_paths):
                            if PurePosixPath(candidate).name in names and PurePosixPath(candidate).name not in ('Directory.Build.props', 'Directory.Build.targets'):
                                _, imp_modified, imp_opaque = visit(candidate, True)
                                apply_import_effects(imp_modified, imp_opaque)
                        suffix = re.search(r'\)/([^$()]+)\Z', value.replace('\\', '/'))
                        if suffix and re.search(r'[*?]', suffix[1]):
                            safe_path(suffix[1])
                            for candidate in sorted(metadata_paths):
                                if (msbuild_glob(candidate, suffix[1]) or msbuild_glob(candidate, '**/' + suffix[1])):
                                    _, imp_modified, imp_opaque = visit(candidate, True)
                                    apply_import_effects(imp_modified, imp_opaque)
            for child in element:
                inspect(child, conditional, (name, attribute(element, 'Condition')), in_target or name == 'target', local_conditional_self)
        inspect(document, inherited_condition, local_conditional=False)
        for key in target_defined:
            local_proven.pop(key, None)
            local_certain.discard(key)
        doc_guaranteed[current] = dict(local_proven)
        doc_modified[current] = set(local_modified)
        doc_opaque[current] = local_opaque
        return doc_guaranteed[current], doc_modified[current], doc_opaque[current]

    for current in initial:
        visit(current)
    values = {canonical: {expanded for value in sorted(properties[name])
                          for expanded in expanded_values(value, properties, path, path)}
              for name, canonical in PROPERTY_NAMES.items() if name in properties}
    # SDK package identity defaults to the effective assembly name, then project.
    values['_DeclaredIdentity'] = {value for name in ('PackageId', 'AssemblyName')
                                   if name.lower() in declared_properties for value in values.get(name, set())}
    values.setdefault('AssemblyName', {PurePosixPath(path).stem})
    sdks = sdk_identities(tree, path) if PROJECT.search(path) else set()
    if sdks and {value.lower() for value in values.get('IsPackable', set())} != {'false'}:
        if not values.get('PackageId') or '' in values['PackageId']:
            values['PackageId'] = (values.get('PackageId', set()) - {''}) | set(values['AssemblyName'])
    if sdks and any(value.lower() == 'true' for value in values.get('PackAsTool', set())):
        if not values.get('ToolCommandName') or '' in values['ToolCommandName']:
            defaults = values.get('TargetName', set()) - {''} or values['AssemblyName']
            values['ToolCommandName'] = (values.get('ToolCommandName', set()) - {''}) | defaults
    expanded_references = []
    for name, value, current in references:
        for expanded in expanded_values(value, properties, current, path, required=False):
            identity = expanded.replace('\\', '/').rsplit('/', 1)[-1]
            literal = re.search(r"'([A-Za-z0-9_.-]+\.(?:cs|fs|vb)proj)'\)\)\Z", expanded, re.I)
            if '$(' in expanded and name == 'ProjectReference' and literal and re.match(r'\$\(\[MSBuild\]::NormalizePath\(', expanded, re.I):
                expanded = identity = literal[1]
            require('$(' not in expanded or name == 'ProjectReference' and '$(' not in identity
                    and PROJECT.search(identity) is not None, f'unresolved-classification-metadata:{current}')
            expanded_references.extend((name, item.strip(), current) for item in expanded.split(';') if item.strip())
    linked = compile_provenance(tree, path, properties, item_records, copy_sources, errors, resolver)
    return values, expanded_references, documents, linked



def compile_provenance(tree, project, properties, records, copy_sources, errors=None, resolver=None):
    """Resolve finite committed item aliases; runtime task output never supplies bytes."""
    resolver = resolver or Resolver(None, None, tree)
    items, linked = {}, set()
    for name, element, current, conditional in records:
        if local_name(element).lower() == 'output':
            items.setdefault(name, []).append((copy_sources.get(id(element)), current, True))
            continue
        raw = attribute(element, 'Include')
        if raw is not None:
            items.setdefault(name, []).append((raw, current, False))

    def resolve(raw, current, seen):
        result = set()
        for expanded in expanded_values(raw, properties, current, project, required=False):
            for value in expanded.split(';'):
                value = value.strip()
                if not value:
                    continue
                alias = re.fullmatch(r'@\(([A-Za-z_][\w.-]*)\)', value)
                if alias:
                    key = alias[1].lower()
                    require(key not in seen and len(seen) < 32, f'cyclic-compile-item:{current}:{key}')
                    require(key in items, f'unresolved-compile-item:{current}:{key}')
                    for included, origin, task_output in items[key]:
                        require(included is not None, f'dynamic-generated-compile-source:{origin}:{key}')
                        try:
                            result.update(resolve(included, origin, seen | {key}))
                        except CensusError:
                            if task_output:
                                raise CensusError(f'dynamic-generated-compile-source:{origin}:{key}') from None
                            raise
                else:
                    require('@(' not in value and '%(' not in value and '$' not in value,
                            f'unresolved-compile-source:{current}')
                    try:
                        label = resolver.canonical_label(label_path(project, value))
                    except CensusError:
                        raise CensusError(f'unsafe-or-nested-compile-source:{current}') from None
                    if resolver.local(label):
                        if re.search(r'[*?]', label):
                            Refusal('unsafe-or-nested-compile-source', current, label).require(
                                not glob_crosses_gitlink(tree, label))
                        # Project-relative sources stay in the inspected tree; no hop is read.
                        matches = {candidate for candidate, entry in tree.entries.items()
                                   if entry[0] in ('100644', '100755') and msbuild_glob(candidate, label)}
                        require(bool(matches), f'unavailable-committed-compile-source:{current}')
                    else:
                        found, _ = resolver.matches(label, resolver.substitution(current), 'unsafe-or-nested-compile-source', current)
                        Refusal('unsafe-or-nested-compile-source', current, label).require(bool(found))
                        matches = set(found)
                    result.update(matches)
                require(len(result) <= 4096, f'unbounded-compile-items:{current}')
        return result

    for name, element, current, conditional in records:
        if name != 'compile' or attribute(element, 'Include') is None:
            continue
        try:
            # Include all conditional/removed alternatives conservatively: no
            # item operation can hide a potentially compiled committed source.
            linked.update(resolve(attribute(element, 'Include'), current, {'compile'}))
        except CensusError as error:
            if errors is None:
                raise
            entry = {'path': current, 'rule': str(error), **({'target': error.target} if error.target else {})}
            if entry not in errors:
                errors.append(entry)
    return linked

def sdk_identities(tree, path):
    document = xml(tree.text(path), path)
    identities = (attribute(document, 'Sdk') or '').split(';')
    explicit = {'Sdk.props': set(), 'Sdk.targets': set()}
    for element in document:
        if local_name(element).lower() == 'sdk':
            identities.append(attribute(element, 'Name') or '')
        elif (local_name(element).lower() == 'import' and attribute(element, 'Condition') is None
              and attribute(element, 'Project') in ('Sdk.props', 'Sdk.targets')):
            explicit[attribute(element, 'Project')].add((attribute(element, 'Sdk') or '').split('/', 1)[0].lower())
    # An explicit SDK applies only when unconditional Sdk.props and Sdk.targets imports both name it.
    identities.extend(explicit['Sdk.props'] & explicit['Sdk.targets'])
    return {identity.split('/', 1)[0].lower() for identity in identities if identity}


def image_repository(reference):
    """Retain the complete registry/namespace/repository, without tag or digest."""
    name = reference.split('@', 1)[0]
    return name.rsplit(':', 1)[0] if ':' in name.rsplit('/', 1)[-1] else name


def declared_container_repositories(metadata):
    values = metadata['values']
    return {image_repository((registry.rstrip('/') + '/' if registry else '') + repository.lstrip('/'))
            for registry in values.get('ContainerRegistry', {''})
            for repository in values.get('ContainerRepository', set())}


def json_documents(document, path):
    """Inspect nested manifest objects in finite JSON arrays and wrappers."""
    require(isinstance(document, (dict, list)), f'malformed-publication:{path}')
    if isinstance(document, list):
        require(all(isinstance(value, (dict, list)) for value in document), f'malformed-publication:{path}')
    pending, count = [(document, 0, True)], 0
    while pending:
        value, depth, structural = pending.pop()
        count += 1
        require(depth <= 32 and count <= 4096, f'unbounded-publication-json:{path}')
        if isinstance(value, dict):
            yield value
            schema = isinstance(value.get('$schema'), str) and value['$schema'] in {'https://json-schema.org/draft/2020-12/schema',
                'https://json-schema.org/draft/2019-09/schema', 'http://json-schema.org/draft-07/schema#',
                'http://json-schema.org/draft-06/schema#', 'http://json-schema.org/draft-04/schema#'}
            schema_keywords = {'$defs', 'definitions', 'properties', 'patternProperties', 'dependentSchemas',
                               'items', 'prefixItems', 'additionalProperties', 'allOf', 'anyOf', 'oneOf', 'not', 'if', 'then', 'else'}
            pending.extend((child, depth + 1, False) for key, child in reversed(list(value.items()))
                           if isinstance(child, (dict, list)) and not (schema and key in schema_keywords))
        elif isinstance(value, list):
            if structural:
                require(all(isinstance(child, (dict, list)) for child in value), f'malformed-publication:{path}')
            pending.extend((child, depth + 1, structural) for child in reversed(value) if isinstance(child, (dict, list)))


def compilation_closure(tree, project, resolver=None, excluded_files=None):
    """Bind fixture files, inherited/imported metadata and linked sources.

    A substituted workspace or nested member is bound by its requested label and
    the SHA-256 of its pinned blob, so a changed, added or removed cross-tree
    member is source drift.
    """
    resolver = resolver or Resolver(None, None, tree)
    excluded = set(excluded_files or ())
    metadata_paths = metadata_files(tree) - excluded
    _, _, documents, linked = project_metadata(tree, project, metadata_paths, resolver=resolver, excluded_files=excluded)
    prefix = str(PurePosixPath(project).parent) + '/'
    paths = {path for path in tree.entries if path.startswith(prefix)} | {
        path for path in set(documents) | linked if path in tree.entries}
    substituted = {label for label in set(documents) | linked if resolver.substitution(label) is not None}
    return [{'path': path, 'sha256': digest(tree.blob(path) if path in paths else resolver.blob(path))}
            for path in sorted(paths | substituted)]


def workflow_matrix_values(text):
    """Collect literal matrix scalars, flow lists and include-map values."""
    matrices = {}
    matrix_indent = None
    active_key = None
    def literals(raw):
        raw = raw.strip().strip('[]')
        return [next(value for value in groups if value) for groups in re.findall(r'''"([^"]*)"|'([^']*)'|([^,\s]+)''', raw)
                if any(value and PROJECT.search(value) and '$' not in value for value in groups)]
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        indent = len(line) - len(line.lstrip())
        if re.match(r'^[ \t]*matrix:[ \t]*(?:#.*)?$', line):
            matrix_indent, active_key = indent, None
            continue
        if matrix_indent is None:
            continue
        if indent <= matrix_indent:
            matrix_indent = None
            continue
        match = re.match(r'^[ \t]*(?:-[ \t]*)?([\w.-]+):[ \t]*(.*)$', line)
        if match:
            key, raw = match.groups()
            if key in ('include', 'exclude'):
                continue
            active_key = key
            for value in literals(raw):
                matrices.setdefault(key, []).append(value)
        elif active_key:
            match = re.match(r'^[ \t]*-[ \t]*(.*)$', line)
            if match:
                matrices.setdefault(active_key, []).extend(literals(match[1]))
    return matrices


def expand_workflow_projects(text, path):
    """Resolve only project-target expressions within their own workflow job."""
    lines = text.splitlines(keepends=True)
    boundaries = [index for index, line in enumerate(lines) if re.match(r'^  [A-Za-z_][\w-]*:[ \t]*(?:#.*)?$', line)]
    boundaries = sorted(set([0, *boundaries, len(lines)]))
    _, defaults, _ = workflow_script_context(text.splitlines())
    workflow_defaults = {key: value for key, value in defaults.items() if key[0] is None}
    output = []
    for begin, end in zip(boundaries, boundaries[1:]):
        block = ''.join(lines[begin:end])
        matrices = workflow_matrix_values(block)
        expressions = []
        prefix = '@census-expression'
        while prefix in block:
            prefix = '@' + prefix
        def placeholder(match):
            expressions.append(match[1].strip())
            return f'{prefix}-{len(expressions) - 1}@'
        masked = re.sub(r'\$\{\{(.*?)\}\}', placeholder, block, flags=re.S)
        targets = set()
        script_context = 'jobs:\n' + masked if begin else masked
        for script, _ in script_blocks(script_context, path, workflow_defaults):
            for invocation in dotnet_invocations(script):
                suffix = script[invocation.end():].split('\n', 1)[0]
                try:
                    arguments = shlex.split(suffix, comments=True)
                except ValueError:
                    arguments = suffix.split()
                skip_value = False
                for index, value in enumerate(arguments):
                    if skip_value:
                        skip_value = False
                        continue
                    if value in ('--project',):
                        if index + 1 < len(arguments):
                            targets.add(arguments[index + 1])
                        break
                    if value.startswith('--project='):
                        targets.add(value.partition('=')[2])
                        break
                    if value in ('--configuration', '-c', '--framework', '-f', '--runtime', '-r', '--output', '-o', '--verbosity', '-v', '--property', '-p'):
                        skip_value = True
                        continue
                    if value.startswith('-'):
                        continue
                    targets.add(value)
                    break
        required = set()
        for target in sorted(targets):
            for match in re.finditer(re.escape(prefix) + r'-(\d+)@', target):
                key = expressions[int(match[1])]
                require(key.startswith('matrix.') and key[7:] in matrices, f'unresolved-publication-target:{path}')
                require(target == match[0], f'unresolved-publication-target:{path}')
                required.add(key)
        alternatives = [masked]
        for key in sorted(required):
            require(len(alternatives) * len(matrices[key[7:]]) <= 256, f'unresolved-publication-target:{path}')
            expanded = []
            for alternative in alternatives:
                for value in matrices[key[7:]]:
                    literal = shlex.quote(value)
                    candidate = alternative
                    for index, expression in enumerate(expressions):
                        if expression != key:
                            continue
                        marker = f'{prefix}-{index}@'
                        candidate = candidate.replace('"' + marker + '"', literal).replace("'" + marker + "'", literal)
                        candidate = candidate.replace(marker, literal)
                    expanded.append(candidate)
            alternatives = expanded
        for alternative in alternatives:
            for index, expression in enumerate(expressions):
                alternative = alternative.replace(f'{prefix}-{index}@', '${{ ' + expression + ' }}')
            output.append(alternative)
    return ''.join(output)


def build_action_images(lines):
    """Inspect literal tags in each build-push-action step's own inputs."""
    images = set()
    for index, line in enumerate(lines):
        if not re.search(r'uses:[ \t]*["\']?docker/build-push-action@', line, re.I):
            continue
        indent = len(line) - len(line.lstrip())
        block = []
        for following in lines[index + 1:]:
            if following.strip() and len(following) - len(following.lstrip()) < indent:
                break
            if re.match(r'^[ \t]*-[ \t]+(?:name|uses|run):', following):
                break
            block.append(following)
        tags_indent = None
        for input_line in block:
            match = re.match(r'^(\s*)tags:[ \t]*(.*)$', input_line)
            if match:
                tags_indent = len(match[1])
                raw = match[2]
            elif tags_indent is not None and len(input_line) - len(input_line.lstrip()) > tags_indent:
                raw = input_line.strip()
            else:
                tags_indent = None
                continue
            for identity in re.split(r'[ ,\t]+', raw.strip('"\'')):
                if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./:@-]*', identity) and not identity.endswith(':'):
                    images.add(identity)
    return images


def logical_commands(text, shell):
    """Join physical lines using the selected language's continuation and comments."""
    dockerfile = shell == 'dockerfile'
    marker = {'powershell': '`', 'batch': '^'}.get(shell, '\\')
    if dockerfile:
        for line in text.splitlines():
            directive = re.fullmatch(r'\s*#\s*(syntax|check|escape)\s*=\s*(.*?)\s*', line, re.I)
            if not directive:
                break
            if directive[1].casefold() == 'escape' and directive[2] in ('\\', '`'):
                marker = directive[2]
                break
    commands, pending, quote, delimiter = [], '', None, None
    for line in text.splitlines():
        if delimiter:
            commands.append(line)
            if line.strip() == delimiter:
                delimiter = None
            continue
        if dockerfile and line.lstrip().startswith('#'):
            continue
        content = line.rstrip(' \t') if dockerfile else line
        continued = False
        offset = 0
        while offset < len(content):
            char = content[offset]
            if char == marker and (quote != "'" or dockerfile):
                if offset + 1 == len(content):
                    continued = True
                    break
                offset += 2
                continue
            if dockerfile:
                offset += 1
                continue
            if quote:
                if char == quote:
                    quote = None
            elif char in ('"', "'"):
                quote = char
            elif shell != 'batch' and char == '#' and starts_shell_comment(pending + content, len(pending) + offset, marker):
                content = content[:offset]
                break
            offset += 1
        pending += content[:-1] if continued else content
        if not continued:
            commands.append(pending)
            if shell == 'shell':
                heredoc = heredoc_operator(pending)
                delimiter = heredoc[2] if heredoc else None
            pending = ''
    if pending:
        commands.append(pending)
    return '\n'.join(commands)


def starts_shell_comment(text, index, escape='\\'):
    if index == 0:
        return True
    previous = text[index - 1]
    if not previous.isspace() and previous not in ';|&(':
        return False
    end = index - 2
    while end >= 0 and text[end] == escape:
        end -= 1
    return (index - end) % 2 == 0


def script_shell(path, explicit=''):
    """Select the language for a script or workflow step."""
    command = explicit.strip('"\'').split()
    if command:
        name = PurePosixPath(command[0].replace('\\', '/')).stem.casefold()
        if name in ('pwsh', 'powershell'):
            return 'powershell'
        if name == 'cmd':
            return 'batch'
    if path.endswith('.ps1'):
        return 'powershell'
    if path.endswith(('.cmd', '.bat')):
        return 'batch'
    if PurePosixPath(path).name.startswith('Dockerfile'):
        return 'dockerfile'
    return 'shell'


def heredoc_operator(line):
    """Recognize a literal heredoc operator outside comments and quoted data."""
    quote, escaped, stack, index = None, False, [], 0
    while index < len(line):
        char = line[index]
        if escaped:
            escaped = False
        elif char == '\\' and quote != "'":
            escaped = True
        elif line[index:index + 2] == '$(' and quote != "'":
            stack.append(quote)
            quote = None
            index += 1
        elif char == ')' and stack and quote is None:
            quote = stack.pop()
        elif quote:
            if char == quote:
                quote = None
        elif char in ('"', "'"):
            quote = char
        elif char == '#' and starts_shell_comment(line, index):
            break
        elif line[index:index + 2] == '<<' and line[index:index + 3] != '<<<':
            return re.match(r'''<<-?\s*(["']?)([A-Za-z_][\w]*)\1''', line[index:])
        index += 1
    return None


def dotnet_invocations(text):
    """Find executable commands, preserving quoted arguments and substitutions.

    Comments and diagnostic strings are source text, not command invocations.
    A quoted executable is still executable when it occupies command position.
    """
    # Literal heredoc contents do not participate in the surrounding shell's
    # quote state. Unquoted substitutions are refused by the target resolver.
    lexical_lines, delimiter = [], None
    for line in text.splitlines(keepends=True):
        if delimiter:
            lexical_lines.append(''.join('\n' if char == '\n' else ' ' for char in line))
            if line.strip() == delimiter:
                delimiter = None
            continue
        lexical_lines.append(line)
        heredoc = heredoc_operator(line)
        if heredoc:
            delimiter = heredoc[2]
    lexical = ''.join(lexical_lines)
    positions, quote, escaped, comment, stack = set(), None, False, False, []
    index = 0
    while index < len(lexical):
        char = lexical[index]
        if comment:
            if char == '\n':
                comment = False
        elif escaped:
            escaped = False
        elif char == '\\' and quote != "'":
            escaped = True
        elif char == '`' and quote != "'":
            if stack and stack[-1][1] == '`' and quote is None:
                quote, _ = stack.pop()
            else:
                stack.append((quote, '`'))
                quote = None
        elif lexical[index:index + 2] == '$(' and quote != "'":
            stack.append((quote, ')'))
            quote = None
            index += 1
        elif char == ')' and stack and stack[-1][1] == ')' and quote is None:
            quote, _ = stack.pop()
        elif quote:
            if char == quote:
                quote = None
        elif char == '#' and starts_shell_comment(lexical, index):
            comment = True
        else:
            positions.add(index)
            if char in ('"', "'"):
                quote = char
        index += 1
    for match in DOTNET_INVOCATION.finditer(lexical):
        if match.start() not in positions:
            continue
        yield match


def workflow_script_context(lines):
    stack, contexts, defaults, runner_shells = [], [], {}, {}
    for line in lines:
        key = re.match(r'^(\s*)(?:-\s+)?([A-Za-z_][\w.-]*):(?:[ \t]*(.*))?$', line)
        if key:
            indent = len(key[1]) + (2 if line.lstrip().startswith('- ') else 0)
            while stack and stack[-1][0] >= indent:
                stack.pop()
            ancestry = [entry[1] for entry in stack]
            job = ancestry[ancestry.index('jobs') + 1] if 'jobs' in ancestry and len(ancestry) > ancestry.index('jobs') + 1 else None
            if key[2] in ('working-directory', 'shell') and ancestry[-2:] == ['defaults', 'run']:
                defaults[job, key[2]] = (key[3] or '').strip('"\'')
            if key[2] == 'runs-on' and ancestry[-2:] == ['jobs', job]:
                runner = key[3] or ''
                if '${{' not in runner and re.search(r'\bwindows(?:-[a-z0-9-]+)?\b', runner, re.I):
                    runner_shells[job] = 'pwsh'
            stack.append((indent, key[2]))
        ancestry = [entry[1] for entry in stack]
        contexts.append(ancestry[ancestry.index('jobs') + 1] if 'jobs' in ancestry and len(ancestry) > ancestry.index('jobs') + 1 else None)
    return contexts, defaults, runner_shells


def script_blocks(text, path, workflow_defaults=None):
    """Separate YAML run scopes so shell state never leaks between steps."""
    if not path.endswith(('.yml', '.yaml')):
        return [(logical_commands(text, script_shell(path)), '.')]
    lines, blocks = text.splitlines(), []
    contexts, defaults, runner_shells = workflow_script_context(lines)
    defaults = {**(workflow_defaults or {}), **defaults}
    for index, line in enumerate(lines):
        match = re.match(r'^(\s*)(?:-\s+)?run:[ \t]*(.*)$', line)
        if not match:
            continue
        indent, raw = len(match[1]) + (2 if line.lstrip().startswith('- ') else 0), match[2].strip()
        begin = index
        while begin and not re.match(r'^\s*-\s+\w+:', lines[begin]):
            begin -= 1
        end = index + 1
        while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > indent):
            end += 1
        step_end = end
        while step_end < len(lines) and not re.match(r'^\s*-\s+\w+:', lines[step_end]):
            if lines[step_end].strip() and len(lines[step_end]) - len(lines[step_end].lstrip()) < indent:
                break
            step_end += 1
        job = contexts[index]
        directory = defaults.get((job, 'working-directory'), defaults.get((None, 'working-directory'), '.'))
        shell = defaults.get((job, 'shell'), defaults.get((None, 'shell'), runner_shells.get(job, '')))
        for setting in lines[begin:step_end]:
            value = re.match(r'^(\s*)(-\s+)?(working-directory|shell):[ \t]*(.*?)\s*$', setting)
            if value and len(value[1]) + len(value[2] or '') == indent:
                if value[3] == 'working-directory':
                    directory = value[4].strip('"\'')
                else:
                    shell = value[4]
        if raw.startswith(('|', '>')):
            body = lines[index + 1:end]
            base = min((len(row) - len(row.lstrip()) for row in body if row.strip()), default=0)
            script = '\n'.join(row[base:] for row in body)
            if raw.startswith('>'):
                script = ' '.join(row.strip() for row in body)
        else:
            script = raw
            if script[:1] in ('"', "'") and script[-1:] == script[:1]:
                script = script[1:-1]
        blocks.append((logical_commands(script, script_shell(path, shell)), directory))
    return blocks


def shell_segments(text):
    """Split literal command separators, preserving quotes and substitutions."""
    result, start, quote, depth, escaped, test = [], 0, None, 0, False, False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if char == '\\' and quote != "'":
            escaped = True
        elif quote:
            if char == quote:
                quote = None
        elif char in ('"', "'"):
            quote = char
        elif text[index:index + 2] == '[[' and text[start:index].strip() in ('', 'if', 'elif', 'then', 'else', 'do', '!'):
            test = True
        elif text[index:index + 2] == ']]':
            test = False
        elif char == '(':
            depth += 1
        elif char == ')' and depth:
            depth -= 1
        elif char in (';', '&', '|') and not depth and not test:
            if (char in ('&', '|') and index and text[index - 1] in '<>') or (char == '&' and text[index + 1:index + 2] in ('>', '<')):
                continue
            if text[start:index].strip():
                result.append(text[start:index].strip())
            start = index + 1
    if text[start:].strip():
        result.append(text[start:].strip())
    return result


def static_project_targets(tree, text, path, errors, scripts):
    """Bounded shell dataflow for literal variables, loops, calls and directories.

    This is an overapproximation of source paths, never a shell interpreter:
    no command, condition, substitution, external file or nested tree is run.
    """
    if not any(DOTNET_INVOCATION.search(script) for script, _ in scripts):
        return []  # Other publication signals are inspected separately.
    targets, functions, called, budget = set(), {}, set(), [0]
    effects = []
    row_inputs = {match[1] or match[2] for match in re.finditer(
        r'done\s+<<<\s+"\$(?:\{([A-Za-z_][\w]*)\}|([A-Za-z_][\w]*))"', text)}
    require('\x00' not in text, f'unsafe-script-text:{path}')
    # Supported literal substitutions cannot synthesize a NUL absent from source.
    # This marker therefore carries path provenance rather than source authority.
    repository_marker = '\x00repo'
    locators_proven = not re.search(r'^\s*(?:alias|shopt|enable|eval|source|\.)(?:\s|$)|'
        r'^\s*(?:function\s+)?(?:cd|dirname|pwd)\s*(?:\(\)|\{)|'
        r'\b(?:unset|read|declare|typeset)\b[^\n]*\bBASH_SOURCE\b|\bBASH_SOURCE\s*\[',
        text.replace('${BASH_SOURCE[0]}', ''), re.M)

    def problem(rule, target=None):
        error = {'path': path, 'rule': rule + ':' + path}
        if target is not None:
            error['target'] = target
        if error not in errors:
            errors.append(error)

    def expand(value, environment):
        # Only simple parameter references have a finite committed meaning.
        result = {value}
        for _ in range(32):
            next_result, changed = set(), False
            for item in result:
                match = re.search(r'\$\{([A-Za-z_][\w]*|[1-9][0-9]*)\}|\$([A-Za-z_][\w]*|[1-9][0-9]*)', item)
                if not match:
                    next_result.add(item)
                    continue
                key = match[1] or match[2]
                choices = environment.get(key)
                if choices is None or isinstance(choices, ManifestRows):
                    return None
                changed = True
                next_result.update(item[:match.start()] + choice + item[match.end():] for choice in choices)
                if len(next_result) > 256:
                    return None
            result = next_result
            if not changed:
                return None if any(re.search(r'[$`*?\[\]{}\x00-\x1f]', item.removeprefix(repository_marker)) for item in result) else result
        return None

    def words(raw):
        try:
            return shlex.split(raw, comments=True)
        except ValueError:
            return []

    def normalized(directory, value):
        if directory is None or value.startswith('/') or re.match(r'^[A-Za-z]:', value):
            problem('unsafe-publication-path' if directory is not None else 'unresolved-publication-directory')
            return None
        base = '.' if value == repository_marker or value.startswith(repository_marker + '/') else directory
        value = value.removeprefix(repository_marker).lstrip('/') if base == '.' and value.startswith(repository_marker) else value
        target = posixpath.normpath(posixpath.join(base, value.replace('\\', '/')))
        try:
            if target != '.':
                safe_path(target)
        except CensusError:
            problem('unsafe-publication-path')
            return None
        return target

    def manifest_rows(raw, environment, directory):
        """Recognize a finite jq spelling as data, without invoking jq or shell."""
        substitution = re.fullmatch(r'"?\$\((jq\s+.*?)\)"?', raw)
        if not substitution:
            return None
        arguments = words(substitution[1])
        if len(arguments) != 4 or arguments[1] not in ('-r', '-er', '-re'):
            problem('unsupported-manifest-selector')
            return None
        field = r'\.[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)*'
        selector = re.fullmatch(r'(' + field + r')\s*\|\s*select\(length\s*==\s*([0-9]+)\)'
            r'\s*\|\s*\.\[\]\s*\|\s*\[(' + field + r'(?:\s*,\s*' + field + r')*)\]\s*\|\s*@tsv', arguments[2])
        if not selector:
            problem('unsupported-manifest-selector')
            return None
        if re.search(r'(?:^|[;\n])\s*(?:(?:then|else|do)\s+)?(?:alias|eval|source|\.|enable|builtin)(?:\s|$)|'
                     r'(?:^|[;\n])\s*(?:function\s+)?(?:jq|read)\s*(?:\(\)|\{)', text):
            problem('unsupported-manifest-command-context')
            return None
        possibilities = expand(arguments[3], environment)
        if not possibilities or len(possibilities) != 1 or re.search(r"'[^']*\$[^']*'", raw):
            problem('unresolved-manifest-input')
            return None
        input_word = re.search(r'''(?:^|\s)("[^"]*"|'[^']*'|[^\s]+)\Z''', substitution[1])
        if not input_word or input_word[1][:1] not in ('"', "'") and not re.fullmatch(r'[A-Za-z0-9_./-]+', next(iter(possibilities))):
            problem('unresolved-manifest-input')
            return None
        manifest = normalized(directory, next(iter(possibilities)))
        if manifest is None:
            return None
        if any(entry[0] == '160000' and (manifest == p or manifest.startswith(p + '/')) for p, entry in tree.entries.items()):
            problem('nested-manifest-input', manifest)
            return None
        # Known file writers cannot confer committed-input authority. Refuse
        # unknown destinations rather than assuming an earlier blob survives.
        for line in effects:
            lexer = shlex.shlex(line, posix=False, punctuation_chars='<>;&|')
            lexer.whitespace_split = True
            try:
                lexical_tokens = list(lexer)
            except ValueError:
                lexical_tokens = []
            writes_file = any('>' in token and set(token) <= set('<>;&|') and not (
                token == '>&' and index + 1 < len(lexical_tokens) and re.fullmatch(r'[0-9]+', lexical_tokens[index + 1]))
                for index, token in enumerate(lexical_tokens))
            tokens = words(line)
            while tokens and tokens[0] in ('if', 'then', 'else', 'elif', '!'):
                tokens.pop(0)
            harmless = {'set', 'printf', 'echo', 'exit', 'true', 'false', 'test', '[', '[[', '((', ':',
                        'mkdir', 'read', 'unset', 'declare', 'typeset', 'local', 'export', 'readonly',
                        'fi', 'esac', 'do', 'done'}
            safe_effect = not tokens or tokens[0] in harmless or tokens[0] in functions
            if tokens[:1] == ['find']:
                expression = tokens[2:] if len(tokens) > 2 and not tokens[1].startswith('-') else []
                if len(expression) >= 2 and expression[0] == '-maxdepth' and re.fullmatch(r'[0-9]+', expression[1]):
                    expression = expression[2:]
                if expression[:2] == ['-type', 'f']:
                    expression = expression[2:]
                deletes = expression[-1:] == ['-delete']
                expression = expression[:-1] if deletes else []
                if expression[:1] == ['('] and expression[-1:] == [')']:
                    expression = expression[1:-1]
                # Only a complete disjunction of name filters followed by
                # deletion proves that another basename cannot be modified.
                patterns = []
                while len(expression) >= 2 and expression[0] == '-name':
                    patterns.append(expression[1])
                    expression = expression[2:]
                    if expression[:1] == ['-o'] and len(expression) > 1:
                        expression = expression[1:]
                    else:
                        break
                safe_effect = deletes and bool(patterns) and not expression and all(
                    re.fullmatch(r'[A-Za-z0-9_.?*-]+', pattern) and
                    not fnmatch.fnmatchcase(PurePosixPath(manifest).name, pattern) for pattern in patterns)
            if writes_file or not safe_effect or re.search(r'\$\(|`', line):
                problem('mutable-manifest-input', manifest)
                return None
        fields = [value.strip().lstrip('.').split('.') for value in selector[3].split(',')]
        collection = selector[1].lstrip('.').split('.')
        # Four significant decimal digits already exceed the row budget;
        # never pass an unbounded source integer to Python's conversion.
        row_count = int(selector[2].lstrip('0')[:4] or '0')
        if not 1 <= row_count <= 256 or len(fields) > 32 or any(len(keys) > 32 for keys in [collection, *fields]):
            problem('manifest-selector-limit', manifest)
            return None
        try:
            document = json_bytes(tree.blob(manifest), manifest)
            # Apply the existing finite JSON traversal budget before selection.
            list(json_documents(document, manifest))
            for key in collection:
                require(isinstance(document, dict) and key in document, 'manifest-selector-shape')
                document = document[key]
            require(isinstance(document, list) and len(document) == row_count, 'manifest-selector-shape')
            rows = []
            for entry in document:
                row = []
                for keys in fields:
                    value = entry
                    for key in keys:
                        require(isinstance(value, dict) and key in value, 'manifest-selector-shape')
                        value = value[key]
                    require(isinstance(value, str) and bool(value) and not re.search(r'[\x00-\x1f\x7f\\$`*?\[\]{}]', value), 'manifest-selector-field')
                    row.append(value)
                rows.append(tuple(row))
            return ManifestRows(rows)
        except CensusError as error:
            problem(str(error).partition(':')[0], manifest)
            return None

    def register_target(target):
        nested = next((p for p, entry in tree.entries.items() if entry[0] == '160000'
                       and (target == p or target.startswith(p + '/'))), None)
        if nested:
            problem('nested-publication-target', target)
            return
        if PROJECT.search(target):
            targets.add(target)
            return
        if target.lower().endswith('.slnx') and target in tree.entries:
            try:
                document = xml(tree.text(target), target)
                projects = [attribute(element, 'Path') for element in document.iter() if local_name(element).lower() == 'project']
                require(bool(projects) and len(projects) <= 4096, 'unresolved-solution')
                for project in projects:
                    require(nonblank(project) and '$' not in project and PROJECT.search(project), 'unresolved-solution')
                    resolved = normalized(str(PurePosixPath(target).parent), project)
                    if resolved is not None:
                        register_target(resolved)
            except CensusError:
                problem('unresolved-publication-solution', target)
            return
        members = [p for p in tree.entries if (PROJECT.search(p) or p.lower().endswith('.slnx'))
                   and str(PurePosixPath(p).parent) == target]
        if len(members) == 1:
            register_target(members[0])
        else:
            problem('unresolved-publication-target', target)

    def invoke(raw, environment, directory, unbounded=False):
        invocation = next(dotnet_invocations(raw), None)
        if invocation is None:
            return
        prefix = re.split(r'[;|&()`]', raw[:invocation.start()])[-1].strip()
        prefix = re.sub(r'^\$[A-Za-z_][\w]*\s*=\s*', '', prefix)
        prefix = re.sub(r'^(?:[A-Za-z_][\w]*=(?:[^\s\'"]+|\'[^\']*\'|"[^"]*")(?:\s+|$))+', '', prefix)
        if prefix and not re.fullmatch(r'(?:(?:if|then|else|elif|do|!|command|exec|env)\s*)+', prefix):
            problem('unsupported-publication-wrapper')
        if unbounded:
            problem('unbounded-publication-control-flow')
        try:
            arguments = shlex.split(raw[invocation.end():], comments=True)
        except ValueError:
            problem('unresolved-publication-target')
            return
        selected, skip = [], False
        for index, token in enumerate(arguments):
            if skip:
                skip = False
                continue
            if token == '--':
                break
            if token == '--project':
                selected = arguments[index + 1:index + 2]
                break
            if token.startswith('--project='):
                selected = [token.partition('=')[2]]
                break
            if token in ('--configuration', '-c', '--framework', '-f', '--runtime', '-r', '--output', '-o', '--verbosity', '-v', '--property', '-p', '--os', '--arch'):
                skip = True
                continue
            if token.startswith(('-', '/t:', '/p:')):
                continue
            if not selected or PROJECT.search(token):
                selected.append(token)
        if not selected:
            if directory is None:
                problem('unresolved-publication-directory')
            else:
                register_target(directory)
            return
        for value in selected:
            quoted_literal = any('$' in part and value in part for part in re.findall(r"'([^']*)'", raw[invocation.end():]))
            possibilities = None if quoted_literal else expand(value, environment)
            if possibilities is None:
                problem('unresolved-publication-target')
                continue
            for possibility in possibilities:
                target = normalized(directory, possibility)
                if target is not None:
                    register_target(target)

    def execute(lines, environment, directory, depth=0, unbounded=False, conditional=0):
        if depth > 16:
            problem('unbounded-publication-control-flow')
            return directory
        index, directory_stack = 0, []
        while index < len(lines):
            raw = lines[index].strip()
            index += 1
            budget[0] += 1
            if budget[0] > 8192:
                problem('unbounded-publication-control-flow')
                return None
            if raw.startswith('#') and not path.lower().endswith(('.cmd', '.bat')):
                continue
            heredoc = heredoc_operator(raw)
            if heredoc:
                body = []
                while index < len(lines) and lines[index].strip() != heredoc[2]:
                    body.append(lines[index])
                    index += 1
                if not heredoc[1] and re.search(r'\$\(|`', '\n'.join(body)):
                    problem('unresolved-heredoc-substitution')
                index += 1
            if re.match(r'^(?:for|while|until)\b', raw) and re.search(r';\s*do\s+\S', raw):
                problem('unsupported-inline-publication-control-flow')
                continue
            function = re.match(r'^(?:function\s+)?([A-Za-z_][\w]*)\s*\(\)\s*\{\s*$', raw)
            loop = re.match(r'^(for\s+([A-Za-z_][\w]*)\s+in\s+(.+?)(?:;\s*do)?|(?:while|until)\b.*)\s*$', raw)
            if function or loop:
                body, nesting, terminator = [], 1, ''
                while index < len(lines):
                    row = lines[index].strip()
                    index += 1
                    if loop and re.match(r'^(?:for|while|until)\b', row):
                        nesting += 1
                    if (row == '}' if function else re.match(r'^done(?:\s*(?:[<>].*)?)?$', row)):
                        if not function and re.search(r'\$\(|`|[<>]\(', row[4:]):
                            problem('unresolved-loop-redirection')
                        nesting -= 1
                        if not nesting:
                            terminator = row
                            break
                    body.append(row)
                if nesting:
                    if DOTNET_INVOCATION.search('\n'.join(body)):
                        problem('unbounded-publication-control-flow')
                    continue
                if function:
                    functions[function[1]] = body
                    continue
                reader = re.fullmatch(r"while\s+IFS=\$'\\t'\s+read\s+-r\s+([A-Za-z_][\w]*(?:\s+[A-Za-z_][\w]*)*)\s*;\s*do", raw)
                source = re.fullmatch(r'done\s+<<<\s+"\$(?:\{([A-Za-z_][\w]*)\}|([A-Za-z_][\w]*))"', terminator)
                rows = environment.get((source[1] or source[2])) if source else None
                if reader and isinstance(rows, ManifestRows) and not conditional and not unbounded:
                    names = reader[1].split()
                    if len(set(names)) != len(names) or any(len(row) != len(names) for row in rows):
                        problem('unsupported-manifest-reader')
                    else:
                        for row in rows:
                            environment.update({name: {value} for name, value in zip(names, row)})
                            directory = execute(body, environment, directory, depth + 1, unbounded, conditional)
                        # The terminating read reaches EOF and clears fields;
                        # it cannot lend the last successful row to later code.
                        environment.update({name: None for name in names})
                        continue
                choices = []
                if loop[2]:
                    for value in words(loop[3]):
                        expanded = expand(value, environment)
                        if expanded is None or len(expanded) != 1:
                            choices = None
                            break
                        choices.extend(sorted(expanded))
                else:
                    choices = None
                if choices is None or len(choices) > 256:
                    nested_environment = dict(environment)
                    if loop[2]:
                        nested_environment[loop[2]] = None
                    nested_directory = execute(body, nested_environment, directory, depth + 1, True, conditional)
                    if nested_directory != directory:
                        directory = None
                    environment.update({key: None for key in nested_environment if nested_environment[key] != environment.get(key)})
                else:
                    for value in choices:
                        environment[loop[2]] = {value} if not conditional else None
                        directory = execute(body, environment, directory, depth + 1, unbounded, conditional)
                continue
            if raw == '(':
                directory_stack.append((directory, dict(environment)))
                continue
            if raw.startswith(')') and directory_stack:
                directory, previous = directory_stack.pop()
                environment.clear()
                environment.update(previous)
                continue
            segments = shell_segments(raw)
            short_circuit = len(segments) > 1 and ('&&' in raw or '||' in raw)
            for command in segments:
                if re.match(r'^(?:if|case)\b', command):
                    conditional += 1
                if re.match(r'^(?:fi|esac)\b', command):
                    conditional = max(0, conditional - 1)
                command = re.sub(r'^(?:then|else|do)\s+', '', command)
                appended = re.match(r'^(?:(?:local|export|readonly)\s+)?([A-Za-z_][\w]*)\+=', command)
                if appended:
                    environment[appended[1]] = None
                    if re.search(r'\$\(|`', command):
                        effects.append(command)
                    continue
                assignment = re.match(r'^(?:(?:local|export|readonly)\s+)?([A-Za-z_][\w]*)=(.*)$', command)
                if assignment:
                    if DOTNET_INVOCATION.search(command) and len(words(assignment[2])) > 1:
                        invoke(command, environment, directory, unbounded)
                        continue
                    value = words(assignment[2])
                    for item in value[1:]:
                        assigned = re.match(r'([A-Za-z_][\w]*)\+?=', item)
                        if assigned:
                            environment[assigned[1]] = None
                    choices = expand(value[0], environment) if len(value) == 1 else None
                    selected_rows = manifest_rows(assignment[2], environment, directory) if assignment[1] in row_inputs else None
                    if selected_rows is not None:
                        choices = selected_rows
                    # Recognize this exact source-relative locator as spelling,
                    # without running dirname, cd or pwd from inspected code.
                    locator = re.fullmatch(r'"?\$\((?:CDPATH= )?cd (?:-- )?"(.*?)" && pwd(?: -P)?\)"?', assignment[2])
                    read_only_locator = locator and locators_proven and (
                        re.fullmatch(r'\$\(dirname (?:-- )?"\$\{BASH_SOURCE\[0\]\}"\)(/[.\/]+)?', locator[1])
                        or re.fullmatch(r'(?:[A-Za-z0-9_./ -]|\$[A-Za-z_][\w]*|\$\{[A-Za-z_][\w]*\})+', locator[1]))
                    if selected_rows is None and not read_only_locator and (re.search(r'\$\(|`', assignment[2]) or any('=' not in item for item in value[1:])):
                        effects.append(command)
                    if locator and locators_proven and not path.endswith(('.yml', '.yaml')):
                        source_relative = re.fullmatch(r'\$\(dirname (?:-- )?"\$\{BASH_SOURCE\[0\]\}"\)(/[.\/]+)?', locator[1])
                        if source_relative:
                            base = repository_marker + '/' + str(PurePosixPath(path).parent)
                            paths = {base + (source_relative[1] or '')}
                        else:
                            paths = expand(locator[1], environment)
                        if paths and all(value == repository_marker or value.startswith(repository_marker + '/') for value in paths):
                            roots = {posixpath.normpath(value.removeprefix(repository_marker + '/')) if value != repository_marker else '.' for value in paths}
                            if all(root != '..' and not root.startswith('../') for root in roots):
                                choices = {repository_marker + ('/' + root if root != '.' else '') for root in roots}
                    if re.search(r"'[^']*\$[^']*'", assignment[2]):
                        choices = None
                    if conditional or short_circuit:
                        old = environment.get(assignment[1])
                        choices = None if choices is None or old is None or isinstance(choices, ManifestRows) or isinstance(old, ManifestRows) else old | choices
                    environment[assignment[1]] = choices
                elif command.startswith('cd '):
                    value = words(command[3:])
                    if value[:1] == ['--']:
                        value = value[1:]
                    choices = expand(value[0], environment) if len(value) == 1 else None
                    directory = normalized(directory, next(iter(choices))) if choices and len(choices) == 1 and not conditional and not short_circuit else None
                    if directory and directory != '.' and not any(p.startswith(directory + '/') or p == directory for p in tree.entries):
                        directory = None
                else:
                    tokens = words(command)
                    effects.append(command)
                    writes = tokens[1:] if tokens and tokens[0] in ('builtin', 'command') else tokens
                    if writes[:1] == ['printf']:
                        for write_index, option in enumerate(writes[1:], 1):
                            if option == '--' or not option.startswith('-'):
                                break
                            if option.startswith('-v'):
                                destination = writes[write_index + 1] if option == '-v' and write_index + 1 < len(writes) else option[2:]
                                name = re.fullmatch(r'([A-Za-z_][\w]*)(?:\[.*\])?', destination)
                                if name:
                                    environment[name[1]] = None
                                else:
                                    environment.update({key: None for key in environment})
                                break
                    if writes and writes[0] in ('read', 'unset', 'declare', 'typeset', 'local', 'mapfile', 'readarray', 'getopts', 'let'):
                        for token in writes[1:]:
                            name = token.partition('=')[0]
                            if re.fullmatch(r'[A-Za-z_][\w]*', name):
                                environment[name] = None
                        if writes[0] in ('declare', 'typeset', 'local') and any(token.startswith('-') and 'n' in token for token in writes[1:]):
                            environment.update({key: None for key in environment})
                    if command.startswith('(('):
                        for name in re.findall(r'\b([A-Za-z_][\w]*)\s*(?:\+?=|\+\+|--)', command):
                            environment[name] = None
                    indexed = re.match(r'([A-Za-z_][\w]*)\[', command)
                    if indexed:
                        environment[indexed[1]] = None
                    if tokens and tokens[0].lower() in ('pushd', 'popd', 'eval', 'source', '.', 'set-location', 'push-location', 'pop-location', 'chdir'):
                        directory = None
                        environment.update({key: None for key in environment})
                    if tokens and tokens[0] in functions:
                        name = tokens[0]
                        called.add(name)
                        parameters = {key: values for key, values in environment.items() if not key.isdigit()}
                        for position, value in enumerate(tokens[1:], 1):
                            literal = any('$' in part and value in part for part in re.findall(r"'([^']*)'", command))
                            parameters[str(position)] = None if literal else expand(value, environment)
                        local_names = set()
                        for statement in functions[name]:
                            declaration = re.match(r'^local\s+([A-Za-z_][\w]*)', statement)
                            if declaration:
                                local_names.add(declaration[1])
                        changed_directory = execute(functions[name], parameters, directory, depth + 1, unbounded, conditional or short_circuit)
                        directory = None if (conditional or short_circuit) and changed_directory != directory else changed_directory
                        for key, values in parameters.items():
                            if not key.isdigit() and key not in local_names:
                                if conditional or short_circuit:
                                    old = environment.get(key)
                                    values = None if old is None or values is None or isinstance(old, ManifestRows) or isinstance(values, ManifestRows) else old | values
                                environment[key] = values
                    else:
                        invoke(command, environment, directory, unbounded)
        return directory

    for script, directory in scripts:
        environment = {}
        effects.clear()
        functions.clear()
        called.clear()
        directories = expand(directory, {})
        directory = normalized('.', next(iter(directories))) if directories and len(directories) == 1 else None
        if directory and directory != '.' and not any(p.startswith(directory + '/') or p == directory for p in tree.entries):
            directory = None
        execute(script.splitlines(), environment, directory)
        for name, body in list(functions.items()):
            if name not in called:
                execute(body, dict(environment), directory)
    return sorted(targets)

def scan_tree(tree, repository, exclusions, resolver=None):
    candidates, projects, identities, errors = {}, {}, {}, []
    resolver = resolver or Resolver(None, None, tree)
    @contextmanager
    def inspection(path):
        try:
            yield
        except (CensusError, OSError, UnicodeError) as error:
            entry = {'path': path, 'rule': str(error) if isinstance(error, CensusError) else 'source-read-failed'}
            if isinstance(error, CensusError) and error.target:
                entry['target'] = error.target
            errors.append(entry)

    excluded = [e for e in exclusions if e['repository'] == repository]
    def omitted(path):
        exact = [entry for entry in excluded if entry.get('scope') == 'file' and path == entry['prefix']]
        if exact:
            # An append-only amendment may authorize another exact body of the same file.
            # A revision-scoped classification cannot be reused at a later source pin,
            # and a file-bound path never falls back to a directory-scope exclusion.
            applicable = [entry for entry in exact if entry.get('sourceRevision', tree.revision) == tree.revision]
            require(bool(applicable), f'excluded-source-revision-drift:{path}')
            hashes = {value for entry in applicable for value in [entry['sha256'], *entry.get('additionalSha256', [])]}
            require(digest(tree.blob(path)) in hashes, f'excluded-fixture-source-drift:{path}')
            return True
        return any(entry.get('scope') != 'file' and (path == entry['prefix'] or path.startswith(entry['prefix'] + '/'))
                   for entry in excluded)
    paths, excluded_files = [], set()
    for path, entry in tree.entries.items():
        if entry[0] == '160000':
            continue
        with inspection(path):
            if not omitted(path):
                paths.append(path)
            elif any(item.get('scope') == 'file' and path == item['prefix'] for item in excluded):
                excluded_files.add(path)
    shell_scripts = set()
    for path in paths:
        if tree.entries[path][0] == '100755':
            with inspection(path):
                if re.match(rb'#![^\r\n]*(?:/|\s)(?:bash|sh|dash|zsh|ksh)(?:[ \t\r\n]|$)', tree.blob(path)):
                    shell_scripts.add(path)
    interesting = [p for p in paths if p in shell_scripts or PROJECT.search(p) or p.endswith(('.props', '.targets', '.cs', '.fs', '.vb', '.json', '.toml', '.yml', '.yaml', '.ps1', '.sh', '.cmd', '.bat')) or PurePosixPath(p).name.startswith('Dockerfile')]
    tree.preload(interesting)

    def add(path, kind, identity, signal, source=None):
        safe_path(path)
        require(nonblank(identity), 'invalid-surface-identity')
        key = (repository, path, kind, identity)
        candidate = candidates.setdefault(key, {'surface': dict(zip(('repository', 'path', 'kind', 'identity'), key)), 'signals': set(), 'sources': set()})
        candidate['signals'].add(signal)
        candidate['sources'].add(source or path)

    for path in sorted(p for p in paths if PROJECT.search(p)):
        with inspection(path):
            values, references, documents, linked = project_metadata(tree, path, set(paths), errors, resolver, excluded_files)
            sdks = sdk_identities(tree, path)
            project_id = PurePosixPath(path).stem
            signals = set()
            if IDENTITY.search(project_id):
                signals.add('project-identity')
            if any(IDENTITY.search(value) for value in values['_DeclaredIdentity']):
                signals.add('package-identity')
            if any(value.lower() == 'true' for value in values.get('PackAsTool', set())):
                signals.add('packed-tool')
            if values.get('ToolCommandName'):
                signals.add('tool-command')
            if any(IDENTITY.search(value) for value in values.get('ContainerRepository', set())):
                signals.add('container-identity')
            executable = any(value.lower() in ('exe', 'winexe') for value in values.get('OutputType', set()))
            web = 'microsoft.net.sdk.web' in sdks
            apphost = 'aspire.apphost.sdk' in sdks
            if executable and not web and not apphost or (web and not path.startswith('src/')):
                signals.add('executable-project')
            for kind, value, source in references:
                if kind == 'PackageReference' and value.lower() == 'system.commandline':
                    signals.add('command-line-dependency')
                if kind == 'PackageReference' and (re.search(r'ModelContextProtocol', value, re.I) or IDENTITY.search(value)):
                    signals.add('mcp-or-cli-dependency')
                elif kind == 'ProjectReference' and IDENTITY.search(PurePosixPath(value.replace('\\', '/')).stem):
                    signals.add('mcp-or-cli-dependency')
            projects[path] = {'signals': signals, 'values': values, 'documents': documents, 'linked': linked}
            for identity in {project_id, *values.get('PackageId', set()), *values.get('ToolCommandName', set()), *values.get('ContainerRepository', set())}:
                if '$(' not in identity:
                    identities.setdefault(identity.lower(), set()).add(path)
            for signal in signals:
                add(path, 'project', project_id, signal)

    consumed = {document for metadata in projects.values() for document in metadata['documents']}
    for path in paths:
        with inspection(path):
            if path.lower().endswith(('.props', '.targets')) and path not in consumed:
                document = xml(tree.text(path), path)
                local_properties = {}
                for element in document.iter():
                    if (element.text or '').strip() and not list(element):
                        local_properties.setdefault(local_name(element).lower(), set()).update(
                            expanded_values(element.text.strip(), local_properties, path, path, required=False))
                for element in document.iter():
                    name, value = local_name(element).lower(), (element.text or '').strip()
                    reference = attribute(element, 'Include') or attribute(element, 'Update') or ''
                    choices = expanded_values(value, local_properties, path, path, required=name in PROPERTY_NAMES)
                    reference_choices = expanded_values(reference, local_properties, path, path, required=name == 'packagereference')
                    if name == 'projectreference':
                        require(all('$(' not in PurePosixPath(choice.replace('\\', '/')).name for choice in reference_choices), f'unresolved-classification-metadata:{path}')
                    if (name == 'outputtype' and any(choice.lower() in ('exe', 'winexe') for choice in choices)
                            or name == 'packastool' and any(choice.lower() == 'true' for choice in choices)
                            or name == 'toolcommandname' and any(choices)
                            or name == 'containerrepository' and any(IDENTITY.search(choice) for choice in choices)
                            or name == 'packagereference' and any(choice.lower() == 'system.commandline' or re.search(r'ModelContextProtocol', choice, re.I) or IDENTITY.search(choice) for choice in reference_choices)
                            or name == 'projectreference' and any(IDENTITY.search(PurePosixPath(choice.replace('\\', '/')).stem) for choice in reference_choices)):
                        add(path, 'source', path, 'unresolved-tool-metadata')

    # Source registrations belong to the nearest enclosing project(s). Linked
    # Compile items are also inspected; a source without a project is a candidate.
    def associated(path):
        directories = [str(PurePosixPath(project).parent) for project in projects
                       if path.startswith(str(PurePosixPath(project).parent) + '/')]
        if not directories:
            return []
        nearest = max(directories, key=len)
        return [p for p in projects if str(PurePosixPath(p).parent) == nearest]

    source_paths = [p for p in paths if p.endswith(('.cs', '.fs', '.vb'))]
    for path in source_paths:
        with inspection(path):
            text = tree.text(path)
            signals = []
            if re.search(REGISTRATION.pattern, text, re.I if path.lower().endswith('.vb') else 0):
                signals.append('mcp-registration')
            if COMMAND.search(text):
                signals.append('command-line-source')
            for signal in signals:
                owners = associated(path)
                if owners:
                    for owner in owners:
                        add(owner, 'project', PurePosixPath(owner).stem, signal, path)
                        projects[owner]['signals'].add(signal)
                else:
                    add(path, 'source', path, signal)

    # Linked Compile items, including committed glob matches, belong to
    # their declaring project even when the source is outside its directory.
    for project, metadata in projects.items():
        for target in sorted(metadata['linked']):
            with inspection(target):
                text = resolver.text(target)
                for signal, pattern in [('mcp-registration', REGISTRATION), ('command-line-source', COMMAND)]:
                    if re.search(pattern.pattern, text, re.I if target.lower().endswith('.vb') else 0):
                        add(project, 'project', PurePosixPath(project).stem, signal, target)
                        metadata['signals'].add(signal)

    # Publishing names are separate exact identities: an approved project is
    # never authority to rename its package, executable command or container.
    for project, metadata in projects.items():
        if metadata['signals']:
            for property_name, prefix, signal in [('PackageId', 'package:', 'package-metadata'),
                    ('ToolCommandName', 'tool:', 'tool-metadata'), ('ContainerRepository', 'container:', 'container-metadata')]:
                for identity in metadata['values'].get(property_name, set()):
                    if '$(' not in identity:
                        add(project, 'publication', prefix + identity, signal)

    def publication(path, identity, project=None, signal='publication-entry'):
        require(nonblank(identity), f'malformed-publication:{path}')
        if project:
            project = resolve_path('_root_', project)
            require(PROJECT.search(project) is not None, f'malformed-publication:{path}')
            if project in projects and not projects[project]['signals']:
                return
        else:
            matches = ({project for project, metadata in projects.items() if image_repository(identity) in declared_container_repositories(metadata)}
                       if signal == 'container-image' else identities.get(identity.lower(), set()))
            if matches and not any(projects[p]['signals'] for p in matches):
                return
        add(path, 'publication', identity, signal)

    for path in interesting:
        with inspection(path):
            if PROJECT.search(path) or path.endswith(('.cs', '.fs', '.vb', '.props', '.targets')):
                continue
            text = tree.text(path)
            if path.endswith('.json'):
                # Only publication/tool/server metadata is parsed as JSON. Arbitrary
                # schemas, localization and documentation data are not publications.
                relevant = bool(re.fullmatch(r'(?:.*(?:release|publish)(?:[-_].*)?|\.?mcp|dotnet-tools|package)\.json', PurePosixPath(path).name, re.I)
                                or re.search(r'"mcpServers"\s*:|"servers"\s*:\s*\{|"(?:packages|containers|images)"\s*:\s*\[', text))
                if not relevant:
                    continue
                document = json_bytes(text, path)
                for document in json_documents(document, path):
                    if 'project' in document:
                        identity = document.get('packageId') or document.get('package_id') or document.get('id') or document.get('name') or document['project']
                        publication(path, identity, document['project'])
                    elif 'image' in document and isinstance(document['image'], str):
                        publication(path, document['image'], signal='container-image')
                    for section in ('mcpServers', 'servers'):
                        if section not in document:
                            continue
                        servers = document[section]
                        require(isinstance(servers, dict), f'malformed-server-configuration:{path}')
                        for identity, config in servers.items():
                            require(nonblank(identity) and isinstance(config, dict) and bool(config), f'malformed-server-configuration:{path}')
                            # Exact binding includes command/URL/arguments via the hash.
                            add(path, 'configuration', identity + ':' + digest(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()), 'developer-server-configuration')
                    if 'bin' in document and PurePosixPath(path).name == 'package.json':
                        binaries = document['bin']
                        require(isinstance(binaries, (dict, str)) and bool(binaries), f'malformed-publication:{path}')
                        if isinstance(binaries, str):
                            require(nonblank(document.get('name')), f'malformed-publication:{path}')
                            publication(path, document['name'], signal='tool-manifest')
                        else:
                            for identity, target in binaries.items():
                                require(nonblank(target), f'malformed-publication:{path}')
                                publication(path, identity + ':' + target, signal='tool-manifest')
                    if 'tools' in document and 'dotnet-tools' in path:
                        require(isinstance(document['tools'], dict), f'malformed-publication:{path}')
                        for identity in document['tools']:
                            publication(path, identity, signal='tool-manifest')
                    for collection in ('packages', 'containers', 'images'):
                        if collection not in document:
                            continue
                        require(isinstance(document[collection], list), f'malformed-publication:{path}')
                        for entry in document[collection]:
                            require(isinstance(entry, dict), f'malformed-publication:{path}')
                            project = entry.get('project')
                            identity = entry.get('packageId') or entry.get('package_id') or entry.get('id') or entry.get('image') or entry.get('repository') or entry.get('name') or project
                            publication(path, identity, project)
            elif path.endswith('.toml') and 'config' in PurePosixPath(path).name:
                try:
                    document = tomllib.loads(text)
                except tomllib.TOMLDecodeError:
                    raise CensusError(f'malformed-server-configuration:{path}') from None
                servers = document.get('mcp_servers', {})
                require(isinstance(servers, dict), f'malformed-server-configuration:{path}')
                for identity, config in servers.items():
                    require(nonblank(identity) and isinstance(config, dict) and bool(config), f'malformed-server-configuration:{path}')
                    add(path, 'configuration', identity + ':' + digest(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()), 'developer-server-configuration')
            elif path in shell_scripts or path.endswith(('.yml', '.yaml', '.sh', '.ps1', '.cmd', '.bat')) or PurePosixPath(path).name.startswith('Dockerfile'):
                if path.endswith(('.yml', '.yaml')) and not (path.startswith('.github/workflows/') or re.search(r'''(?m)\b(?:image|images|newName|kind|container|containers|services)["']?\s*:|\b(?:dotnet|docker|podman)\s''', text)):
                    continue
                # Every literal project invocation and proprietary package/container
                # identity is checked, including orphan entries after source removal.
                if path.startswith('.github/workflows/'):
                    text = expand_workflow_projects(text, path)
                scripts = script_blocks(text, path)
                for target in static_project_targets(tree, text, path, errors, scripts):
                    if target in projects:
                        publication(path, target, target, 'project-publication-reference')
                    else:
                        publication(path, target, target, 'orphan-project-reference')
                text = re.sub(r'\$\{\{.*?\}\}', '', text, flags=re.S)
                # Keep image scalars on their own line. A mapping's repository
                # belongs to that image block, never to a following YAML key.
                lines = text.splitlines()
                # YAML flow mappings share the same image/newName keys as block
                # mappings. Limit values to literal scalars and keep exact identity.
                for match in re.finditer(r'''(?:^|[\n{,])[ \t]*(?:-[ \t]*)?["']?(?:image|newName)["']?[ \t]*:[ \t]*["']?([A-Za-z0-9][A-Za-z0-9_./:@-]*)''', text):
                    identity = match[1]
                    if not identity.endswith(':'):
                        publication(path, identity, signal='container-image')
                for match in re.finditer(r'''["']?image["']?[ \t]*:[ \t]*\{[^{}\n]*?["']?repository["']?[ \t]*:[ \t]*["']?([A-Za-z0-9][A-Za-z0-9_./:@-]*)''', text):
                    publication(path, match[1], signal='container-image')
                if path.endswith(('.yml', '.yaml')):
                    for identity in build_action_images(lines):
                        publication(path, identity, signal='container-image')

                for index, line in enumerate(lines):
                    match = re.match(r'^(\s*)(?:-\s*)?image:[ \t]*(.*)$', line)
                    if not match:
                        continue
                    try:
                        scalar_tokens = shlex.split(match[2], comments=True)
                    except ValueError:
                        scalar_tokens = []
                    scalar = scalar_tokens[0] if scalar_tokens else ''
                    if scalar and not scalar.startswith('#'):
                        if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./:@-]*', scalar) and not scalar.endswith(':'):
                            publication(path, scalar, signal='container-image')
                    else:
                        indent = len(match[1])
                        for child in lines[index + 1:]:
                            if not child.strip() or child.lstrip().startswith('#'):
                                continue
                            if len(child) - len(child.lstrip()) <= indent:
                                break
                            repository_match = re.match(r'^[ \t]+repository:[ \t]*["\']?([A-Za-z0-9][A-Za-z0-9_./:@-]*)', child)
                            if repository_match:
                                publication(path, repository_match[1], signal='container-image')
                                break
                command_lines = [line for script, _ in scripts for line in script.splitlines()]
                if path.endswith(('.yml', '.yaml')):
                    command_lines.extend(lines)  # Other YAML formats also carry literal commands.
                for line in command_lines:
                    try:
                        command = shlex.split(line, comments=True)
                    except ValueError:
                        continue  # Multiline shell fragments are inspected on their literal lines.
                    for index, token in enumerate(command):
                        following = command[index + 1:]
                        if token == 'dotnet' and following[:2] == ['tool', 'install']:
                            arguments = iter(following[2:])
                            for value in arguments:
                                if value in ('--version', '--tool-path', '--configfile', '--add-source', '--framework'):
                                    next(arguments, None)
                                elif value.startswith('-'):
                                    continue
                                else:
                                    if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', value):
                                        publication(path, value, signal='tool-install')
                                    break
                        if token in ('docker', 'podman') and following:
                            while following and following[0].startswith('-'):
                                option = following.pop(0)
                                if option in ('--context', '-c', '--host', '-H', '--config', '--log-level', '-l') and following:
                                    following.pop(0)
                            if following[:1] == ['image']:
                                following = following[1:]
                            if not following:
                                continue
                            if following[0] == 'push' and len(following) > 1:
                                value = next((value for value in following[1:] if not value.startswith('-')), '')
                                if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./:@-]*', value):
                                    publication(path, value, signal='container-image')
                            elif following[0] == 'build' or following[:2] == ['buildx', 'build']:
                                for offset, value in enumerate(following):
                                    identity = (following[offset + 1] if value in ('-t', '--tag') and offset + 1 < len(following)
                                                else value.partition('=')[2] if value.startswith(('--tag=', '-t=')) else '')
                                    if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./:@-]*', identity):
                                        publication(path, identity, signal='container-image')
                tokens = set(re.findall(r'(?<![\w.])([A-Za-z][A-Za-z0-9_.-]*(?:[.-](?:mcp|cli)))(?![\w.])', text, re.I))
                for token in tokens:
                    publication(path, token, signal='package-or-container-reference')
    errors.sort(key=lambda error: (error['path'], error['rule'], error.get('target', '')))
    return candidates, sorted(p for p, entry in tree.entries.items() if entry[0] == '160000'), excluded, errors, excluded_files


def scan(workspace, revision, baseline_path, index_path, today):
    revision = git(workspace, 'rev-parse', '--verify', '--end-of-options', revision + '^{commit}')
    require(SHA.fullmatch(revision) is not None, 'invalid-parent-revision')
    parent = Tree(workspace, revision)
    roots = declarations(parent)
    context = Workspace(workspace, parent, roots)
    policy, baseline_roots, allowed, exclusions, exceptions, provenance = load_policy(workspace, parent, baseline_path, index_path, today)
    report = {'schema': SCHEMA, 'status': 'passed', 'parentRevision': revision, 'utcDate': today.isoformat(),
              'policy': provenance, 'repositories': [], 'surfaces': [], 'stale': [], 'errors': []}
    observed, inspected = set(), set()
    for repository, gitlink in roots.items():
        summary = {'repository': repository, 'gitlink': gitlink, 'nestedGitlinks': [], 'exclusions': [], 'status': 'passed',
                   'crossTreeReads': []}
        report['repositories'].append(summary)
        resolver = None
        try:
            require(repository in baseline_roots, 'unapproved-root')
            tree = context.tree(repository, gitlink)
            resolver = Resolver(context, repository, tree)
            candidates, nested, scoped, source_errors, excluded_files = scan_tree(tree, repository, exclusions, resolver)
            if source_errors:
                summary['status'] = 'failed'
                summary['inspectionComplete'] = False
                report['errors'].extend({'repository': repository, 'gitlink': gitlink, **error} for error in source_errors)
            summary['nestedGitlinks'] = nested
            summary['exclusions'] = scoped
            summary['committedEntries'] = len(tree.entries)
            summary['classification'] = baseline_roots[repository]['classification']
            for key, candidate in sorted(candidates.items()):
                observed.add(key)
                entry = {**candidate, 'gitlink': gitlink, 'signals': sorted(candidate['signals']), 'sources': sorted(candidate['sources'])}
                allowance = allowed.get(key)
                exception = exceptions.get(key)
                if exception:
                    entry.update(status='exception', classification='migration-exception', owner=exception['owner'], expires=exception['expires'])
                elif (key[2] == 'publication' and set(candidate['signals']) <= {'tool-install', 'tool-manifest', 'package-or-container-reference'}
                      and not (PurePosixPath(key[1]).name == 'package.json' and 'tool-manifest' in candidate['signals'])
                      and any(t['identity'].lower() == key[3].lower() for t in policy['toolIdentities'])):
                    tool = next(t for t in policy['toolIdentities'] if t['identity'].lower() == key[3].lower())
                    entry.update(status='approved', classification=tool['classification'], row=tool['row'])
                elif allowance:
                    extra = set(candidate['signals']) - set(allowance['signals'])
                    try:
                        # A compilation closure binds requested labels, cross-tree members included.
                        closure = ({source['path']: source['sha256'] for source in compilation_closure(tree, allowance['surface']['path'], resolver, excluded_files=excluded_files)}
                                   if 'sourcePrefix' in allowance and allowance.get('compilationClosure') else None)
                        source_changes = [source['path'] for source in allowance.get('sources', [])
                                          if (closure.get(source['path']) != source['sha256'] if closure is not None else
                                              source['path'] not in tree.entries or digest(tree.blob(source['path'])) != source['sha256'])]
                        if 'sourcePrefix' in allowance:
                            prefix = allowance['sourcePrefix'] + '/'
                            expected_paths = {source['path'] for source in allowance['sources']}
                            actual_paths = set(closure) if closure is not None else {path for path in tree.entries if path.startswith(prefix)}
                            source_changes = sorted(set(source_changes) | (expected_paths ^ actual_paths))
                    except (CensusError, OSError, UnicodeError) as error:
                        source_changes = None
                        summary['status'] = 'failed'
                        summary['inspectionComplete'] = False
                        report['errors'].append({'repository': repository, 'gitlink': gitlink, 'path': key[1],
                            'rule': str(error) if isinstance(error, CensusError) else 'source-read-failed',
                            **({'target': error.target} if isinstance(error, CensusError) and error.target else {})})
                    if source_changes is None:
                        entry.update(status='rejected', classification=allowance['classification'], row=allowance['row'],
                                     reason='allowance-source-inspection-failed')
                    elif extra or source_changes:
                        entry.update(status='rejected', classification=allowance['classification'], row=allowance['row'],
                                     reason='allowance-signal-or-source-drift', unexpectedSignals=sorted(extra), changedSources=source_changes)
                    else:
                        entry.update(status='approved', classification=allowance['classification'], row=allowance['row'])
                else:
                    entry.update(status='rejected', classification='unapproved', reason='new-proprietary-surface')
                report['surfaces'].append(entry)
                if entry['status'] == 'rejected':
                    summary['status'] = 'failed'
            if summary.get('inspectionComplete', True):
                inspected.add(repository)
        except (CensusError, OSError, UnicodeError) as error:
            summary['status'] = 'failed'
            summary['inspectionComplete'] = False
            report['errors'].append({'repository': repository, 'gitlink': gitlink, 'rule': str(error) if isinstance(error, CensusError) else 'reference-read-failed'})
        if resolver is not None:
            # Every substituted blob read for this root, with its exact pin and hash.
            summary['crossTreeReads'] = resolver.provenance()
    for key, entry in sorted(allowed.items()):
        if key not in observed and (key[0] in inspected or key[0] not in roots):
            report['stale'].append({'surface': entry['surface'], 'row': entry['row'], 'classification': entry['classification']})
    for repository in sorted(set(baseline_roots) - set(roots)):
        report['stale'].append({'repository': repository, 'classification': baseline_roots[repository]['classification'], 'reason': 'root-removed'})
    if report['errors'] or any(s['status'] == 'rejected' for s in report['surfaces']):
        report['status'] = 'failed'
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, default=ROOT)
    parser.add_argument('--revision', default='HEAD')
    parser.add_argument('--baseline', type=Path, default=Path(__file__).with_name('baseline.json'))
    parser.add_argument('--amendments', type=Path, default=Path(__file__).with_name('amendments.json'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        require_evidence_credentials()
    except ShortEvidenceCredentialError as error:
        print(sanitized(f'Proprietary surface census refused: {error}'), file=sys.stderr)
        return 1
    try:
        report = scan(args.workspace.resolve(), args.revision, args.baseline, args.amendments, datetime.now(timezone.utc).date())
    except (CensusError, OSError, UnicodeError, TypeError, KeyError, AttributeError) as error:
        report = {'schema': SCHEMA, 'status': 'failed', 'errors': [{'rule': str(error) if isinstance(error, CensusError) else 'invalid-policy-or-source'}]}
    rendered = sanitized(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True) + '\n')
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding='utf-8')
    except OSError:
        print('Proprietary surface census failed: report-write-failed', file=sys.stderr)
        return 1
    print(rendered, end='')
    for entry in report.get('surfaces', []):
        if entry['status'] == 'rejected':
            surface = entry['surface']
            print(sanitized(f"rejected: {surface['repository']}@{entry['gitlink']} {surface['path']} [{surface['identity']}] signals={','.join(entry['signals'])}"), file=sys.stderr)
    for error in report.get('errors', []):
        print(sanitized('error: ' + json.dumps(error, sort_keys=True)), file=sys.stderr)
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
