"""Execute the CI shell hooks with controlled tools; real runner tests live beside these."""
from __future__ import annotations

import ast
import ctypes.util
import errno
import functools
import json
import contextlib
import base64
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import threading
import time
import traceback
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch
from zipfile import ZipFile

import ci

HERE = Path(__file__).resolve().parent
SOURCE_PACKAGE_VERSIONS = {
    'Google.Protobuf': ('Include', '3.36.2'),
    'Grpc.Core.Api': ('Include', '2.85.0'),
    'Grpc.Net.Client': ('Include', '2.85.0'),
    'Grpc.Net.Common': ('Include', '2.85.0'),
    'Grpc.Reflection': ('Include', '2.85.0'),
    'Microsoft.Extensions.AI.Abstractions': ('Include', '11.1.0'),
    'Microsoft.Extensions.Caching.Abstractions': ('Include', '11.0.0'),
    'Hexalith.Commons.UniqueIds': ('Update', '3.0.9'),
    'Microsoft.CodeAnalysis.Analyzers': ('Update', '5.12.0'),
    'Microsoft.CodeAnalysis.Common': ('Update', '5.12.0'),
    'Microsoft.CodeAnalysis.CSharp': ('Update', '5.12.0'),
    'StackExchange.Redis': ('Update', '3.5.0'),
}

TOOL = r'''#!/usr/bin/env python3
import hashlib, json, os, pathlib, shutil, sys
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
root = pathlib.Path(os.environ['FIXTURE_ROOT'])

def log_call(name, args):
    with (root / 'calls.jsonl').open('a') as log:
        log.write(json.dumps([name, os.getcwd(), *args]) + '\n')

log_call(name, args)
mode = os.environ.get('FIXTURE_MODE', '')
if name == 'timeout':
    command = args[3:]
    if mode == 'build-timeout' and command[:2] == ['dotnet', 'build']:
        sys.exit(124)
    if mode == 'vector-timeout' and any(value.endswith('run-vectors.py') for value in command):
        sys.exit(124)
    if '-m' in command and 'venv' in command:
        python = pathlib.Path(command[-1]) / 'bin/python'
        python.parent.mkdir(parents=True)
        python.symlink_to(sys.executable)
        python.with_name('python3').symlink_to(sys.executable)
        (python.parent.parent / 'pyvenv.cfg').write_text('home = ' + str(pathlib.Path(sys.executable).parent) + '\ninclude-system-site-packages = false\n')
        site = python.parent.parent / ('lib/python' + str(sys.version_info.major) + '.' + str(sys.version_info.minor) + '/site-packages')
        site.mkdir(parents=True)
        (site / 'ci_prepared_only.py').write_text('marker = "prepared-venv-only"\n')
        sys.exit(0)
    if '-m' in command and 'pip' in command:
        sys.exit(0)
    if '-c' in command and 'jsonschema' in command[-1]:
        print('4.26.0'); sys.exit(0)
    if len(command) > 1 and command[1].endswith('tools/live-topology/ci.py'):
        import runpy
        from unittest.mock import patch
        sys.argv = command[1:]
        with patch('pathlib.Path.home', return_value=root / 'home'):
            runpy.run_path(command[1], run_name='__main__')
        sys.exit(0)
    # The synthetic tools share this script. Preserve both call records while
    # avoiding a second interpreter startup for unchanged fixture executables.
    executable = shutil.which(command[0])
    if (executable is None or pathlib.Path(executable).resolve().parent != (root / 'stub-bin').resolve()
            or pathlib.Path(executable).read_bytes() != pathlib.Path(__file__).read_bytes()):
        os.execvp(command[0], command)
    name = pathlib.Path(executable).name
    args = command[1:]
    log_call(name, args)
if name == 'dotnet':
    with (root / 'dotnet-package-caches.jsonl').open('a') as caches:
        caches.write(json.dumps({'args': args, 'cache': os.environ.get('NUGET_PACKAGES'),
                                 'overrides': os.environ.get('CustomAfterMicrosoftCommonTargets'),
                                 'afterDirectory': os.environ.get('CustomAfterDirectoryBuildTargets'),
                                 'restoreConfig': os.environ.get('RestoreConfigFile'),
                                 'httpCache': os.environ.get('NUGET_HTTP_CACHE_PATH')}) + '\n')
    if '--Topology:PrepareNativeCatalog=true' in args:
        if mode == 'catalog-bundle-preparation-failure':
            print('selected owner preparation refused', file=sys.stderr)
            sys.exit(23)
        assert os.environ['MCPCLI_NATIVE_SOURCE_FIXTURES_SHA256']
        assert os.environ['MCPCLI_NATIVE_READER_AUDIT_SHA256']
        assert os.environ['McpCliCurrentNativeProfile'] == 'true'
        bundle = pathlib.Path(next(arg.split('=', 1)[1] for arg in args if arg.startswith('--Topology:NativeCatalogBundlePath=')))
        bundle.mkdir()
        files = {}
        for relative in ('tenants/owner.dll', 'parties/owner.dll', 'projects/owner.dll', 'evidence.json'):
            path = bundle / relative
            path.parent.mkdir(exist_ok=True)
            path.write_text(relative)
            files[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        (bundle / 'manifest.json').write_text(json.dumps({'schemaVersion': 1, 'files': files}))
        sys.exit(0)
    if '-list' in args and args[-1] == 'full/json':
        modules = root / 'tools/conformance-vectors/v1/current/modules'
        plans = root / 'tools/live-topology/plans-current'
        operations = sorted(json.loads(path.read_text())['operation'] for path in modules.rglob('*.vector.json')
                            if (plans / (json.loads(path.read_text())['operation'] + '.json')).is_file())
        cases = ['Hexalith.McpCli.Integration.Tests.GatewaySmokeTests.AuthenticatedQueryReturnsSuccessfulDocument',
                 'Hexalith.McpCli.Integration.Tests.ProjectsReadQualificationTests.QualifiesPopulatedReadsAndAccessDenial',
                 'Hexalith.McpCli.Integration.Tests.SharedHeadBoundaryTests.SharedHeadsPreserveAuthorizationAndDeactivationSafety']
        cases += ['Hexalith.McpCli.Integration.Tests.LiveVectorTests.ApprovedVectorHasPersistentSemantics(operation: "'+operation+'")' for operation in operations]
        if mode == 'missing-discovered-case': cases.pop()
        if mode == 'extra-discovered-case': cases.append('Hexalith.McpCli.Integration.Tests.OtherTests.Unexpected')
        if mode == 'other-namespace-discovered-case': cases.append('Other.Namespace.OtherTests.Unexpected')
        if mode == 'duplicate-discovered-case': cases.append(cases[0])
        rows = []
        for case in cases:
            class_name, method = case.partition('(')[0].rsplit('.', 1)
            rows.append({'Class': class_name, 'Method': method, 'Explicit': False, 'DisplayName': case})
        if mode == 'wrong-discovered-class': rows[0]['Class'] = 'Other.Namespace.OtherTests'
        if mode == 'wrong-discovered-method': rows[0]['Method'] = 'UnrelatedTest'
        if mode == 'wrong-discovered-identity-split':
            rows[0]['Class'], class_leaf = rows[0]['Class'].rsplit('.', 1)
            rows[0]['Method'] = class_leaf + '.' + rows[0]['Method']
        if mode == 'explicit-discovered-case': rows[0]['Explicit'] = True
        if mode == 'changed-discovery-binary': pathlib.Path(args[0]).write_bytes(b'different during discovery')
        print(json.dumps(rows))
        if mode == 'colored-discovery' and '-nocolor' not in args:
            print('\x1b[0m')
        sys.exit(0)
    def write_advisory_cache(http_dir, revision, updated, update_doc):
        http = pathlib.Path(http_dir) / 'fixture'; http.mkdir(parents=True, exist_ok=True)
        pages = [
            {'@name': 'base', '@id': 'https://data.nuget.org/v3-vulnerabilities/revision/base.json', '@updated': '2026-11-16T00:00:00Z'},
            {'@name': 'update', '@id': 'https://data.nuget.org/v3-vulnerabilities/' + revision + '/update.json', '@updated': updated},
        ]
        (http / 'vuln_index.dat').write_text(json.dumps(pages))
        (http / 'vuln_data_base.dat').write_text('{}')
        (http / 'vuln_data_update.dat').write_text(json.dumps(update_doc))
    if args[0] == 'build' and os.environ.get('NUGET_HTTP_CACHE_PATH'):
        http_dir = os.environ['NUGET_HTTP_CACHE_PATH']
        if not (pathlib.Path(http_dir) / 'fixture/vuln_index.dat').is_file():
            write_advisory_cache(http_dir, 'revision', '2026-11-16T00:00:00Z', {})
    if args == ['--version']:
        if mode == 'missing-sdk':
            print('A compatible .NET SDK was not found.', file=sys.stderr); sys.exit(145)
        print('11.0.101' if mode == 'sdk-patch-rollforward' else '11.0.100')
    elif args == ['--list-runtimes']:
        version = '12.0.0' if mode == 'wrong-managed-runtime' else '11.0.1'
        print('Microsoft.NETCore.App ' + version + ' [fixture/shared/Microsoft.NETCore.App]')
        if mode != 'missing-managed-aspnet': print('Microsoft.AspNetCore.App ' + version + ' [fixture/shared/Microsoft.AspNetCore.App]')
    elif args[0] == 'restore':
        import xml.etree.ElementTree as ET
        if mode == 'advisory-nu1902-failure' and 'Hexalith.Tenants' in args[1]:
            print("src/Hexalith.Tenants/Hexalith.Tenants.csproj : error NU1902: Package 'Hexalith.EventStore.Gateway' 7.6.0 has a known moderate severity vulnerability, https://github.com/advisories/GHSA-example", file=sys.stderr)
            sys.exit(1)
        if mode == 'advisory-retry-nu1902' and pathlib.Path(os.environ['NUGET_HTTP_CACHE_PATH']).name == 'source-http-retry-1' and 'Hexalith.Tenants' in args[1]:
            print("src/Hexalith.Tenants/Hexalith.Tenants.csproj : error NU1902: Package 'Hexalith.EventStore.Gateway' 7.6.0 has a known moderate severity vulnerability, https://github.com/advisories/GHSA-retry", file=sys.stderr)
            sys.exit(1)
        project = pathlib.Path(args[1]); private = project.parent
        cache = pathlib.Path(os.environ['NUGET_PACKAGES'])
        if not cache.is_dir() or not any(cache.iterdir()):
            shutil.copytree(root / 'package-cache', cache, dirs_exist_ok=True)
        if mode == 'advisory-retry-missing-archive' and pathlib.Path(os.environ['NUGET_HTTP_CACHE_PATH']).name == 'source-http-retry-1':
            target_archive = cache / 'hexalith.eventstore.gateway/7.6.0/hexalith.eventstore.gateway.7.6.0.nupkg'
            if target_archive.exists():
                target_archive.unlink()
        assets_path = private / 'obj/project.assets.json'
        if project.name == 'audit.csproj':
            libraries = {}
            for package in ET.parse(project).getroot().iter('PackageReference'):
                include, version = package.get('Include'), package.get('Version')
                if include and version:
                    identity = include + '/' + version.strip('[]')
                    libraries[identity] = {'type':'package','sha512': __import__('base64').b64encode(hashlib.sha512(identity.encode()).digest()).decode()}
            assets = {'libraries': libraries, 'project': {'frameworks': {'net11.0': {}}, 'restore': {
                'restoreAuditProperties': {'enableAudit': 'true', 'auditLevel': 'low', 'auditMode': 'all'},
                'warningProperties': {'allWarningsAsErrors': True}}}}
        else:
            # Source fixtures model the full restored graph, including transitive runtime assets.
            assets = json.loads(assets_path.read_text())
            if mode == 'advisory-zero-exit-nu1902' and 'Hexalith.Tenants' in args[1]:
                assets['logs'] = [{'code': 'NU1902', 'level': 'Warning', 'libraryId': 'Hexalith.EventStore.Gateway',
                                   'message': "Package 'Hexalith.EventStore.Gateway' 7.6.0 has a known vulnerability"}]
            if mode == 'advisory-zero-exit-weakened-policy' and 'Hexalith.Tenants' in args[1]:
                assets['project']['restore']['restoreAuditProperties']['auditLevel'] = 'moderate'
        assets['packageFolders'] = {str(cache): {}}
        assets_path.parent.mkdir(exist_ok=True)
        assets_path.write_text(json.dumps(assets))
        if project.stem == 'Hexalith.Projects.Server':
            adapter = project.parent.parent / 'Hexalith.Projects.EventStoreExtensions' / 'obj/project.assets.json'
            adapter.parent.mkdir(parents=True, exist_ok=True)
            if mode == 'advisory-projects-adapter-nowarn':
                assets['project']['restore']['warningProperties']['noWarn'] = ['NU1903']
            adapter.write_text(json.dumps(assets))
        http_path = os.environ['NUGET_HTTP_CACHE_PATH']
        is_retry_1 = pathlib.Path(http_path).name == 'source-http-retry-1'
        is_module_audit = project.name == 'audit.csproj'
        if mode == 'advisory-missing-source-index' and not is_module_audit:
            pathlib.Path(http_path).mkdir(parents=True, exist_ok=True)
        elif mode == 'advisory-source-rotation' and (is_retry_1 or is_module_audit):
            write_advisory_cache(http_path, 'rev2', '2026-11-17T00:00:00Z',
                                 {'unrelated.pkg': [{'url': 'https://github.com/advisories/GHSA-rot2', 'severity': 1, 'versions': '[1.0.0, 2.0.0)'}]})
        elif mode in ('advisory-second-rotation', 'advisory-retry-unavailable') and is_retry_1:
            write_advisory_cache(http_path, 'rev2', '2026-11-17T00:00:00Z',
                                 {'unrelated.pkg': [{'url': 'https://github.com/advisories/GHSA-rot2', 'severity': 1, 'versions': '[1.0.0, 2.0.0)'}]})
        elif mode == 'advisory-module-rotation' and is_module_audit:
            write_advisory_cache(http_path, 'rev2', '2026-11-17T00:00:00Z',
                                 {'unrelated.pkg': [{'url': 'https://github.com/advisories/GHSA-mod2', 'severity': 1, 'versions': '[1.0.0, 2.0.0)'}]})
        elif mode == 'advisory-module-drift-fail' and is_module_audit:
            write_advisory_cache(http_path, 'revision', '2026-11-16T00:00:00Z', {'tampered.module': []})
        else:
            write_advisory_cache(http_path, 'revision', '2026-11-16T00:00:00Z', {})
        if mode == 'advisory-ambiguous-source-index' and not is_module_audit:
            write_advisory_cache(pathlib.Path(http_path) / 'second', 'revision', '2026-11-16T00:00:00Z', {})
    elif args[0] == 'build':
        if mode in ('build-failure', 'build-stdout-failure') and 'Tenants' in args[1]:
            print('named source build failure', file=sys.stdout if mode == 'build-stdout-failure' else sys.stderr); sys.exit(23)
        if args[1] == 'src/Hexalith.Tenants/Hexalith.Tenants.csproj':
            # The pinned Tenants props append these even when TreatWarningsAsErrors is true.
            assets = pathlib.Path.cwd() / pathlib.Path(args[1]).parent / 'obj/project.assets.json'
            document = json.loads(assets.read_text())
            warnings = document['project']['restore']['warningProperties']
            warnings['warnNotAsError'] = [] if '-p:WarningsNotAsErrors=' in args else ['NU1901', 'NU1902', 'NU1903', 'NU1904']
            assets.write_text(json.dumps(document))
            http_path = pathlib.Path(os.environ['NUGET_HTTP_CACHE_PATH'])
            if mode == 'advisory-missing-post-build-index':
                (http_path / 'fixture/vuln_index.dat').unlink()
            elif mode == 'advisory-ambiguous-post-build-index':
                write_advisory_cache(http_path / 'second', 'revision', '2026-11-16T00:00:00Z', {})
            elif mode == 'advisory-changed-post-build-index':
                write_advisory_cache(http_path, 'new-revision', '2026-11-17T00:00:00Z', {})
    elif args[0] == 'msbuild':
        print('4.0.3' if mode == 'wrong-package-cohort' else '7.6.0')
    sys.exit(0)
if name == 'dapr':
    print('CLI version: ' + ('1.18.0' if mode == 'wrong-dapr-cli' else '1.19.1') + '\nRuntime version: ' + ('1.19.1' if mode == 'wrong-dapr' else '1.19.3'))
elif name == 'docker' and mode == 'docker-unavailable':
    print('Cannot connect to the Docker daemon', file=sys.stderr); sys.exit(1)
elif name == 'daprd':
    print('1.19.3')
elif name == 'aspire':
    if args and args[0] == 'setup':
        if mode == 'bundle-setup-failure': sys.exit(18)
        for relative in ('dcp/dcp', 'dashboard/Aspire.Dashboard', 'managed/aspire-managed'):
            if mode == 'incomplete-bundle' and relative == 'dcp/dcp': continue
            file = pathlib.Path(args[args.index('--install-path') + 1]) / 'bundle' / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            wrong = mode == 'bundle-home-mismatch' and relative == 'managed/aspire-managed' and file.parents[2] == pathlib.Path.home() / '.aspire'
            file.write_text('corrupted managed bundle' if wrong else 'qualified bundle')
    else:
        print('17.0.1+unqualified' if mode == 'wrong-aspire' else '17.0.2+qualified')
elif name == 'curl':
    destination = pathlib.Path(args[args.index('-o') + 1])
    if mode == 'corrupted-aspire-archive': destination.write_bytes(b'unqualified archive')
    elif any('vulnerabilities/' in value for value in args):
        headers_file = pathlib.Path(args[args.index('--dump-header') + 1])
        if mode == 'advisory-feed-unavailable' or (mode == 'advisory-retry-unavailable' and destination.parent.name == 'source-advisories-retry-1'):
            headers_file.write_text('HTTP/2 503\r\nRetry-After: 30\r\n\r\n')
            print('curl: (22) The requested URL returned error: 503', file=sys.stderr)
            sys.exit(22)
        private = destination.parent.parent
        name = 'vuln_index.dat' if destination.stem == 'index' else 'vuln_data_' + destination.stem + '.dat'
        if mode == 'advisory-source-persistent-mismatch':
            pages = [
                {'@name': 'base', '@id': 'https://data.nuget.org/v3-vulnerabilities/revision/base.json', '@updated': '2026-11-16T00:00:00Z'},
                {'@name': 'update', '@id': 'https://data.nuget.org/v3-vulnerabilities/revision/update.json', '@updated': '2026-11-16T00:00:00Z'},
            ]
            docs = {'base': {}, 'update': {'drifted.pkg': [{'url': 'https://github.com/advisories/GHSA-drift', 'severity': 1, 'versions': '[1.0.0, 2.0.0)'}]}}
            destination.write_text(json.dumps(pages if destination.stem == 'index' else docs[destination.stem]))
            headers_file.write_text('HTTP/2 200\r\nETag: "drift"\r\n\r\n')
        elif mode in ('advisory-source-rotation', 'advisory-retry-unavailable', 'advisory-retry-nu1902', 'advisory-retry-missing-archive'):
            pages = [
                {'@name': 'base', '@id': 'https://data.nuget.org/v3-vulnerabilities/revision/base.json', '@updated': '2026-11-16T00:00:00Z'},
                {'@name': 'update', '@id': 'https://data.nuget.org/v3-vulnerabilities/rev2/update.json', '@updated': '2026-11-17T00:00:00Z'},
            ]
            docs = {'base': {}, 'update': {'unrelated.pkg': [{'url': 'https://github.com/advisories/GHSA-rot2', 'severity': 1, 'versions': '[1.0.0, 2.0.0)'}]}}
            destination.write_text(json.dumps(pages if destination.stem == 'index' else docs[destination.stem]))
            headers_file.write_text('HTTP/2 200\r\nETag: "rev2"\r\n\r\n')
        elif mode == 'advisory-second-rotation':
            is_retry_snapshot = destination.parent.name == 'source-advisories-retry-1'
            rev = 'rev3' if is_retry_snapshot else 'rev2'
            upd = '2026-11-18T00:00:00Z' if is_retry_snapshot else '2026-11-17T00:00:00Z'
            pages = [
                {'@name': 'base', '@id': 'https://data.nuget.org/v3-vulnerabilities/revision/base.json', '@updated': '2026-11-16T00:00:00Z'},
                {'@name': 'update', '@id': 'https://data.nuget.org/v3-vulnerabilities/' + rev + '/update.json', '@updated': upd},
            ]
            docs = {'base': {}, 'update': {'unrelated.pkg': [{'url': 'https://github.com/advisories/GHSA-' + rev, 'severity': 1, 'versions': '[1.0.0, 2.0.0)'}]}}
            destination.write_text(json.dumps(pages if destination.stem == 'index' else docs[destination.stem]))
            headers_file.write_text('HTTP/2 200\r\nETag: "' + rev + '"\r\n\r\n')
        elif mode == 'advisory-module-rotation' and (private / 'http/fixture').is_dir():
            pages = [
                {'@name': 'base', '@id': 'https://data.nuget.org/v3-vulnerabilities/revision/base.json', '@updated': '2026-11-16T00:00:00Z'},
                {'@name': 'update', '@id': 'https://data.nuget.org/v3-vulnerabilities/rev2/update.json', '@updated': '2026-11-17T00:00:00Z'},
            ]
            docs = {'base': {}, 'update': {'unrelated.pkg': [{'url': 'https://github.com/advisories/GHSA-mod2', 'severity': 1, 'versions': '[1.0.0, 2.0.0)'}]}}
            destination.write_text(json.dumps(pages if destination.stem == 'index' else docs[destination.stem]))
            headers_file.write_text('HTTP/2 200\r\nETag: "mod2"\r\n\r\n')
        else:
            cache_root = private / ('http/fixture' if (private / 'http/fixture').is_dir() else 'source-http/fixture')
            shutil.copyfile(cache_root / name, destination)
            headers_file.write_text('HTTP/2 200\n')
    elif any('nuget.org/' in value for value in args):
        name = destination.name
        package = next((root / 'package-cache').rglob(name))
        shutil.copyfile(package, destination)
    else: shutil.copyfile(root / 'aspire-fixture.tar.gz', destination)
elif name == 'git':
    if args[:1] == ['--no-replace-objects']:
        args = args[1:]
    drift_path = root / 'source-drift.json'
    drift = json.loads(drift_path.read_text()) if drift_path.exists() else {}
    source_mode = drift.get('mode') if pathlib.Path.cwd().name == drift.get('source') else ''
    if args[0] == 'clone':
        shutil.copytree(args[-2],args[-1])
    elif args == ['ls-files','-z']:
        for path in pathlib.Path.cwd().rglob('*'):
            if path.is_file() and path.name != '.git':sys.stdout.write(str(path.relative_to(pathlib.Path.cwd()))+'\0')
    elif args[0] == 'config':
        for module in ('EventStore', 'Tenants', 'Parties', 'Projects', 'Platform'):
            if mode != 'undeclared-source' or module != 'Parties':
                print('submodule.' + module + '.path references/Hexalith.' + module)
    elif args[:2] == ['ls-tree', 'HEAD']:
        print('160000 commit ' + 'a' * 40 + '\t' + args[-1])
    elif args[0] == 'init':
        (pathlib.Path.cwd() / '.git').mkdir(exist_ok=True)
    elif args[:2] == ['remote', 'add']:
        pass
    elif args[0] == 'fetch':
        pass
    elif args[0] == 'checkout':
        cwd = pathlib.Path.cwd()
        if cwd.name == 'Hexalith.Projects':
            for project in ('Hexalith.Projects.Server', 'Hexalith.Projects.Workers'):
                source = root / 'references/Hexalith.Projects/src' / project
                destination = cwd / 'src' / project
                if source.is_dir() and not destination.exists():
                    shutil.copytree(source, destination)
            (cwd / '.git').mkdir(exist_ok=True)
    elif args == ['rev-parse', '--show-toplevel']:
        print(root if mode == 'copied-source' else pathlib.Path.cwd())
    elif args == ['rev-parse', 'HEAD:references/Hexalith.Builds']:
        print('b' * 40)
    elif args[0] == 'rev-parse' and args[-1].endswith('^{commit}'):
        print('a' * 40)
    elif args == ['rev-parse', 'HEAD']:
        print(('e' if source_mode == 'moved-source' else ('c' if mode == 'wrong-builds-source' else 'b') if pathlib.Path.cwd().name == 'Hexalith.Builds' else 'd' if mode in ('wrong-builds-source', 'dirty-builds-source') else 'a') * 40)
    elif args == ['remote', 'get-url', 'origin']:
        print('https://example.invalid/foreign.git' if source_mode == 'foreign-source' else 'https://github.com/Hexalith/' + pathlib.Path.cwd().name + '.git')
    elif args[:2] == ['show', '--end-of-options']:
        sys.stdout.buffer.write((pathlib.Path.cwd() / args[2].split(':', 1)[1]).read_bytes())
    elif args == ['status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=all']:
        if source_mode == 'dirty-source' or mode == 'dirty-source' and pathlib.Path.cwd() != root and pathlib.Path.cwd().name != 'Hexalith.Builds' or mode == 'dirty-builds-source' and pathlib.Path.cwd().name == 'Hexalith.Builds': print('M  ' + pathlib.Path.cwd().name + '-fixture.txt')
        if source_mode == 'untracked-source': print('?? untracked.txt')
    elif args == ['diff', '--cached', '--name-only', '--ignore-submodules=none', '--']:
        if source_mode == 'staged-gitlink': print('references/Hexalith.EventStore')
elif name == 'sudo':
    if args != ['-n', 'sysctl', '-w', 'kernel.apparmor_restrict_unprivileged_userns=0']:
        sys.exit(89)
    if mode == 'namespace-setup-failure':
        print('hosted namespace setup failed', file=sys.stderr); sys.exit(1)
    (root / 'namespace-enabled').touch()
elif name == 'unshare':
    if mode in ('namespace-denied', 'namespace-still-denied', 'namespace-setup-failure') or \
            (mode == 'namespace-needs-setup' and not (root / 'namespace-enabled').exists()):
        print('unshare: write failed /proc/self/uid_map: Operation not permitted', file=sys.stderr); sys.exit(1)
'''

BOOTSTRAP = r'''
import hashlib, json, pathlib, sys
runtime = pathlib.Path(sys.argv[1]); (runtime / 'bin').mkdir(parents=True)
for row in json.loads(pathlib.Path(__file__).with_name('binaries-current.json').read_text()):
    (runtime / 'bin' / pathlib.Path(row['source']).name).write_bytes(b'tampered' if __import__('os').environ.get('FIXTURE_MODE') == 'bootstrap-hash-mismatch' else b'qualified-fixture')
(runtime / 'bootstrap-receipt.json').write_text('[]')
'''

RUNNERS = (HERE / 'fixtures/ci_runners.py').read_text(encoding='utf-8')

CAPTURE_HEADS = '''import hashlib, json, pathlib, sys
if __import__('os').environ.get('FIXTURE_MODE') == 'catalog-capture-failure': raise SystemExit(21)
host = pathlib.Path(sys.argv[sys.argv.index('--host') + 1])
binaries = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in host.parent.glob('*.dll')}
pathlib.Path(sys.argv[sys.argv.index('--output') + 1]).write_text(json.dumps({'result': 'passed', 'catalogSha256': 'a' * 64, 'binariesSha256': binaries}))
'''

_TOOL_BYTES = TOOL.encode('utf-8')
_TOOL_CODE = compile(TOOL, '<fixture-tool>', 'exec')
_BOOTSTRAP_BYTES = BOOTSTRAP.encode('utf-8')
_BOOTSTRAP_CODE = compile(BOOTSTRAP, '<fixture-bootstrap>', 'exec')
_CAPTURE_HEADS_BYTES = CAPTURE_HEADS.encode('utf-8')
_CAPTURE_HEADS_CODE = compile(CAPTURE_HEADS, '<fixture-capture-heads>', 'exec')
_RUNNERS_BYTES = RUNNERS.encode('utf-8')
_RUNNERS_CODE = compile(RUNNERS, '<fixture-runners>', 'exec')
_PYTHON_FIXTURES = {
    'bootstrap-runtime.py': (_BOOTSTRAP_BYTES, _BOOTSTRAP_CODE),
    'capture_heads.py': (_CAPTURE_HEADS_BYTES, _CAPTURE_HEADS_CODE),
    'run-vectors.py': (_RUNNERS_BYTES, _RUNNERS_CODE),
    'run-isolated.py': (_RUNNERS_BYTES, _RUNNERS_CODE),
}
_PREPARE_CI_BYTES = (HERE / 'prepare-ci.sh').read_bytes()
_RUN_CI_BYTES = (HERE / 'run-ci.sh').read_bytes()
_REAL_SUBPROCESS_RUN = subprocess.run
_REAL_SUBPROCESS_CHECK_OUTPUT = subprocess.check_output
_REAL_SUBPROCESS_POPEN = subprocess.Popen
_REAL_OS_KILLPG = os.killpg
_REAL_FIND_LIBRARY = ctypes.util.find_library
_SYS_EXECUTABLE_RESOLVED = Path(sys.executable).resolve()
_NESTED_VENV_PROBE = 'import ci_prepared_only,json,sys; print(json.dumps({"prefix":sys.prefix,"executable":sys.executable,"marker":ci_prepared_only.marker}))'
_IN_PROCESS_EXITED_PID = 2_000_000_000
_REAL_ONLY_MODES = frozenset({'cancel-vectors', 'cancel-smoke-after-vector-failure'})


@functools.lru_cache(maxsize=16)
def _cached_find_library(name: str):
    return _REAL_FIND_LIBRARY(name)


@contextlib.contextmanager
def _swap_environ(target: dict[str, str] | None):
    original = dict(os.environ)
    if target is not None and target is not os.environ:
        for key in list(os.environ):
            if key not in target:
                del os.environ[key]
        for key, value in target.items():
            if os.environ.get(key) != value:
                os.environ[key] = value
    try:
        yield
    finally:
        for key in list(os.environ):
            if key not in original:
                del os.environ[key]
        for key, value in original.items():
            if os.environ.get(key) != value:
                os.environ[key] = value


class _CompletedInProcessPopen:
    def __init__(self, args, returncode: int, stdout_bytes: bytes | None, stderr_bytes: bytes | None, *, text: bool = False):
        self.args = args
        self.pid = _IN_PROCESS_EXITED_PID
        self.returncode = returncode
        self._stdout_bytes = stdout_bytes
        self._stderr_bytes = stderr_bytes
        self._text = text
        if stdout_bytes is None:
            self.stdout = None
        else:
            self.stdout = io.StringIO(stdout_bytes.decode('utf-8', errors='replace')) if text else io.BytesIO(stdout_bytes)
        if stderr_bytes is None:
            self.stderr = None
        else:
            self.stderr = io.StringIO(stderr_bytes.decode('utf-8', errors='replace')) if text else io.BytesIO(stderr_bytes)

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def communicate(self, input=None, timeout=None):
        out = None if self._stdout_bytes is None else (
            self._stdout_bytes.decode('utf-8', errors='replace') if self._text else self._stdout_bytes)
        err = None if self._stderr_bytes is None else (
            self._stderr_bytes.decode('utf-8', errors='replace') if self._text else self._stderr_bytes)
        return out, err

    def send_signal(self, sig):
        raise ProcessLookupError(errno.ESRCH, 'No such process')

    def terminate(self):
        raise ProcessLookupError(errno.ESRCH, 'No such process')

    def kill(self):
        raise ProcessLookupError(errno.ESRCH, 'No such process')

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.stdout is not None:
            self.stdout.close()
        if self.stderr is not None:
            self.stderr.close()


class _CiHooksBase:
    _template_temporary = None
    _template_root = None
    _template_runner_temp = None
    _template_cache_json_fragment = None
    _template_assets_relpaths = None
    _template_aspire_sha256 = None
    _template_aspire_binary_sha256 = None
    _template_ci_bytes = None

    @classmethod
    def _build_template(cls):
        temporary = tempfile.TemporaryDirectory(prefix='mcpcli-ci-template-')
        root = Path(temporary.name) / 'module'
        root.mkdir()
        runner_temp = Path(temporary.name) / 'runner-temp'
        runner_temp.mkdir()
        tools = root / 'tools/live-topology'
        tools.mkdir(parents=True)
        for name in ('prepare-ci.sh', 'run-ci.sh', 'ci.py', 'native_cohort.py', 'native_audit.py', 'native_sources.py'):
            shutil.copyfile(HERE / name, tools / name)
        (root / 'scripts').mkdir()
        for name in ('evidence_redaction.py', 'product_packages.py', 'retained_output.py'):
            shutil.copyfile(HERE.parents[1] / 'scripts' / name, root / 'scripts' / name)
        for name, content in [('bootstrap-runtime.py', BOOTSTRAP), ('run-vectors.py', RUNNERS),
                              ('run-isolated.py', RUNNERS), ('capture_heads.py', CAPTURE_HEADS)]:
            (tools / name).write_text(content)
        binaries = [{'source': '/' + name, 'sha256': hashlib.sha256(b'qualified-fixture').hexdigest()}
                    for name in ('redis-server', 'sentry', 'placement', 'scheduler')]
        (tools / 'binaries-current.json').write_text(json.dumps(binaries))
        modules = root / 'tools/conformance-vectors/v1/current/modules'
        modules.mkdir(parents=True)
        (modules.parent.parent / 'requirements.txt').write_text('jsonschema==4.26.0\n')
        plans = tools / 'plans-current'
        plans.mkdir()
        for index in range(21):
            (modules / f'{index}.vector.json').write_text(json.dumps({'operation': f'sample.operation-{index:02}'}))
            (plans / f'sample.operation-{index:02}.json').write_text('{}')
        (root / 'global.json').write_text('{"sdk":{"version":"11.0.100","rollForward":"latestPatch"}}')
        (root / '.gitmodules').touch()
        (root / 'Directory.Build.props').write_text(
            '<Project><PropertyGroup><HexalithMcpCliVersion>6.0.3</HexalithMcpCliVersion>'
            '<HexalithTenantsVersion>8.2.5</HexalithTenantsVersion></PropertyGroup>'
            '<ItemGroup>' + ''.join('<PackageVersion ' + mode + '="' + package + '" Version="' + version + '" />'
                                   for package, (mode, version) in SOURCE_PACKAGE_VERSIONS.items()) + '</ItemGroup></Project>')
        builds = root / 'references/Hexalith.Builds'
        (builds / 'Props').mkdir(parents=True)
        (builds / 'Props/Directory.Packages.props').write_text('<Project><ItemGroup /></Project>')
        (builds / 'Props/ContainerProvenance.targets').write_text('<Project />')
        for module in ('EventStore', 'Tenants', 'Parties', 'Platform'):
            checkout = root / 'references' / ('Hexalith.' + module)
            project = checkout / 'src' / checkout.name / (checkout.name + '.csproj')
            project.parent.mkdir(parents=True)
            project.touch()
            (checkout / '.git').touch()
        projects_host = root / 'references/Hexalith.Projects/src/Hexalith.Projects.Server'
        projects_host.mkdir(parents=True)
        (projects_host / 'Hexalith.Projects.Server.csproj').touch()
        projects_worker = root / 'references/Hexalith.Projects/src/Hexalith.Projects.Workers'
        projects_worker.mkdir()
        (projects_worker / 'Hexalith.Projects.Workers.csproj').touch()
        tests = root / 'tests/Hexalith.McpCli.Integration.Tests/bin/Release/net11.0/Hexalith.McpCli.Integration.Tests.dll'
        tests.parent.mkdir(parents=True)
        tests.touch()
        gateway = root / 'tests/Hexalith.McpCli.EventStoreGateway.TestHost'
        (gateway / 'obj').mkdir(parents=True)
        (gateway / 'Hexalith.McpCli.EventStoreGateway.TestHost.csproj').touch()
        cache = root / 'package-cache'
        assemblies = ('Gateway', 'Server', 'DomainService', 'Contracts', 'ServiceDefaults')
        for suffix in assemblies:
            name = 'Hexalith.EventStore.' + suffix
            package = cache / name.lower() / '7.6.0'
            package.mkdir(parents=True)
            nuspec = ('<package><metadata><id>' + name + '</id><version>7.6.0</version><repository commit="'
                      + 'a' * 40 + '" url="https://github.com/Hexalith/Hexalith.EventStore.git" /></metadata></package>').encode()
            payload = (name + '-qualified-fixture').encode()
            (package / (name.lower() + '.nuspec')).write_bytes(nuspec)
            extracted = package / ('lib/net11.0/' + name + '.dll')
            extracted.parent.mkdir(parents=True)
            extracted.write_bytes(payload)
            with ZipFile(package / (name.lower() + '.7.6.0.nupkg'), 'w') as archive:
                archive.writestr(name + '.nuspec', nuspec)
                archive.writestr('lib/net11.0/' + name + '.dll', payload)
        projects = [gateway, *(root / 'references' / ('Hexalith.' + module) / 'src' / ('Hexalith.' + module)
                              for module in ('Tenants', 'Parties'))]
        apphost = gateway / 'bin/Release/net11.0/Hexalith.McpCli.EventStoreGateway.TestHost'
        adapter = root / 'references/Hexalith.Parties/src/Hexalith.Parties.EventStoreExtensions'
        adapter.mkdir()
        (adapter / 'Hexalith.Parties.EventStoreExtensions.csproj').touch()
        projects.append(adapter)
        projects.extend((projects_host, projects_worker))
        for project in projects:
            (project / 'obj').mkdir(exist_ok=True)
            output = project / 'bin/Release/net11.0'
            output.mkdir(parents=True)
            if project == gateway:
                apphost.write_bytes(b'fixture SDK apphost')
                apphost.chmod(0o755)
            if project == projects_worker:
                worker_apphost = output / 'Hexalith.Projects.Workers'
                worker_apphost.write_bytes(b'fixture worker apphost')
                worker_apphost.chmod(0o755)
            libraries = {'Hexalith.EventStore.' + suffix + '/7.6.0': {'type': 'package'} for suffix in assemblies}
            target = {name: {'type': 'package', 'runtime': {'lib/net11.0/' + name.split('/')[0] + '.dll': {}}}
                      for name in libraries}
            (project / 'obj/project.assets.json').write_text(json.dumps({
                'libraries': libraries, 'targets': {'net11.0': target}, 'packageFolders': {str(cache): {}}}))
            for suffix in assemblies:
                name = 'Hexalith.EventStore.' + suffix
                (output / (name + '.dll')).write_bytes((name + '-qualified-fixture').encode())
        platform = root / 'references/Hexalith.Platform/src/Hexalith.Platform.CatalogBuilder'
        platform.mkdir(parents=True)
        (platform / 'Hexalith.Platform.CatalogBuilder.csproj').touch()
        (platform / 'Program.cs').touch()
        (platform / 'OwnerPackageLock.cs').write_text('namespace Hexalith.Platform.CatalogArtifacts;')
        (platform / 'PublishedCatalogArtifactCohort.cs').write_text('// inert cohort fixture')
        (root / 'Directory.Packages.props').write_text('<Project />')
        tenants_package = cache / 'hexalith.tenants.contracts/8.2.5'
        tenants_package.mkdir(parents=True)
        with ZipFile(tenants_package / 'hexalith.tenants.contracts.8.2.5.nupkg', 'w') as archive:
            archive.writestr('Hexalith.Tenants.Contracts.nuspec', '<package><metadata><id>Hexalith.Tenants.Contracts</id><version>8.2.5</version><repository url="https://github.com/Hexalith/Hexalith.Tenants.git" commit="' + 'a' * 40 + '" /></metadata></package>')
        selection = {'eventStoreVersion': '7.6.0', 'sources': {
            'Hexalith.' + module: {'repository': 'https://github.com/Hexalith/Hexalith.' + module + '.git', 'commit': 'a' * 40}
            for module in ('EventStore', 'Tenants', 'Parties', 'Projects', 'Platform')}, 'packages': []}
        for archive in cache.rglob('*.nupkg'):
            parts = archive.relative_to(cache).parts
            package_id = 'Hexalith.Tenants.Contracts' if parts[0] == 'hexalith.tenants.contracts' else next(
                'Hexalith.EventStore.' + suffix for suffix in assemblies if parts[0] == ('Hexalith.EventStore.' + suffix).lower())
            selection['packages'].append({'id': package_id, 'version': parts[1], 'sourceCommit': 'a' * 40,
                                          'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()})
        # Aspire is represented by the same synthetic archive machinery as the runtime SDK.
        folder = cache / 'hexalith.eventstore.aspire/7.6.0'
        folder.mkdir(parents=True)
        with ZipFile(folder / 'hexalith.eventstore.aspire.7.6.0.nupkg', 'w') as archive:
            archive.writestr('Hexalith.EventStore.Aspire.nuspec', '<package><metadata><id>Hexalith.EventStore.Aspire</id><version>7.6.0</version><repository url="https://github.com/Hexalith/Hexalith.EventStore.git" commit="' + 'a' * 40 + '" /></metadata></package>')
        selection['packages'].append({'id': 'Hexalith.EventStore.Aspire', 'version': '7.6.0', 'sourceCommit': 'a' * 40,
                                      'sha256': hashlib.sha256((folder / 'hexalith.eventstore.aspire.7.6.0.nupkg').read_bytes()).hexdigest()})
        (tools / 'native-runtime-current.json').write_text(json.dumps(selection))
        for project_name, package_name in [('AppHost', 'Aspire'), ('ConformanceHost', 'Contracts')]:
            package_id = 'Hexalith.Tenants.' + package_name
            folder = cache / package_id.lower() / '8.2.5'
            folder.mkdir(parents=True, exist_ok=True)
            nuspec = ('<package><metadata><id>' + package_id + '</id><version>8.2.5</version><repository url="https://github.com/Hexalith/Hexalith.Tenants.git" commit="' + 'a' * 40 + '" /></metadata></package>').encode()
            payload = (package_id + '-public-fixture').encode()
            asset = 'lib/net11.0/' + package_id + '.dll'
            archive = folder / (package_id.lower() + '.8.2.5.nupkg')
            with ZipFile(archive, 'w') as content:
                content.writestr(package_id + '.nuspec', nuspec)
                content.writestr(asset, payload)
            (folder / (package_id.lower() + '.nuspec')).write_bytes(nuspec)
            (folder / asset).parent.mkdir(parents=True, exist_ok=True)
            (folder / asset).write_bytes(payload)
            previous = next((item for item in selection['packages'] if item['id'] == package_id), None)
            if previous is not None: selection['packages'].remove(previous)
            selection['packages'].append({'id': package_id, 'version': '8.2.5', 'sourceCommit': 'a' * 40,
                                          'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()})
            project = root / 'tests' / ('Hexalith.McpCli.' + project_name)
            (project / 'obj').mkdir(parents=True, exist_ok=True)
            output = project / 'bin/Release/net11.0'
            output.mkdir(parents=True, exist_ok=True)
            (output / (package_id + '.dll')).write_bytes(payload)
            identity = package_id + '/8.2.5'
            (project / 'obj/project.assets.json').write_text(json.dumps({'libraries': {identity: {'type': 'package'}},
                'targets': {'net11.0': {identity: {'runtime': {asset: {}}}}}, 'packageFolders': {str(cache): {}}}))
        (tools / 'native-runtime-current.json').write_text(json.dumps(selection))
        assets_relpaths = []
        for assets_path in sorted(root.rglob('obj/project.assets.json')):
            assets = json.loads(assets_path.read_text())
            assets['project'] = {'frameworks': {'net11.0': {}}, 'restore': {'restoreAuditProperties':
                {'enableAudit': 'true', 'auditLevel': 'low', 'auditMode': 'all'},
                'warningProperties': {'allWarningsAsErrors': True}}}
            for identity, package in assets['libraries'].items():
                package['sha512'] = base64.b64encode(hashlib.sha512(identity.encode()).digest()).decode()
            assets_path.write_text(json.dumps(assets))
            assets_relpaths.append(assets_path.relative_to(root))
        integration_assets = root / 'tests/Hexalith.McpCli.Integration.Tests/obj/project.assets.json'
        integration_assets.parent.mkdir()
        shutil.copyfile(root / 'tests/Hexalith.McpCli.ConformanceHost/obj/project.assets.json', integration_assets)
        assets_relpaths.append(integration_assets.relative_to(root))
        native = root / 'references/Hexalith.EventStore/src/Hexalith.EventStore'
        (native / 'Properties').mkdir()
        (native / 'appsettings.json').write_text('{"nativeDefaults":true}')
        (native / 'Properties/launchSettings.json').write_text('{"profiles":{}}')
        (gateway / 'Properties').mkdir()
        (gateway / 'Properties/launchSettings.json').write_text('{"profiles":{}}')
        (gateway / 'bin/Release/net11.0/appsettings.gateway.json').write_text('{"nativeDefaults":true}')
        (gateway / 'Configuration').mkdir()
        (gateway / 'Configuration/appsettings.gateway.json').write_text('{"nativeDefaults":true}')
        files = {
            'Configuration/appsettings.gateway.json': 'src/Hexalith.EventStore/appsettings.json',
            'Properties/launchSettings.json': 'src/Hexalith.EventStore/Properties/launchSettings.json',
        }
        (gateway / 'Configuration/provenance-current.json').write_text(json.dumps({
            'profile': 'published', 'eventStoreVersion': '7.6.0',
            'sourceRepository': 'https://github.com/Hexalith/Hexalith.EventStore.git', 'sourceCommit': 'a' * 40,
            'files': {relative: {'sourcePath': original, 'sha256': hashlib.sha256((gateway / relative).read_bytes()).hexdigest()}
                      for relative, original in files.items()}}))
        apphost_dir = root / 'tests/Hexalith.McpCli.AppHost'
        (apphost_dir / 'DaprComponents').mkdir(parents=True)
        (apphost_dir / 'appsettings.json').write_text('{"testOwned":true}')
        (apphost_dir / 'DaprComponents/accesscontrol.published.yaml').write_text('{"defaultAction":"deny"}')
        stub_bin = root / 'stub-bin'
        stub_bin.mkdir()
        for tool in ('timeout', 'git', 'dotnet', 'docker', 'dapr', 'aspire', 'unshare', 'ip', 'daprd', 'sudo', 'curl'):
            path = stub_bin / tool
            path.write_text(TOOL)
            path.chmod(0o700)
        archive = root / 'aspire-fixture.tar.gz'
        with tarfile.open(archive, 'w:gz') as release:
            member = tarfile.TarInfo('aspire')
            payload = TOOL.encode()
            member.size = len(payload)
            member.mode = 0o700
            release.addfile(member, io.BytesIO(payload))
        profile = json.loads((HERE / 'runtime-profile-current.json').read_text())
        for item in profile['tools'].values(): item['binarySha256'] = hashlib.sha256(TOOL.encode()).hexdigest()
        profile['tools']['aspire']['archiveSha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
        profile['binaries']['sha256'] = hashlib.sha256((tools / 'binaries-current.json').read_bytes()).hexdigest()
        (tools / 'runtime-profile-current.json').write_text(json.dumps(profile))
        aspire_cli_sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()
        aspire_binary_sha256 = hashlib.sha256(TOOL.encode()).hexdigest()
        fixture_ci = tools / 'ci.py'
        fixture_ci.write_text(fixture_ci.read_text().replace(
            "ASPIRE_CLI_SHA256 = 'ca97426d5fee28fa866e4a9f5d262edbc097fc0abcbcb67692764432d706ea81'",
            'ASPIRE_CLI_SHA256 = ' + repr(aspire_cli_sha256)).replace(
            "ASPIRE_CLI_BINARY_SHA256 = 'e59a6c9629ee0a3a1a35375c1df873b437b05cf17bbf4b7b77b31c9ff2d1461e'",
            'ASPIRE_CLI_BINARY_SHA256 = ' + repr(aspire_binary_sha256)))
        fixture_home = root / 'home'
        (fixture_home / '.dapr/bin').mkdir(parents=True)
        (fixture_home / '.dapr/bin/daprd').symlink_to(stub_bin / 'daprd')
        for name in ('dcp/dcp', 'dashboard/Aspire.Dashboard', 'managed/aspire-managed'):
            file = fixture_home / '.aspire/bundle' / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text('qualified bundle')
        qualified = root / 'shared-qualified-bundle'
        shutil.copytree(fixture_home / '.aspire/bundle', qualified)
        shared_python = runner_temp / 'shared-venv/bin/python'
        shared_python.parent.mkdir(parents=True)
        shared_python.symlink_to(sys.executable)
        shared_python.with_name('python3').symlink_to(sys.executable)
        (shared_python.parent.parent / 'pyvenv.cfg').write_text('home = ' + str(Path(getattr(sys, '_base_executable', sys.executable)).parent) + '\ninclude-system-site-packages = false\n')
        shared_site = shared_python.parent.parent / ('lib/python' + str(sys.version_info.major) + '.' + str(sys.version_info.minor) + '/site-packages')
        shared_site.mkdir(parents=True)
        (shared_site / 'ci_prepared_only.py').write_text('marker = "prepared-venv-only"\n')
        cls._template_temporary = temporary
        cls._template_root = root
        cls._template_runner_temp = runner_temp
        cls._template_cache_json_fragment = json.dumps(str(cache))[1:-1]
        cls._template_assets_relpaths = tuple(assets_relpaths)
        cls._template_aspire_sha256 = aspire_cli_sha256
        cls._template_aspire_binary_sha256 = aspire_binary_sha256
        cls._template_ci_bytes = fixture_ci.read_bytes()

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if cls._template_temporary is None:
            cls._build_template()

    @classmethod
    def tearDownClass(cls):
        if cls._template_temporary is not None:
            cls._template_temporary.cleanup()
            cls._template_temporary = None
            cls._template_root = None
            cls._template_runner_temp = None
            cls._template_cache_json_fragment = None
            cls._template_assets_relpaths = None
            cls._template_aspire_sha256 = None
            cls._template_aspire_binary_sha256 = None
            cls._template_ci_bytes = None
        super().tearDownClass()

    def setUp(self):
        cls = type(self)
        if cls._template_temporary is None:
            cls._build_template()
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'module'
        self.runner_temp = Path(self.temporary.name) / 'runner-temp'
        shutil.copytree(cls._template_root, self.root, symlinks=True)
        shutil.copytree(cls._template_runner_temp, self.runner_temp, symlinks=True)
        cache_json_fragment = json.dumps(str(self.root / 'package-cache'))[1:-1]
        for relative in cls._template_assets_relpaths:
            assets_path = self.root / relative
            assets_path.write_text(assets_path.read_text().replace(cls._template_cache_json_fragment, cache_json_fragment))
        self.tools = self.root / 'tools/live-topology'
        self.bin = self.root / 'stub-bin'
        self._bin_resolved = self.bin.resolve()
        self._tools_resolved = self.tools.resolve()
        self.aspire_cli_sha256 = cls._template_aspire_sha256
        self.aspire_cli_binary_sha256 = cls._template_aspire_binary_sha256
        self.fixture_ci_bytes = cls._template_ci_bytes
        self.ci_bound = False
        fixture_home = self.root / 'home'
        self.fixture_home = fixture_home
        daprd_link = fixture_home / '.dapr/bin/daprd'
        daprd_link.unlink()
        daprd_link.symlink_to(self.bin / 'daprd')
        home_patch = patch('pathlib.Path.home', return_value=fixture_home)
        home_patch.start()
        self.addCleanup(home_patch.stop)
        self.env = os.environ.copy()
        self.env.update(FIXTURE_ROOT=str(self.root), RUNNER_TEMP=str(self.runner_temp),
                        PATH=str(self.bin) + os.pathsep + self.env['PATH'], ASPIRE_EVIDENCE_PATH='evidence',
                        GITHUB_ENV=str(self.root / 'github-env'), TEST_SECRET_TOKEN='fixture-secret-token')
        qualified = self.root / 'shared-qualified-bundle'
        shared_python = self.runner_temp / 'shared-venv/bin/python'
        self.env.update(HEXALITH_CI_PYTHON=str(shared_python), HEXALITH_CI_ASPIRE_QUALIFIED_BUNDLE=str(qualified))
        self.env.pop('MCPCLI_CI_PREPARATION', None)
        self.env.pop('ASPIRE_TEST_PROJECT', None)
        self.env.pop('TEST_PLATFORM', None)
        self.env.pop('GITHUB_ACTIONS', None)
        self.env.pop('RUNNER_ENVIRONMENT', None)

    def _is_unmodified_tool_stub(self, exe_path: str | None) -> bool:
        if not exe_path:
            return False
        path = Path(exe_path)
        try:
            return (os.access(path, os.X_OK) and path.is_file()
                    and path.resolve().parent == self._bin_resolved
                    and path.read_bytes() == _TOOL_BYTES)
        except OSError:
            return False

    def _match_python_fixture(self, script_arg: str, work_dir: Path):
        candidate = Path(script_arg)
        try:
            resolved = (work_dir / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
            if resolved.parent != self._tools_resolved:
                return None
            entry = _PYTHON_FIXTURES.get(resolved.name)
            if entry is None:
                return None
            expected_bytes, code_obj = entry
            if not resolved.is_file() or resolved.read_bytes() != expected_bytes:
                return None
            return resolved, code_obj
        except OSError:
            return None

    def _match_in_process_stub(self, args, cwd, env):
        if not isinstance(args, (list, tuple)) or not args:
            return None
        argv = [os.fspath(item) for item in args]
        env_map = os.environ if env is None else env
        mode = env_map.get('FIXTURE_MODE', '')
        if mode in _REAL_ONLY_MODES:
            return None
        env_path = env_map.get('PATH', '')
        work_dir = Path(os.getcwd()) if cwd is None else Path(os.fspath(cwd))
        resolved_exe = shutil.which(argv[0], path=env_path)
        if self._is_unmodified_tool_stub(resolved_exe):
            if Path(resolved_exe).name == 'timeout':
                t_args = argv[1:]
                if len(t_args) < 4:
                    return None
                inner = t_args[3:]
                if ((mode == 'build-timeout' and inner[:2] == ['dotnet', 'build'])
                        or (mode == 'vector-timeout' and any(value.endswith('run-vectors.py') for value in inner))
                        or ('-m' in inner and 'venv' in inner)
                        or ('-m' in inner and 'pip' in inner)
                        or ('-c' in inner and 'jsonschema' in inner[-1])):
                    return ('tool', resolved_exe, [resolved_exe, *t_args], work_dir)
                inner_exe = shutil.which(inner[0], path=env_path)
                if (self._is_unmodified_tool_stub(inner_exe)
                        and 'FIXTURE_ROOT' in env_map
                        and (Path(env_map['FIXTURE_ROOT']) / 'stub-bin').resolve() == self._bin_resolved):
                    return ('tool', resolved_exe, [resolved_exe, *t_args], work_dir)
                if ('FIXTURE_ROOT' in env_map
                        and len(inner) >= 2 and Path(inner[0]).name.startswith('python')):
                    inner_py = shutil.which(inner[0], path=env_path)
                    if inner_py is not None and Path(inner_py).resolve() == _SYS_EXECUTABLE_RESOLVED:
                        if inner[1:] == ['--version']:
                            return ('timeout-python-version', resolved_exe, t_args, work_dir)
                        matched = self._match_python_fixture(inner[1], work_dir)
                        if matched is not None:
                            script_path, code_obj = matched
                            return ('timeout-python', resolved_exe, t_args, script_path, code_obj, inner[1:], work_dir)
                return None
            return ('tool', resolved_exe, [resolved_exe, *argv[1:]], work_dir)
        if len(argv) >= 2 and Path(argv[0]).name.startswith('python'):
            argv_py = shutil.which(argv[0], path=env_path)
            if argv_py is not None and Path(argv_py).resolve() == _SYS_EXECUTABLE_RESOLVED:
                if argv[1:] == ['-c', _NESTED_VENV_PROBE]:
                    py_exe = Path(argv_py)
                    venv_prefix = py_exe.parent.parent
                    site_marker = venv_prefix / (
                        f'lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages/ci_prepared_only.py'
                    )
                    try:
                        if ((venv_prefix / 'pyvenv.cfg').is_file()
                                and site_marker.is_file()
                                and site_marker.read_bytes() == b'marker = "prepared-venv-only"\n'):
                            return ('nested-venv-probe', str(venv_prefix), str(py_exe))
                    except OSError:
                        return None
                matched = self._match_python_fixture(argv[1], work_dir)
                if matched is not None:
                    script_path, code_obj = matched
                    return ('python', script_path, code_obj, argv[1:], work_dir)
        return None

    def _exec_stub_in_process(self, match, env, *, merge_stderr: bool = False):
        env_map = os.environ if env is None else env
        kind = match[0]
        if kind == 'timeout-python-version':
            _, _, t_args, work_dir = match
            with (Path(env_map['FIXTURE_ROOT']) / 'calls.jsonl').open('a') as log:
                log.write(json.dumps(['timeout', str(work_dir.resolve()), *t_args]) + '\n')
            return 0, f'Python {sys.version.split()[0]}\n'.encode('utf-8'), b''
        if kind == 'nested-venv-probe':
            _, venv_prefix, py_exe = match
            payload = json.dumps({'prefix': venv_prefix, 'executable': py_exe, 'marker': 'prepared-venv-only'}) + '\n'
            return 0, payload.encode('utf-8'), b''
        if kind == 'tool':
            _, file_path, stub_argv, work_dir = match
            code_obj = _TOOL_CODE
        elif kind == 'timeout-python':
            _, _, t_args, file_path, code_obj, stub_argv, work_dir = match
            with (Path(env_map['FIXTURE_ROOT']) / 'calls.jsonl').open('a') as log:
                log.write(json.dumps(['timeout', str(work_dir.resolve()), *t_args]) + '\n')
        else:
            _, file_path, code_obj, stub_argv, work_dir = match
        out_buf = io.BytesIO()
        err_buf = out_buf if merge_stderr else io.BytesIO()
        out_text = io.TextIOWrapper(out_buf, encoding='utf-8', errors='surrogateescape', write_through=True)
        err_text = out_text if merge_stderr else io.TextIOWrapper(err_buf, encoding='utf-8', errors='surrogateescape', write_through=True)
        old_cwd = os.getcwd()
        work_dir_str = str(work_dir)
        old_argv = sys.argv
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        returncode = 0
        try:
            if work_dir_str != old_cwd:
                os.chdir(work_dir_str)
            sys.argv = list(stub_argv)
            sys.stdout = out_text
            sys.stderr = err_text
            with _swap_environ(None if env is None else env):
                namespace = {'__name__': '__main__', '__file__': str(file_path)}
                try:
                    exec(code_obj, namespace)
                except SystemExit as exit_exc:
                    if exit_exc.code is None:
                        returncode = 0
                    elif isinstance(exit_exc.code, int):
                        returncode = exit_exc.code
                    else:
                        err_text.write(str(exit_exc.code) + '\n')
                        returncode = 1
                except Exception:
                    traceback.print_exc(file=err_text)
                    returncode = 1
        finally:
            out_text.flush()
            if not merge_stderr:
                err_text.flush()
            out_text.detach()
            if not merge_stderr:
                err_text.detach()
            sys.stdout = old_stdout
            sys.stderr = old_stderr
            sys.argv = old_argv
            if work_dir_str != old_cwd:
                os.chdir(old_cwd)
        return returncode, out_buf.getvalue(), b'' if merge_stderr else err_buf.getvalue()

    def _install_stub_dispatcher(self):
        fixture = self

        def _forward_stream(target, data: bytes, default_stream):
            if target in (subprocess.PIPE, subprocess.DEVNULL):
                return
            if target is None:
                if not data:
                    return
                if hasattr(default_stream, 'buffer'):
                    default_stream.flush()
                    default_stream.buffer.write(data)
                    default_stream.buffer.flush()
                else:
                    default_stream.write(data.decode('utf-8', errors='replace'))
                    default_stream.flush()
            elif isinstance(target, io.TextIOBase):
                target.write(data.decode('utf-8', errors='replace'))
                target.flush()
            else:
                target.write(data)
                target.flush()

        def _unsupported_stream_target(target) -> bool:
            return isinstance(target, int) and target not in (subprocess.PIPE, subprocess.DEVNULL, subprocess.STDOUT)

        def dispatch_popen(args, *pargs, **kwargs):
            if (pargs or kwargs.get('shell')
                    or kwargs.get('stdin') not in (None, subprocess.DEVNULL)
                    or _unsupported_stream_target(kwargs.get('stdout'))
                    or _unsupported_stream_target(kwargs.get('stderr'))):
                return _REAL_SUBPROCESS_POPEN(args, *pargs, **kwargs)
            match = fixture._match_in_process_stub(args, kwargs.get('cwd'), kwargs.get('env'))
            if match is None:
                return _REAL_SUBPROCESS_POPEN(args, *pargs, **kwargs)
            stdout_target = kwargs.get('stdout')
            stderr_target = kwargs.get('stderr')
            merge_stderr = stderr_target == subprocess.STDOUT
            returncode, out_bytes, err_bytes = fixture._exec_stub_in_process(
                match, kwargs.get('env'), merge_stderr=merge_stderr)
            pipe_out = out_bytes if stdout_target == subprocess.PIPE else None
            pipe_err = None
            _forward_stream(stdout_target, out_bytes, sys.stdout)
            if not merge_stderr:
                if stderr_target == subprocess.PIPE:
                    pipe_err = err_bytes
                else:
                    _forward_stream(stderr_target, err_bytes, sys.stderr)
            is_text = bool(kwargs.get('text') or kwargs.get('universal_newlines') or kwargs.get('encoding'))
            return _CompletedInProcessPopen(args, returncode, pipe_out, pipe_err, text=is_text)

        def dispatch_run(args, *pargs, **kwargs):
            if (pargs or kwargs.get('shell')
                    or kwargs.get('input') is not None
                    or kwargs.get('stdin') not in (None, subprocess.DEVNULL)
                    or _unsupported_stream_target(kwargs.get('stdout'))
                    or _unsupported_stream_target(kwargs.get('stderr'))):
                return _REAL_SUBPROCESS_RUN(args, *pargs, **kwargs)
            match = fixture._match_in_process_stub(args, kwargs.get('cwd'), kwargs.get('env'))
            if match is None:
                return _REAL_SUBPROCESS_RUN(args, *pargs, **kwargs)
            capture = kwargs.get('capture_output', False)
            stdout_target = subprocess.PIPE if capture else kwargs.get('stdout')
            stderr_target = subprocess.PIPE if capture else kwargs.get('stderr')
            merge_stderr = stderr_target == subprocess.STDOUT
            returncode, out_bytes, err_bytes = fixture._exec_stub_in_process(
                match, kwargs.get('env'), merge_stderr=merge_stderr)
            is_text = bool(kwargs.get('text') or kwargs.get('universal_newlines') or kwargs.get('encoding'))
            encoding = kwargs.get('encoding') or 'utf-8'
            errors = kwargs.get('errors') or 'replace'
            decode = (lambda data: data.decode(encoding, errors=errors)) if is_text else (lambda data: data)
            out_result = decode(out_bytes) if stdout_target == subprocess.PIPE else None
            err_result = None
            _forward_stream(stdout_target, out_bytes, sys.stdout)
            if not merge_stderr:
                if stderr_target == subprocess.PIPE:
                    err_result = decode(err_bytes)
                else:
                    _forward_stream(stderr_target, err_bytes, sys.stderr)
            if kwargs.get('check') and returncode != 0:
                raise subprocess.CalledProcessError(returncode, args, output=out_result, stderr=err_result)
            return subprocess.CompletedProcess(args, returncode, out_result, err_result)

        def dispatch_check_output(args, *pargs, **kwargs):
            if (pargs or kwargs.get('shell')
                    or kwargs.get('input') is not None
                    or kwargs.get('stdin') not in (None, subprocess.DEVNULL)
                    or _unsupported_stream_target(kwargs.get('stderr'))):
                return _REAL_SUBPROCESS_CHECK_OUTPUT(args, *pargs, **kwargs)
            match = fixture._match_in_process_stub(args, kwargs.get('cwd'), kwargs.get('env'))
            if match is None:
                return _REAL_SUBPROCESS_CHECK_OUTPUT(args, *pargs, **kwargs)
            stderr_target = kwargs.get('stderr')
            merge_stderr = stderr_target == subprocess.STDOUT
            returncode, out_bytes, err_bytes = fixture._exec_stub_in_process(
                match, kwargs.get('env'), merge_stderr=merge_stderr)
            is_text = bool(kwargs.get('text') or kwargs.get('universal_newlines') or kwargs.get('encoding'))
            encoding = kwargs.get('encoding') or 'utf-8'
            errors = kwargs.get('errors') or 'replace'
            out_result = out_bytes.decode(encoding, errors=errors) if is_text else out_bytes
            err_result = None
            if not merge_stderr:
                if stderr_target == subprocess.PIPE:
                    err_result = err_bytes.decode(encoding, errors=errors) if is_text else err_bytes
                else:
                    _forward_stream(stderr_target, err_bytes, sys.stderr)
            if returncode != 0:
                raise subprocess.CalledProcessError(returncode, args, output=out_result, stderr=err_result)
            return out_result

        def dispatch_killpg(pgid, sig):
            if pgid == _IN_PROCESS_EXITED_PID:
                raise ProcessLookupError(errno.ESRCH, 'No such process')
            return _REAL_OS_KILLPG(pgid, sig)

        for target, replacement in (
            (patch.object(subprocess, 'Popen', dispatch_popen), None),
            (patch.object(subprocess, 'run', dispatch_run), None),
            (patch.object(subprocess, 'check_output', dispatch_check_output), None),
            (patch.object(os, 'killpg', dispatch_killpg), None),
            (patch.object(ci.ctypes.util, 'find_library', _cached_find_library), None),
        ):
            target.start()
            self.addCleanup(target.stop)

    def _can_invoke_ci_in_process(self) -> bool:
        ci_script = self.tools / 'ci.py'
        try:
            if not ci_script.is_file() or ci_script.read_bytes() != self.fixture_ci_bytes:
                return False
        except OSError:
            return False
        if 'FIXTURE_ROOT' not in self.env:
            return False
        if (Path(self.env['FIXTURE_ROOT']) / 'stub-bin').resolve() != self._bin_resolved:
            return False
        env_path = self.env.get('PATH', '')
        timeout_exe = shutil.which('timeout', path=env_path)
        if not self._is_unmodified_tool_stub(timeout_exe):
            return False
        py3 = shutil.which('python3', path=env_path)
        return py3 is not None and Path(py3).resolve() == _SYS_EXECUTABLE_RESOLVED

    def _can_invoke_in_process(self, script: str) -> bool:
        if script not in ('prepare-ci.sh', 'run-ci.sh'):
            return False
        script_path = self.tools / script
        expected = _PREPARE_CI_BYTES if script == 'prepare-ci.sh' else _RUN_CI_BYTES
        try:
            if not script_path.is_file() or script_path.read_bytes() != expected:
                return False
        except OSError:
            return False
        return self._can_invoke_ci_in_process()

    def _run_ci_in_process(self, display_args: list[str], command: str, deadline: str):
        module = self.ci_module()
        with (self.root / 'calls.jsonl').open('a') as log:
            log.write(json.dumps(['timeout', str(self.root.resolve()), '--signal=TERM', '--kill-after=30s', deadline,
                                  'python3', 'tools/live-topology/ci.py', command]) + '\n')
        out_buf = io.BytesIO()
        err_buf = io.BytesIO()
        out_text = io.TextIOWrapper(out_buf, encoding='utf-8', errors='surrogateescape', write_through=True)
        err_text = io.TextIOWrapper(err_buf, encoding='utf-8', errors='surrogateescape', write_through=True)
        old_cwd = os.getcwd()
        root_str = str(self.root)
        old_argv = sys.argv
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        old_sigterm = signal.getsignal(signal.SIGTERM)
        returncode = 0
        try:
            if root_str != old_cwd:
                os.chdir(root_str)
            sys.argv = ['tools/live-topology/ci.py', command]
            sys.stdout = out_text
            sys.stderr = err_text
            with _swap_environ(self.env):
                try:
                    returncode = module.main()
                except SystemExit as exit_exc:
                    if exit_exc.code is None:
                        returncode = 0
                    elif isinstance(exit_exc.code, int):
                        returncode = exit_exc.code
                    else:
                        err_text.write(str(exit_exc.code) + '\n')
                        returncode = 1
        finally:
            out_text.flush()
            err_text.flush()
            out_text.detach()
            err_text.detach()
            signal.signal(signal.SIGTERM, old_sigterm)
            sys.stdout = old_stdout
            sys.stderr = old_stderr
            sys.argv = old_argv
            if root_str != old_cwd:
                os.chdir(old_cwd)
        return subprocess.CompletedProcess(
            display_args, returncode,
            out_buf.getvalue().decode('utf-8', errors='replace'),
            err_buf.getvalue().decode('utf-8', errors='replace'),
        )

    def invoke(self, script, mode='', *, real_subprocess: bool = False):
        self.env['FIXTURE_MODE'] = mode
        if real_subprocess or mode in _REAL_ONLY_MODES or not self._can_invoke_in_process(script):
            return _REAL_SUBPROCESS_RUN(['bash', str(self.tools / script)], env=self.env, text=True, capture_output=True, timeout=60)
        command, deadline = ('prepare', '2280') if script == 'prepare-ci.sh' else ('run', '13800')
        return self._run_ci_in_process(['bash', str(self.tools / script)], command, deadline)

    def invoke_ci(self, command, mode='', *, real_subprocess: bool = False):
        self.env['FIXTURE_MODE'] = mode
        cmd = ['timeout', '--signal=TERM', '--kill-after=30s', '1500',
               'python3', 'tools/live-topology/ci.py', command]
        if real_subprocess or mode in _REAL_ONLY_MODES or not self._can_invoke_ci_in_process():
            return _REAL_SUBPROCESS_RUN(cmd, cwd=self.root, env=self.env, text=True, capture_output=True, timeout=60)
        return self._run_ci_in_process(cmd, command, '1500')

    @property
    def evidence(self):
        return self.root / self.env['ASPIRE_EVIDENCE_PATH']

    def fresh_evidence(self):
        self.env['ASPIRE_EVIDENCE_PATH'] = 'evidence-' + str(time.monotonic_ns())

    def ci_module(self):
        """Bind the imported launcher to this fixture checkout, as its copied script binds itself.

        The fixture copy differs only by its checkout root and pinned Aspire archive digest.
        test_fixture_binding_covers_every_import_time_checkout_value keeps this list complete.
        """
        if not self.ci_bound:
            self.ci_bound = True
            checkout = ci.ROOT
            for setting in (patch.object(ci, 'ROOT', self.root),
                            patch.object(ci, 'TESTS', self.root / ci.TESTS.relative_to(checkout)),
                            patch.object(ci, 'NATIVE_SELECTION', self.root / ci.NATIVE_SELECTION.relative_to(checkout)),
                            patch.object(ci, 'ASPIRE_CLI_SHA256', self.aspire_cli_sha256),
                            patch.object(ci, 'ASPIRE_CLI_BINARY_SHA256', self.aspire_cli_binary_sha256),
                            patch.dict(ci.bounded.__kwdefaults__, cwd=self.root)):
                setting.start()
                self.addCleanup(setting.stop)
            self._install_stub_dispatcher()
        return ci

    def prepare(self, *, real_subprocess: bool = False):
        result = self.invoke('prepare-ci.sh', real_subprocess=real_subprocess)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        return json.loads((self.evidence / 'preparation.json').read_text())


class CiHooksTests(_CiHooksBase, unittest.TestCase):
    def test_fixture_binding_covers_every_import_time_checkout_value(self):
        """ci_module() must rebind every value that the copied script derives from its own location."""
        tree = ast.parse((HERE / 'ci.py').read_text())
        def located(node):
            return any(isinstance(item, ast.Name) and item.id in ('__file__', 'ROOT', 'TESTS', 'NATIVE_SELECTION')
                       for item in ast.walk(node))

        def import_time_nodes(node):
            yield node
            # Class bodies and function defaults evaluate at import, but function bodies do not.
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                for child in ast.iter_child_nodes(node):
                    yield from import_time_nodes(child)

        bindings = set()
        for node in import_time_nodes(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None and located(node.value):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                bindings.update(target.id if isinstance(target, ast.Name) else ast.unparse(target) for target in targets)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                name = '<lambda>' if isinstance(node, ast.Lambda) else node.name
                for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults):
                    if default is not None and located(default):
                        bindings.add(name + '.' + argument.arg)
                if any(located(default) for default in node.args.defaults):
                    bindings.add(name + '.<positional>')
        self.assertEqual({'ROOT', 'TESTS', 'NATIVE_SELECTION', 'bounded.cwd'}, bindings)

    def test_in_process_stub_dispatcher_falls_back_for_modified_missing_nonexecutable_and_external_tools(self):
        # Unmodified stub matches; cancel-vectors, external binary, missing, non-executable, and modified stubs fall back.
        self.assertIsNotNone(self._match_in_process_stub(['git', 'rev-parse', 'HEAD'], self.root, self.env))
        self.assertIsNone(self._match_in_process_stub(
            ['git', 'rev-parse', 'HEAD'], self.root, {**self.env, 'FIXTURE_MODE': 'cancel-vectors'}))
        self.assertIsNone(self._match_in_process_stub([sys.executable, '-c', 'pass'], self.root, self.env))
        (self.bin / 'ip').chmod(0o600)
        self.assertIsNone(self._match_in_process_stub(['ip', 'link'], self.root, self.env))
        (self.bin / 'ip').unlink()
        self.assertIsNone(self._match_in_process_stub(['ip', 'link'], self.root, self.env))
        (self.bin / 'git').write_text('#!/usr/bin/env python3\nprint("modified")\n')
        (self.bin / 'git').chmod(0o700)
        self.assertIsNone(self._match_in_process_stub(['git', 'rev-parse', 'HEAD'], self.root, self.env))
        (self.tools / 'run-vectors.py').write_text('print("modified")\n')
        self.assertIsNone(self._match_in_process_stub(
            ['timeout', '--signal=TERM', '--kill-after=30s', '30',
             self.env['HEXALITH_CI_PYTHON'], str(self.tools / 'run-vectors.py')],
            self.root, self.env))

    def test_in_process_timeout_stub_handles_symlinked_fixture_root_without_execvp(self):
        linked_root = Path(self.temporary.name) / 'symlink-module'
        linked_root.symlink_to(self.root, target_is_directory=True)
        env = {
            **self.env,
            'FIXTURE_ROOT': str(linked_root),
            'PATH': str(linked_root / 'stub-bin') + os.pathsep + os.environ['PATH'],
        }
        self.ci_module()
        with patch.object(os, 'execvp', side_effect=AssertionError('os.execvp must not run in-process')):
            output = subprocess.check_output(
                ['timeout', '--signal=TERM', '--kill-after=30s', '30', 'git', 'rev-parse', 'HEAD'],
                cwd=linked_root, env=env, text=True)
        self.assertEqual('a' * 40 + '\n', output)
        recorded = self.calls()
        self.assertEqual(['timeout', str(linked_root.resolve()), '--signal=TERM', '--kill-after=30s', '30',
                          'git', 'rev-parse', 'HEAD'], recorded[0])
        self.assertEqual(['git', str(linked_root.resolve()), 'rev-parse', 'HEAD'], recorded[1])

    def test_in_process_dispatcher_preserves_env_isolation_missing_fixture_root_symlink_cwd_and_uncaptured_streams(self):
        # 1. _swap_environ restores added keys and mutations to keys matching target on entry.
        baseline_path = os.environ['PATH']
        sentinel_key = 'MCPCLI_TEST_SWAP_ENVIRON_LEAK'
        os.environ.pop(sentinel_key, None)
        with _swap_environ({'PATH': baseline_path}):
            os.environ[sentinel_key] = 'leaked'
            os.environ['PATH'] = '/mutated-path'
        self.assertNotIn(sentinel_key, os.environ)
        self.assertEqual(baseline_path, os.environ['PATH'])

        # 2. timeout-python* branches fall back (return None) instead of raising KeyError without FIXTURE_ROOT.
        env_without_root = {k: v for k, v in self.env.items() if k != 'FIXTURE_ROOT'}
        self.assertIsNone(self._match_in_process_stub(
            ['timeout', '--signal=TERM', '--kill-after=30s', '30', sys.executable, '--version'],
            self.root, env_without_root))
        self.assertIsNone(self._match_in_process_stub(
            ['timeout', '--signal=TERM', '--kill-after=30s', '30', sys.executable, str(self.tools / 'run-vectors.py')],
            self.root, env_without_root))

        # 3. timeout-python-version logs resolved symlink cwd matching TOOL's os.getcwd().
        linked_root = Path(self.temporary.name) / 'symlink-cwd'
        linked_root.symlink_to(self.root, target_is_directory=True)
        self.ci_module()
        out = subprocess.check_output(
            ['timeout', '--signal=TERM', '--kill-after=30s', '30', sys.executable, '--version'],
            cwd=linked_root, env=self.env, text=True)
        self.assertTrue(out.startswith('Python '))
        self.assertEqual(str(linked_root.resolve()), self.calls()[-1][1])

        # 4. dispatch_run forwards uncaptured stdout/stderr, and dispatch_check_output forwards stderr.
        captured_out = io.StringIO()
        captured_err = io.StringIO()
        with contextlib.redirect_stdout(captured_out), contextlib.redirect_stderr(captured_err):
            result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=self.root, env=self.env)
        self.assertEqual(0, result.returncode)
        self.assertIsNone(result.stdout)
        self.assertEqual('a' * 40 + '\n', captured_out.getvalue())

        fail_env = {**self.env, 'FIXTURE_MODE': 'catalog-bundle-preparation-failure'}
        stderr_capture = io.StringIO()
        with contextlib.redirect_stderr(stderr_capture):
            with self.assertRaises(subprocess.CalledProcessError) as ctx:
                subprocess.check_output(
                    ['dotnet', 'run', '--Topology:PrepareNativeCatalog=true'],
                    cwd=self.root, env=fail_env, text=True)
        self.assertEqual(23, ctx.exception.returncode)
        self.assertIsNone(ctx.exception.stderr)
        self.assertIn('selected owner preparation refused', stderr_capture.getvalue())

        stderr_file = self.root / 'check-output-stderr.bin'
        with stderr_file.open('wb') as handle:
            with self.assertRaises(subprocess.CalledProcessError):
                subprocess.check_output(
                    ['dotnet', 'run', '--Topology:PrepareNativeCatalog=true'],
                    cwd=self.root, env=fail_env, stderr=handle)
        self.assertIn(b'selected owner preparation refused', stderr_file.read_bytes())

    def test_in_process_dispatcher_falls_back_for_custom_python_wrappers_corrupted_venv_probe_stdin_and_fd_targets(self):
        # 1. Custom python wrapper falls back across timeout-python, direct python, and _can_invoke_ci_in_process.
        wrapper_bin = Path(self.temporary.name) / 'wrapper-bin'
        wrapper_bin.mkdir()
        wrapper_py = wrapper_bin / 'python3'
        wrapper_py.write_text('#!/bin/sh\nexit 99\n')
        wrapper_py.chmod(0o700)
        wrapper_env = {**self.env, 'PATH': str(self.bin) + os.pathsep + str(wrapper_bin) + os.pathsep + os.environ['PATH']}
        self.assertIsNone(self._match_in_process_stub(
            ['timeout', '--signal=TERM', '--kill-after=30s', '30', str(wrapper_py), str(self.tools / 'run-vectors.py')],
            self.root, wrapper_env))
        self.assertIsNone(self._match_in_process_stub(
            [str(wrapper_py), str(self.tools / 'run-vectors.py')],
            self.root, wrapper_env))
        original_env = self.env
        try:
            self.env = wrapper_env
            self.assertFalse(self._can_invoke_ci_in_process())
            # 2. Missing or repointed FIXTURE_ROOT disables in-process ci.py invocation.
            self.env = {k: v for k, v in original_env.items() if k != 'FIXTURE_ROOT'}
            self.assertFalse(self._can_invoke_ci_in_process())
            other_root = Path(self.temporary.name) / 'other-root'
            (other_root / 'stub-bin').mkdir(parents=True)
            self.env = {**original_env, 'FIXTURE_ROOT': str(other_root)}
            self.assertFalse(self._can_invoke_ci_in_process())
        finally:
            self.env = original_env

        # 3. nested-venv-probe falls back when pyvenv.cfg is missing or ci_prepared_only.py is mutated.
        venv_root = self.runner_temp / 'shared-venv'
        venv_env = {**self.env, 'PATH': str(venv_root / 'bin') + os.pathsep + self.env['PATH']}
        probe_cmd = ['python3', '-c', _NESTED_VENV_PROBE]
        self.assertIsNotNone(self._match_in_process_stub(probe_cmd, self.root, venv_env))
        pyvenv_cfg = venv_root / 'pyvenv.cfg'
        saved_cfg = pyvenv_cfg.read_bytes()
        pyvenv_cfg.unlink()
        self.assertIsNone(self._match_in_process_stub(probe_cmd, self.root, venv_env))
        pyvenv_cfg.write_bytes(saved_cfg)
        site_marker = venv_root / f'lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages/ci_prepared_only.py'
        site_marker.write_text('marker = "mutated"\n')
        self.assertIsNone(self._match_in_process_stub(probe_cmd, self.root, venv_env))

        # 4. Custom stdin and raw integer fd stdout/stderr fall back cleanly to real subprocess.
        self.ci_module()
        stdin_file = self.root / 'stdin-input.txt'
        stdin_file.write_text('payload\n')
        with stdin_file.open('rb') as sin:
            with patch.object(sys.modules[__name__], '_REAL_SUBPROCESS_RUN', wraps=_REAL_SUBPROCESS_RUN) as real_run:
                res = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=self.root, env=self.env, stdin=sin, capture_output=True, text=True)
                self.assertEqual(1, real_run.call_count)
                self.assertEqual('a' * 40 + '\n', res.stdout)
        with stdin_file.open('rb') as sin:
            with patch.object(sys.modules[__name__], '_REAL_SUBPROCESS_CHECK_OUTPUT', wraps=_REAL_SUBPROCESS_CHECK_OUTPUT) as real_co:
                out = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=self.root, env=self.env, stdin=sin, text=True)
                self.assertEqual(1, real_co.call_count)
                self.assertEqual('a' * 40 + '\n', out)

        fd_out_path = self.root / 'fd-stdout.txt'
        fd = os.open(fd_out_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            res = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=self.root, env=self.env, stdout=fd)
            self.assertEqual(0, res.returncode)
        finally:
            os.close(fd)
        self.assertEqual('a' * 40 + '\n', fd_out_path.read_text())

        fd_popen_path = self.root / 'fd-popen.txt'
        fd = os.open(fd_popen_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            proc = subprocess.Popen(['git', 'rev-parse', 'HEAD'], cwd=self.root, env=self.env, stdout=fd)
            self.assertEqual(0, proc.wait())
        finally:
            os.close(fd)
        self.assertEqual('a' * 40 + '\n', fd_popen_path.read_text())

        fd_err_path = self.root / 'fd-stderr.txt'
        fail_env = {**self.env, 'FIXTURE_MODE': 'catalog-bundle-preparation-failure'}
        fd = os.open(fd_err_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with self.assertRaises(subprocess.CalledProcessError) as ctx:
                subprocess.check_output(['dotnet', 'run', '--Topology:PrepareNativeCatalog=true'],
                                        cwd=self.root, env=fail_env, stderr=fd)
            self.assertEqual(23, ctx.exception.returncode)
        finally:
            os.close(fd)
        self.assertIn('selected owner preparation refused', fd_err_path.read_text())

    def calls(self):
        return [json.loads(line) for line in (self.root / 'calls.jsonl').read_text().splitlines()]

    def test_actual_integration_discovery_requests_uncolored_json(self):
        module = self.ci_module()
        with patch.dict(os.environ, self.env | {'FIXTURE_MODE': 'colored-discovery'}):
            module.discover_integration(self.evidence)
        discovered = json.loads((self.evidence / 'integration-discovery.json').read_text())
        self.assertEqual(module.expected_discovery(), discovered['tests'])

    def test_actual_integration_discovery_refuses_missing_extra_or_duplicate_product_cases(self):
        for mode in ('missing-discovered-case', 'extra-discovered-case', 'other-namespace-discovered-case',
                     'duplicate-discovered-case', 'wrong-discovered-class', 'wrong-discovered-method',
                     'wrong-discovered-identity-split', 'explicit-discovered-case', 'changed-discovery-binary'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                result = self.invoke('prepare-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn('Running (60s):', result.stdout)
                self.assertIn('-list full/json', result.stdout)
                self.assertNotIn('Prepared live CI:', result.stdout)
                message = ('The built Integration test binary changed during discovery.' if mode == 'changed-discovery-binary'
                           else 'Integration test discovery must equal every approved companion-plan vector and the exact independent boundary, Projects qualification, and smoke cases; extra, duplicate or missing tests refuse delegation.')
                self.assertIn(message, result.stderr)
                self.assertFalse((self.evidence / 'integration-discovery.json').exists())
                self.assert_no_build_or_live()

    def test_preparation_order_bounds_source_flags_and_nonsecret_exports(self):
        prepared = self.prepare(real_subprocess=True)
        calls = self.calls()
        source_projects = [
            'src/Hexalith.Tenants/Hexalith.Tenants.csproj',
            'src/Hexalith.Parties/Hexalith.Parties.csproj',
            'src/Hexalith.Parties.EventStoreExtensions/Hexalith.Parties.EventStoreExtensions.csproj',
            'src/Hexalith.Projects.Server/Hexalith.Projects.Server.csproj',
            'src/Hexalith.Projects.Workers/Hexalith.Projects.Workers.csproj',
        ]
        source_builds = [call for call in calls if call[0] == 'dotnet' and call[2] == 'build'
                         and call[3].startswith('src/')]
        self.assertEqual(source_projects, [call[3] for call in source_builds])
        self.assertEqual(str(Path(prepared['sourceFixtureRoot']) / 'Hexalith.Tenants'), source_builds[0][1])
        for call in source_builds:
            self.assertIn('--no-restore', call)
            self.assertIn('-p:UseHexalithProjectReferences=false', call)
            self.assertIn('-p:UseNuGetDeps=true', call)
            self.assertIn('Release', call)
            self.assertIn('-p:HexalithEventStoreFromSource=false', call)
            self.assertIn('-p:HexalithEventStoreVersion=7.6.0', call)
            self.assertIn('-p:HexalithMcpCliVersion=6.0.3', call)
            self.assertNotIn('-p:HexalithEventStoreFromSource=true', call)
            self.assertNotIn('-p:McpCliCurrentNativeProfile=true', call)
            self.assertFalse(any(argument.startswith(('-p:TargetFramework=', '-p:RuntimeFrameworkVersion=')) for argument in call))
        test_builds = [call for call in calls if call[0] == 'dotnet' and call[2] == 'build' and call[3] == 'tests/Hexalith.McpCli.Integration.Tests/Hexalith.McpCli.Integration.Tests.csproj']
        self.assertEqual([], test_builds)
        restores = [call for call in calls if call[0] == 'dotnet' and call[2] == 'restore']
        for call in restores:
            config = ET.parse(call[call.index('--configfile') + 1])
            self.assertEqual('https://api.nuget.org/v3/index.json', config.find('./packageSources/add').get('value'))
            self.assertEqual('https://data.nuget.org/v3/index.json', config.find('./auditSources/add').get('value'))
            if call[3].startswith('src/'):
                self.assertIn('-p:Configuration=Release', call)
                self.assertNotIn('--configuration', call)
                self.assertTrue({'-warnaserror', '-p:NuGetAudit=true', '-p:NuGetAuditMode=all',
                                 '-p:NuGetAuditLevel=low', '-p:TreatWarningsAsErrors=true',
                                 '-p:WarningsNotAsErrors='}.issubset(call))
        restore_projects = [(Path(call[1]) / call[3]).relative_to(prepared['privateDirectory']).as_posix()
                            for call in restores]
        self.assertCountEqual([
            'source-fixtures/Hexalith.Tenants/src/Hexalith.Tenants/Hexalith.Tenants.csproj',
            'source-fixtures/Hexalith.Parties/src/Hexalith.Parties/Hexalith.Parties.csproj',
            'source-fixtures/Hexalith.Parties/src/Hexalith.Parties.EventStoreExtensions/Hexalith.Parties.EventStoreExtensions.csproj',
            'source-fixtures/Hexalith.Projects/src/Hexalith.Projects.Server/Hexalith.Projects.Server.csproj',
            'source-fixtures/Hexalith.Projects/src/Hexalith.Projects.Workers/Hexalith.Projects.Workers.csproj',
            *(f'module-audit-{index}/audit.csproj' for index in range(4)),
        ], restore_projects)
        overlay = Path(prepared['privateDirectory']) / 'source-runtime-packages.props'
        self.assertEqual('b' * 40, prepared['sourcePackageCatalog']['buildsCommit'])
        self.assertEqual(hashlib.sha256(overlay.read_bytes()).hexdigest(),
                         prepared['sourcePackageCatalog']['overlaySha256'])
        nested_catalog = Path(prepared['privateDirectory']) / 'Hexalith.Builds' / 'Props' / 'Directory.Packages.props'
        nested_provenance = Path(prepared['privateDirectory']) / 'Hexalith.Builds' / 'Props' / 'ContainerProvenance.targets'
        self.assertEqual(overlay.read_bytes(), nested_catalog.read_bytes())
        self.assertEqual((self.root / 'references/Hexalith.Builds/Props/ContainerProvenance.targets').read_bytes(),
                         nested_provenance.read_bytes())
        self.assertEqual(hashlib.sha256(nested_provenance.read_bytes()).hexdigest(),
                         prepared['sourcePackageCatalog']['nestedProvenanceSha256'])
        self.assertFalse((Path(prepared['privateDirectory']) / 'Hexalith.Builds' / '.git').exists())
        self.assertIn(str(self.root / 'references/Hexalith.Builds/Props/Directory.Packages.props'),
                      overlay.read_text())
        self.assertEqual([{mode: package, 'Version': version} for package, (mode, version) in SOURCE_PACKAGE_VERSIONS.items()],
                         [row.attrib for row in ET.parse(overlay).getroot().iter('PackageVersion')])
        overlay_xml = ET.parse(overlay).getroot()
        self.assertEqual(['PropertyGroup', 'Import', 'ItemGroup'], [child.tag for child in overlay_xml])
        self.assertEqual([('HexalithTenantsVersion', {}, '8.2.5'), ('HexalithFoldersVersion', {}, '2.7.4')],
                         [(row.tag, row.attrib, row.text) for row in overlay_xml.find('./PropertyGroup')])
        overrides = Path(prepared['privateDirectory']) / 'source-runtime-overrides.targets'
        self.assertIn('Update="Hexalith.McpCli.Abstractions" Version="6.0.3"', overrides.read_text())
        overrides_xml = ET.parse(overrides).getroot()
        self.assertEqual(['true'], [item.text for item in overrides_xml.iter('TargetLatestRuntimePatch')])
        self.assertEqual([], overrides_xml.findall('.//PackageReference'))
        self.assertEqual([], overrides_xml.findall('.//RestoreEnablePackagePruning'))
        expected_overrides = []
        for package, (_, version) in SOURCE_PACKAGE_VERSIONS.items():
            expected_overrides.extend([{'Include': package, 'Exclude': '@(PackageVersion)', 'Version': version},
                                       {'Update': package, 'Version': version}])
        self.assertEqual([*expected_overrides, {'Update': 'Hexalith.McpCli.Abstractions', 'Version': '6.0.3'},
                          {'Update': 'Hexalith.EventStore.Testing.Integration', 'Version': '$(HexalithEventStoreVersion)'}],
                         [row.attrib for row in overrides_xml.iter('PackageVersion')])
        after_directory = Path(prepared['privateDirectory']) / 'source-runtime-after-directory.targets'
        self.assertEqual(hashlib.sha256(after_directory.read_bytes()).hexdigest(),
                         prepared['sourcePackageCatalog']['afterDirectorySha256'])
        after_xml = ET.parse(after_directory).getroot()
        self.assertEqual('true', after_xml.find('./PropertyGroup/HexalithTenantsCatalogArtifactsAvailable').text)
        self.assertIn('HEXALITH_DEVELOPMENT_CATALOG_SOURCE', after_xml.find('./PropertyGroup/DefineConstants').text)
        self.assertIn('HEXALITH_CHECKPOINTED_TENANT_PROJECTION', after_xml.find('./PropertyGroup/DefineConstants').text)
        parties_constants = [row.find('DefineConstants').text for row in after_xml.findall('./PropertyGroup')
                             if 'Parties' in (row.get('Condition') or '')]
        self.assertEqual(1, len(parties_constants))
        self.assertIn('HEXALITH_EVENTSTORE_CATALOG_API', parties_constants[0])
        projects_constants = [row.find('DefineConstants').text for row in after_xml.findall('./PropertyGroup')
                              if 'Projects' in (row.get('Condition') or '')]
        self.assertEqual(2, len(projects_constants))
        self.assertIn('HEXALITH_EVENTSTORE_CATALOG_API', projects_constants[0])
        self.assertIn('SUPPORTED_PROJECT_READ_SOURCE', projects_constants[1])
        self.assertEqual(['ValidateCatalogSdkSelection', 'ValidateCanonicalBoundaryPackageCohort'],
                         [row.get('Name') for row in after_xml.findall('./Target')])
        for target in after_xml.findall('./Target'):
            self.assertEqual({'Name': target.get('Name')}, target.attrib)
            self.assertEqual(0, len(target))
        for call in source_builds:
            self.assertFalse(any(argument.startswith('-p:RestoreEnablePackagePruning=') for argument in call))
        provenance = self.root / 'references/Hexalith.Builds/Props/ContainerProvenance.targets'
        for call in source_builds:
            self.assertIn('-p:HexalithBuildPackageVersions1=' + str(overlay), call)
            self.assertIn('-p:Hexalith1BuildPackageProps=' + str(overlay), call)
            self.assertIn('-p:Hexalith2BuildPackageProps=' + str(overlay), call)
            self.assertIn('-p:Hexalith3BuildPackageProps=' + str(overlay), call)
            self.assertIn('-p:HexalithContainerProvenanceTargets=' + str(provenance), call)
        for call in source_builds:
            self.assertFalse(any(argument.startswith(('-p:HexalithMemoriesVersion=', '-p:HexalithTenantsVersion=')) for argument in call))
        deadlines = [call[4] for call in calls if call[0] == 'timeout' and call[5:7] == ['dotnet', 'build']]
        self.assertEqual(['300'] * len(source_projects), deadlines)
        self.assertLess(next(index for index, call in enumerate(calls) if call[0] == 'unshare'), calls.index(source_builds[0]))
        self.assertEqual(5, len(prepared['sources']))
        checkouts = [self.root / 'references' / module for module in
                     ('Hexalith.EventStore', 'Hexalith.Tenants', 'Hexalith.Parties', 'Hexalith.Platform')]
        owned = [source for source in prepared['sources'] if not source.get('gitlinkOnly')]
        self.assertEqual(['Hexalith.Projects'], [source['module'] for source in prepared['sources'] if source.get('gitlinkOnly')])
        self.assertFalse(any(call[0] == 'git' and call[2] == 'clone' and any('Hexalith.Projects' in str(value) for value in call)
                             for call in calls))
        projects_fetch = [call for call in calls if call[0] == 'git' and call[2] == 'fetch' and str(call[1]).endswith('Hexalith.Projects')]
        self.assertEqual(1, len(projects_fetch))
        self.assertIn('--no-recurse-submodules', projects_fetch[0])
        for source, checkout in zip(owned, checkouts):
            self.assertEqual(checkout.name, source['module'])
            self.assertEqual(str(checkout.relative_to(self.root)), source['path'])
            self.assertEqual('a' * 40, source['commit'])
            self.assertEqual('', source['status'])
        for arguments in (['rev-parse', 'HEAD'], ['status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=all']):
            self.assertEqual([str(checkout) for checkout in checkouts],
                             [call[1] for call in calls if call[0] == 'git' and call[2:] == arguments and call[1] in {str(checkout) for checkout in checkouts}][:4])
        tools = prepared['tools']
        self.assertEqual({'aspire', 'dapr', 'dotnet'}, set(tools['executables']))
        for name, executable in tools['executables'].items():
            self.assertEqual(str(self.bin / name), executable['path'])
            self.assertRegex(executable['sha256'], r'\A[0-9a-f]{64}\Z')
            self.assertEqual(hashlib.sha256((self.bin / name).read_bytes()).hexdigest(), executable['sha256'])
        self.assertRegex(tools['daprdSha256'], r'\A[0-9a-f]{64}\Z')
        self.assertEqual(hashlib.sha256((self.bin / 'daprd').read_bytes()).hexdigest(), tools['daprdSha256'])
        bundle_hashes = json.loads((self.evidence / 'aspire-bundle-hashes.json').read_text())
        self.assertEqual({'dcp/dcp', 'dashboard/Aspire.Dashboard', 'managed/aspire-managed'}, set(bundle_hashes))
        for relative, digest in bundle_hashes.items():
            self.assertRegex(digest, r'\A[0-9a-f]{64}\Z')
            self.assertEqual(hashlib.sha256(b'qualified bundle').hexdigest(), digest)
        for relative in ('dcp/dcp', 'dashboard/Aspire.Dashboard'):
            self.assertEqual(str(self.fixture_home / '.aspire/bundle' / relative), tools[relative]['path'])
            self.assertEqual(bundle_hashes[relative], tools[relative]['sha256'])
        self.assertEqual(['7.6.0'] * 3,
                         [source['HexalithEventStoreVersion'] for source in prepared['sources']
                          if source['module'] in ('Hexalith.Tenants', 'Hexalith.Parties', 'Hexalith.Projects')])
        self.assertEqual({'profile': 'published', 'version': '7.6.0', 'sourceCommit': 'a' * 40},
                         {key: prepared['gateway'][key] for key in ('profile', 'version', 'sourceCommit')})
        self.assertEqual({'Hexalith.Tenants', 'Hexalith.Parties', 'Hexalith.Projects'}, set(prepared['gateway']['domainHosts']))
        property_calls = [call for call in calls if call[0] == 'dotnet' and call[2] == 'msbuild']
        self.assertEqual(3, len(property_calls))
        provenance = self.root / 'references/Hexalith.Builds/Props/ContainerProvenance.targets'
        for call in property_calls:
            self.assertIn('-getProperty:HexalithEventStoreVersion', call)
            self.assertIn('-p:UseHexalithProjectReferences=false', call)
            self.assertIn('-p:UseNuGetDeps=true', call)
            self.assertIn('-p:HexalithEventStoreFromSource=false', call)
            self.assertIn('-p:HexalithEventStoreVersion=7.6.0', call)
            self.assertIn('-p:HexalithBuildPackageVersions1=' + str(overlay), call)
            self.assertIn('-p:Hexalith1BuildPackageProps=' + str(overlay), call)
            self.assertIn('-p:Hexalith2BuildPackageProps=' + str(overlay), call)
            self.assertIn('-p:Hexalith3BuildPackageProps=' + str(overlay), call)
            self.assertIn('-p:HexalithContainerProvenanceTargets=' + str(provenance), call)
        self.assertEqual(['timeout', str(self.root), '--signal=TERM', '--kill-after=30s', '2280',
                          'python3', 'tools/live-topology/ci.py', 'prepare'], calls[0])
        # Preparation exports nothing; the run step reads the current evidence receipt by default.
        self.assertFalse((self.root / 'github-env').exists())
        self.assertNotIn('fixture-secret-token', json.dumps(prepared))

    def test_preparation_seals_bundle_once_and_exports_it_to_every_live_child(self):
        prepared = self.prepare()
        receipt = prepared['nativeCatalogBundle']
        bundle = Path(receipt['path'])
        manifest = (bundle / 'manifest.json').read_bytes()
        self.assertEqual(Path(prepared['privateDirectory']) / 'native-catalog-bundle', bundle)
        self.assertEqual(hashlib.sha256(manifest).hexdigest(), receipt['sha256'])
        prepared_calls = [args for name, _, *args in self.calls()
                          if name == 'dotnet' and '--Topology:PrepareNativeCatalog=true' in args]
        self.assertEqual(1, len(prepared_calls))
        self.assertTrue(prepared_calls[0][0].endswith('/Hexalith.McpCli.AppHost.dll'))
        self.assertEqual(0, (result := self.invoke('run-ci.sh')).returncode, result.stderr)
        inherited = [json.loads(line) for line in (self.root / 'runner-catalog-bundle.jsonl').read_text().splitlines()]
        self.assertEqual([receipt] * 4, inherited)
        self.assertEqual(1, sum('--Topology:PrepareNativeCatalog=true' in call for call in self.calls()
                                if call[0] == 'dotnet'))

    def test_owner_preparation_failure_never_seals_a_bundle(self):
        result = self.invoke('prepare-ci.sh', 'catalog-bundle-preparation-failure')
        self.assertNotEqual(0, result.returncode)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertNotIn('nativeCatalogBundle', receipt)
        self.assertIn('exited 23', receipt['error'])
        self.assertIn('selected owner preparation refused',
                      (self.evidence / 'native-catalog-preparation.stderr.txt').read_text())

    def test_bundle_drift_after_vectors_blocks_remaining_independent_cases(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'bundle-before-independent-cases')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('The prepared native catalog bundle no longer matches its preparation receipt.', result.stderr)
        self.assertEqual(2, len((self.root / 'runner-catalog-bundle.jsonl').read_text().splitlines()))
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertFalse(receipt['fullLiveAccepted'])
        self.assertEqual('passed', receipt['vectors']['result'])

    def test_tampered_manifest_or_bundle_tree_refuses_before_a_live_child(self):
        prepared = self.prepare()
        bundle = Path(prepared['nativeCatalogBundle']['path'])
        manifest = bundle / 'manifest.json'
        owner = bundle / 'tenants/owner.dll'
        original_manifest, original_owner = manifest.read_bytes(), owner.read_bytes()
        for change, error in [('missing', 'manifest.json'), ('manifest', 'no longer matches'),
                              ('owner', 'file hash differs'), ('extra', 'contains an extra file'),
                              ('symlink', 'linked or non-regular')]:
            with self.subTest(change=change):
                if change == 'missing': manifest.unlink()
                if change == 'manifest': manifest.write_bytes(original_manifest + b' ')
                if change == 'owner': owner.write_bytes(b'tampered')
                if change == 'extra': (bundle / 'extra').write_bytes(b'unapproved')
                if change == 'symlink': (bundle / 'extra').symlink_to(owner)
                result = self.invoke('run-ci.sh')
                self.assertNotEqual(0, result.returncode)
                self.assertIn(error, result.stderr)
                self.assertFalse((self.root / 'runner-catalog-bundle.jsonl').exists())
                manifest.write_bytes(original_manifest)
                owner.write_bytes(original_owner)
                (bundle / 'extra').unlink(missing_ok=True)

    def test_prepared_private_directory_cannot_be_missing_invalid_or_symlinked(self):
        prepared = self.prepare()
        preparation = self.evidence / 'preparation.json'
        original_root = Path(prepared['privateDirectory'])
        alias = self.root / 'linked-native-preparation'
        alias.symlink_to(original_root, target_is_directory=True)
        expected_directory = 'The preparation receipt must name a private directory.'
        expected_unlinked = 'The prepared native catalog bundle must use existing unlinked directories.'
        for value, diagnostic in [(None, expected_directory), (42, expected_directory),
                                  ('  ', expected_directory), (str(alias) + '/', expected_unlinked)]:
            with self.subTest(value=value):
                bad_preparation = dict(prepared)
                if value is None:
                    del bad_preparation['privateDirectory']
                else:
                    bad_preparation['privateDirectory'] = value
                preparation.write_text(json.dumps(bad_preparation))
                result = self.invoke('run-ci.sh')
                self.assertNotEqual(0, result.returncode)
                self.assertIn('ValueError: ' + diagnostic, result.stderr)
                self.assertFalse((self.root / 'runner-catalog-bundle.jsonl').exists())

    def test_preparation_binds_the_hosted_head_catalog_and_capture_failure_stops_it(self):
        prepared = self.prepare()
        capture = self.evidence / 'head-catalog.json'
        self.assertEqual({'path': str(capture), 'sha256': hashlib.sha256(capture.read_bytes()).hexdigest()},
                         prepared['headCatalog'])
        calls = self.calls()
        position = next(index for index, call in enumerate(calls) if call[0] == 'timeout'
                        and any(value.endswith('capture_heads.py') for value in call))
        self.assertIn('--host', calls[position])
        self.assertEqual('180', calls[position][4])
        self.assertTrue(any(any(value.endswith('bootstrap-runtime.py') for value in call)
                            for call in calls[position + 1:]))
        self.fresh_evidence()
        failed = self.invoke('prepare-ci.sh', 'catalog-capture-failure')
        self.assertNotEqual(0, failed.returncode)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertNotIn('headCatalog', receipt)

    def test_execution_refuses_missing_changed_or_inconsistent_head_catalog_capture(self):
        prepared = self.prepare()
        capture = Path(prepared['headCatalog']['path'])
        preparation = self.evidence / 'preparation.json'
        original_capture, original_preparation = capture.read_bytes(), preparation.read_bytes()
        for mode in ('missing-binding', 'missing-file', 'changed-bytes', 'inconsistent-dll-map', 'failed-capture'):
            with self.subTest(mode=mode):
                try:
                    document = json.loads(original_preparation)
                    if mode == 'missing-binding':
                        document.pop('headCatalog')
                    elif mode == 'missing-file':
                        capture.unlink()
                    elif mode == 'changed-bytes':
                        capture.write_bytes(original_capture + b' ')
                    else:
                        evidence = json.loads(original_capture)
                        if mode == 'failed-capture':
                            evidence['result'] = 'failed'
                        else:
                            evidence['binariesSha256']['unexpected.dll'] = '0' * 64
                        capture.write_text(json.dumps(evidence))
                        document['headCatalog']['sha256'] = hashlib.sha256(capture.read_bytes()).hexdigest()
                    preparation.write_text(json.dumps(document))
                    result = self.invoke('run-ci.sh')
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn('head Catalog capture', result.stderr)
                    self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                finally:
                    capture.write_bytes(original_capture)
                    preparation.write_bytes(original_preparation)

    def test_native_builds_inherit_one_fresh_task_owned_package_cache(self):
        self.env['NUGET_PACKAGES'] = str(self.root / 'unpublished-global-candidates')
        prepared = self.prepare()
        cache = Path(prepared['nugetPackages'])
        self.assertTrue(cache.is_relative_to(Path(prepared['privateDirectory'])))
        self.assertNotEqual(self.env['NUGET_PACKAGES'], str(cache))
        calls = [json.loads(line) for line in (self.root / 'dotnet-package-caches.jsonl').read_text().splitlines()]
        builds = [call for call in calls if call['args'][0] in ('build', 'msbuild')]
        self.assertEqual(8, len(builds))
        self.assertEqual({str(cache)}, {call['cache'] for call in builds})
        self.assertEqual(0, self.invoke('run-ci.sh').returncode)

    def test_separate_adapter_materializes_its_ordinary_package_runtime_closure(self):
        prepared = self.prepare()
        builds = [call for call in self.calls() if call[0] == 'dotnet' and call[2] == 'build']
        selected = [call for call in builds if '-p:CopyLocalLockFileAssemblies=true' in call]
        self.assertEqual(1, len(selected))
        self.assertEqual('src/Hexalith.Parties.EventStoreExtensions/Hexalith.Parties.EventStoreExtensions.csproj', selected[0][3])
        self.assertEqual(str(Path(prepared['sourceFixtureRoot']) / 'Hexalith.Parties'), selected[0][1])
        self.assertIn('-p:HexalithEventStoreFromSource=false', selected[0])
        self.assertIn('-p:HexalithEventStoreVersion=7.6.0', selected[0])

    def test_competing_nested_catalog_is_rechecked_before_either_live_runner(self):
        prepared = self.prepare()
        module = self.ci_module()
        nested = self.root / 'references/Hexalith.Parties/references/Hexalith.Builds/.git'
        nested.parent.mkdir(parents=True)
        nested.write_bytes(b'untouched nested checkout')
        with patch.dict(os.environ, self.env, clear=True):
            with self.assertRaisesRegex(ValueError, 'Competing nested Builds catalog'):
                module.require_prepared_provenance(prepared, self.evidence)
        self.assertEqual(b'untouched nested checkout', nested.read_bytes())
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Competing nested Builds catalog', result.stderr)
        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())

    def test_competing_nested_catalog_created_after_vectors_blocks_independent_smoke(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'nested-before-smoke')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Competing nested Builds catalog', result.stderr)
        actual = (self.root / 'runner-gateway-environment.jsonl').read_text().splitlines()
        self.assertEqual(2, len(actual))
        nested = self.root / 'references/Hexalith.Tenants/references/Hexalith.Builds/.git'
        self.assertEqual(b'untouched nested checkout', nested.read_bytes())

    def test_source_catalog_override_reaches_all_builds_and_both_isolated_runners(self):
        self.env['CustomAfterMicrosoftCommonTargets'] = str(self.root / 'untrusted.targets')
        self.env['CustomAfterDirectoryBuildTargets'] = str(self.root / 'untrusted-after-directory.targets')
        self.env['RestoreConfigFile'] = str(self.root / 'untrusted.config')
        self.env['NUGET_HTTP_CACHE_PATH'] = str(self.root / 'untrusted-http')
        prepared = self.prepare()
        override = Path(prepared['privateDirectory']) / 'source-runtime-overrides.targets'
        after_directory = Path(prepared['privateDirectory']) / 'source-runtime-after-directory.targets'
        config = Path(prepared['privateDirectory']) / 'source-restore.config'
        http_cache = Path(prepared['privateDirectory']) / 'source-http'
        self.assertEqual(hashlib.sha256(override.read_bytes()).hexdigest(), prepared['sourcePackageCatalog']['overridesSha256'])
        self.assertEqual(hashlib.sha256(after_directory.read_bytes()).hexdigest(),
                         prepared['sourcePackageCatalog']['afterDirectorySha256'])
        self.assertEqual(hashlib.sha256(config.read_bytes()).hexdigest(), prepared['sourcePackageCatalog']['restoreConfigSha256'])
        warning_policy = ET.parse(override).getroot().findall('./PropertyGroup/WarningsNotAsErrors')
        self.assertEqual(1, len(warning_policy))
        self.assertEqual('', warning_policy[0].text or '')
        calls = [json.loads(line) for line in (self.root / 'dotnet-package-caches.jsonl').read_text().splitlines()]
        builds = [call for call in calls if call['args'][0] in ('build', 'msbuild')]
        self.assertEqual({str(override)}, {call['overrides'] for call in builds})
        self.assertEqual({str(after_directory)}, {call['afterDirectory'] for call in builds})
        self.assertEqual({str(config)}, {call['restoreConfig'] for call in builds})
        self.assertEqual({str(http_cache)}, {call['httpCache'] for call in builds})
        result = self.invoke('run-ci.sh')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        inherited = [json.loads(line) for line in (self.root / 'runner-source-overrides.jsonl').read_text().splitlines()]
        self.assertEqual([str(override)] * 4, inherited)
        inherited_after = [json.loads(line) for line in (self.root / 'runner-after-directory.jsonl').read_text().splitlines()]
        self.assertEqual([str(after_directory)] * 4, inherited_after)
        inherited_restore = [json.loads(line) for line in (self.root / 'runner-restore.jsonl').read_text().splitlines()]
        self.assertEqual([{'config': str(config), 'httpCache': str(http_cache)}] * 4, inherited_restore)

    def test_source_targets_select_and_validate_only_the_tenants_logging_generator(self):
        prepared = self.prepare()
        overrides = ET.parse(Path(prepared['privateDirectory']) / 'source-runtime-overrides.targets').getroot()
        tenant = "'$(MSBuildProjectName)' == 'Hexalith.Tenants'"
        group = next(group for group in overrides.findall('./PropertyGroup') if group.get('Condition') == tenant)
        self.assertEqual('false', group.findtext('DisableMicrosoftExtensionsLoggingSourceGenerator'))
        generator = overrides.find("./Target[@Name='McpCliRequireDeterministicLoggingGenerator']")
        self.assertEqual('CoreCompile', generator.get('BeforeTargets'))
        self.assertEqual(tenant, generator.get('Condition'))
        for item, filename, identity in (
                ('_McpCliTelemetryLoggingGenerator', 'Microsoft.Gen.Logging',
                 {'NuGetPackageId': 'Microsoft.Extensions.Telemetry.Abstractions', 'NuGetPackageVersion': '11.1.0'}),
                ('_McpCliStandardLoggingGenerator', 'Microsoft.Extensions.Logging.Generators',
                 {'NuGetPackageId': 'Microsoft.NETCore.App.Ref', 'NuGetPackageVersion': '11.0.1',
                  'FrameworkReferenceName': 'Microsoft.NETCore.App', 'FrameworkReferenceVersion': '11.0.1'})):
            with self.subTest(generator=filename):
                selector = generator.find(f'./ItemGroup/{item}')
                self.assertEqual({'Include': '@(Analyzer)', 'Condition': f"'%(Analyzer.Filename)' == '{filename}'"},
                                 selector.attrib)
                expected = generator.find(f'./ItemGroup/{item}Expected')
                self.assertEqual(f'@({item})', expected.get('Include'))
                self.assertEqual(' And '.join(f"'%({item}.{key})' == '{value}'" for key, value in identity.items()),
                                 expected.get('Condition'))
        self.assertEqual({"'@(_McpCliTelemetryLoggingGenerator->Count())' != '1'",
                          "'@(_McpCliTelemetryLoggingGeneratorExpected->Count())' != '1'",
                          "'@(_McpCliStandardLoggingGenerator->Count())' != '1'",
                          "'@(_McpCliStandardLoggingGeneratorExpected->Count())' != '1'"},
                         {error.get('Condition') for error in generator.findall('./Error')})
        self.assertEqual([{'Remove': '@(_McpCliTelemetryLoggingGenerator)'}],
                         [item.attrib for item in generator.findall('./ItemGroup/Analyzer')])

    def test_tenants_telemetry_logging_generator_matches_restored_apphost_telemetry_version(self):
        assets = json.loads((HERE.parents[1] / 'tests/Hexalith.McpCli.AppHost/obj/project.assets.json').read_text())
        telemetry_versions = [key.split('/', 1)[1] for key in assets['libraries']
                              if key.startswith('Microsoft.Extensions.Telemetry.Abstractions/')]
        self.assertEqual(1, len(telemetry_versions), telemetry_versions)
        restored_version = telemetry_versions[0]
        prepared = self.prepare()
        overrides = ET.parse(Path(prepared['privateDirectory']) / 'source-runtime-overrides.targets').getroot()
        expected = overrides.find(
            "./Target[@Name='McpCliRequireDeterministicLoggingGenerator']/ItemGroup/_McpCliTelemetryLoggingGeneratorExpected")
        self.assertIsNotNone(expected)
        self.assertEqual(
            "'%(_McpCliTelemetryLoggingGenerator.NuGetPackageId)' == 'Microsoft.Extensions.Telemetry.Abstractions'"
            f" And '%(_McpCliTelemetryLoggingGenerator.NuGetPackageVersion)' == '{restored_version}'",
            expected.get('Condition'))

    def test_source_catalog_escapes_special_msbuild_literal_characters(self):
        path = Path("owner ' & % $ @ (graph);?*")
        self.assertEqual('owner %27 & %25 %24 %40 %28graph%29%3B%3F%2A', ci.msbuild_path_literal(path))

    def test_online_audit_receipt_reaches_both_runners_and_refuses_drift(self):
        prepared = self.prepare()
        audit = prepared['readerAudit']
        document = json.loads(Path(audit['path']).read_text())
        self.assertEqual('audited', document['result'])
        self.assertTrue(document['packages'])
        builds = [call for call in self.calls() if call[0] == 'dotnet' and call[2] == 'build']
        self.assertTrue(all(all(value in call for value in ('-p:NuGetAudit=true', '-p:NuGetAuditMode=all',
                                                           '-p:NuGetAuditLevel=low', '-p:TreatWarningsAsErrors=true',
                                                           '-p:WarningsNotAsErrors=')) for call in builds))
        self.assertEqual(set(document['packages']), set(document['archives']))
        self.assertEqual(3, len([call for call in self.calls() if call[0] == 'curl'
                                 and any('vulnerabilities/' in str(value) for value in call)]))
        self.assertEqual(4, len(prepared['nativeAudits']))
        curl = next(index for index, call in enumerate(self.calls())
                    if call[0] == 'curl' and any('vulnerabilities/index.json' in str(value) for value in call))
        tenants = next(index for index, call in enumerate(self.calls())
                       if call[0] == 'dotnet' and call[2] == 'build'
                       and call[3] == 'src/Hexalith.Tenants/Hexalith.Tenants.csproj')
        parties = next(index for index, call in enumerate(self.calls())
                       if call[0] == 'dotnet' and call[2] == 'build'
                       and call[3] == 'src/Hexalith.Parties/Hexalith.Parties.csproj')
        self.assertLess(curl, tenants)
        self.assertLess(curl, parties)
        projects = next(index for index, call in enumerate(self.calls())
                        if call[0] == 'dotnet' and call[2] == 'build'
                        and call[3] == 'src/Hexalith.Projects.Server/Hexalith.Projects.Server.csproj')
        self.assertLess(curl, projects)
        self.assertTrue(all(source['policy']['warnings']['allWarningsAsErrors'] for source in document['sources'].values()))
        tenants = 'references/Hexalith.Tenants/src/Hexalith.Tenants/Hexalith.Tenants.csproj'
        self.assertEqual([], document['sources'][tenants]['policy']['warnings']['warnNotAsError'])
        result = self.invoke('run-ci.sh')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        inherited = [json.loads(line) for line in (self.root / 'runner-reader-audit.jsonl').read_text().splitlines()]
        self.assertEqual([audit] * 4, inherited)
        Path(audit['path']).write_text('{}')
        with self.assertRaisesRegex(ValueError, 'online audit proof changed'):
            self.ci_module().require_reader_audit(prepared)

    def test_source_advisory_confirmed_rotation_recovers_once_and_binds_winning_caches(self):
        result = self.invoke('prepare-ci.sh', 'advisory-source-rotation')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        preparation = self.evidence / 'preparation.json'
        prepared = json.loads(preparation.read_text())
        private = Path(prepared['privateDirectory'])
        expected_packages = str(private / 'packages-retry-1')
        expected_http = str(private / 'source-http-retry-1')
        self.assertEqual('prepared', prepared['result'])
        self.assertEqual(expected_packages, prepared['nugetPackages'])
        self.assertEqual(expected_http, prepared['nugetHttpCache'])
        self.assertEqual('match', prepared['sourceAdvisories']['classification'])
        self.assertEqual(1, prepared['sourceAdvisories']['recoveryAttempt'])
        self.assertEqual('confirmed_rotation', prepared['sourceAdvisories']['priorRotationDiagnostic']['classification'])
        self.assertEqual(str(private / 'source-advisories-retry-1'), prepared['sourceAdvisories']['directory'])

        diag = json.loads((self.evidence / 'source-advisories-diagnostic.json').read_text())
        attempt0_diag = json.loads((self.evidence / 'source-advisories-attempt-0-diagnostic.json').read_text())
        self.assertEqual('match', diag['classification'])
        self.assertEqual(1, diag['recoveryAttempt'])
        self.assertEqual('confirmed_rotation', diag['priorRotationDiagnostic']['classification'])
        self.assertEqual('confirmed_rotation', attempt0_diag['classification'])
        self.assertEqual(['unrelated.pkg'], attempt0_diag['semanticDiff']['addedPackages'])
        self.assertGreater(attempt0_diag['semanticDiff']['restoredPackageCount'], 0)

        dotnet_calls = [json.loads(line) for line in (self.root / 'dotnet-package-caches.jsonl').read_text().splitlines()]
        source_restores = [call for call in dotnet_calls if call['args'][0] == 'restore' and call['args'][1].startswith('src/')]
        self.assertEqual(10, len(source_restores))
        self.assertEqual({str(private / 'packages')}, {call['cache'] for call in source_restores[:5]})
        self.assertEqual({str(private / 'source-http')}, {call['httpCache'] for call in source_restores[:5]})
        self.assertEqual({expected_packages}, {call['cache'] for call in source_restores[5:]})
        self.assertEqual({expected_http}, {call['httpCache'] for call in source_restores[5:]})
        self.assertTrue(all('--force' in call['args'] for call in source_restores[5:]))
        builds = [call for call in dotnet_calls if call['args'][0] in ('build', 'msbuild')]
        self.assertEqual(8, len(builds))
        self.assertEqual({expected_packages}, {call['cache'] for call in builds})
        self.assertEqual({expected_http}, {call['httpCache'] for call in builds})

        reader_doc = json.loads(Path(prepared['readerAudit']['path']).read_text())
        self.assertEqual(prepared['sourceAdvisories'], reader_doc['sourceAdvisories'])
        self.assertEqual(4, len(reader_doc['nativeAudits']))
        self.ci_module().require_reader_audit(prepared)

        with patch.dict(os.environ, self.env, clear=True):
            _, _, _, env_map, _, _ = self.ci_module().load_prepared_context(self.evidence)
        self.assertEqual(expected_packages, env_map['NUGET_PACKAGES'])
        self.assertEqual(expected_http, env_map['NUGET_HTTP_CACHE_PATH'])

        original_preparation = preparation.read_bytes()
        try:
            for field, previous_cache, label in (('nugetPackages', 'packages', 'package'),
                                                  ('nugetHttpCache', 'source-http', 'HTTP')):
                with self.subTest(field=field), patch.dict(os.environ, self.env, clear=True):
                    preparation.write_text(json.dumps({**prepared, field: str(private / previous_cache)}))
                    with self.assertRaisesRegex(ValueError, f'Prepared NuGet {label} cache .* verified restore attempt'):
                        self.ci_module().load_prepared_context(self.evidence)
        finally:
            preparation.write_bytes(original_preparation)

        run_result = self.invoke('run-ci.sh')
        self.assertEqual(0, run_result.returncode, run_result.stdout + run_result.stderr)
        inherited_restore = [json.loads(line) for line in (self.root / 'runner-restore.jsonl').read_text().splitlines()]
        config = str(private / 'source-restore.config')
        self.assertEqual([{'config': config, 'httpCache': expected_http}] * 4, inherited_restore)
        self.assertFalse(private.exists())

    def test_source_restore_caches_require_an_exact_supported_attempt(self):
        for attempt in (None, True, '1', 2):
            with self.subTest(attempt=attempt), self.assertRaisesRegex(ValueError, 'valid restore attempt'):
                ci.source_restore_caches(self.root, attempt)

    def test_source_advisory_second_rotation_fails_closed_without_second_retry(self):
        result = self.invoke('prepare-ci.sh', 'advisory-second-rotation')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('persistent_mismatch', result.stderr)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertIn('persistent_mismatch', receipt['error'])
        diag = json.loads((self.evidence / 'source-advisories-diagnostic.json').read_text())
        self.assertEqual('persistent_mismatch', diag['classification'])
        self.assertEqual('second_mismatch_after_retry', diag['reason'])
        self.assertEqual(1, diag['recoveryAttempt'])
        self.assertEqual('confirmed_rotation', diag['priorRotationDiagnostic']['classification'])
        private = Path(receipt['privateDirectory'])
        self.assertFalse((private / 'packages-retry-2').exists())
        self.assertFalse((private / 'source-http-retry-2').exists())
        dotnet_calls = [json.loads(line) for line in (self.root / 'dotnet-package-caches.jsonl').read_text().splitlines()]
        source_restores = [call for call in dotnet_calls if call['args'][0] == 'restore' and call['args'][1].startswith('src/')]
        self.assertEqual(10, len(source_restores))
        self.assertEqual([], [call for call in dotnet_calls if call['args'][0] == 'build'])

    def test_source_advisory_unavailable_feed_fails_closed_with_zero_retries(self):
        result = self.invoke('prepare-ci.sh', 'advisory-feed-unavailable')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('unavailable', result.stderr)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertIn('unavailable', receipt['error'])
        diag = json.loads((self.evidence / 'source-advisories-diagnostic.json').read_text())
        self.assertEqual('unavailable', diag['classification'])
        self.assertEqual(0, diag['recoveryAttempt'])
        self.assertEqual(503, diag['pages']['index']['httpStatus'])
        self.assertEqual({'retry-after': '30'}, diag['pages']['index']['headers'])
        private = Path(receipt['privateDirectory'])
        self.assertFalse((private / 'packages-retry-1').exists())
        self.assertFalse((private / 'source-http-retry-1').exists())
        dotnet_calls = [json.loads(line) for line in (self.root / 'dotnet-package-caches.jsonl').read_text().splitlines()]
        source_restores = [call for call in dotnet_calls if call['args'][0] == 'restore' and call['args'][1].startswith('src/')]
        self.assertEqual(5, len(source_restores))
        self.assertEqual([], [call for call in dotnet_calls if call['args'][0] == 'build'])

    def test_source_restore_nu1902_fails_closed_as_advisory_affecting_graph(self):
        result = self.invoke('prepare-ci.sh', 'advisory-nu1902-failure')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('advisory_affecting_graph', result.stderr)
        self.assertIn('NU1902', result.stderr)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertIn('advisory_affecting_graph', receipt['error'])
        self.assertIn('NU1902', receipt['error'])
        diag = json.loads((self.evidence / 'source-advisories-diagnostic.json').read_text())
        self.assertEqual('advisory_affecting_graph', diag['classification'])
        self.assertEqual(['NU1902'], diag['advisoryCodes'])
        self.assertEqual(0, diag['recoveryAttempt'])
        self.assertEqual(['hexalith.eventstore.gateway'],
                         [item['packageId'] for item in diag['semanticDiff']['restoredPackageIntersection']])
        self.assertEqual([], [call for call in self.calls() if call[0] == 'dotnet' and call[2] == 'build'])

    def test_module_audit_forward_rotation_verifies_against_live_and_passes_run(self):
        result = self.invoke('prepare-ci.sh', 'advisory-module-rotation')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        prepared = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('prepared', prepared['result'])
        mod0_diag = json.loads((self.evidence / 'module-audit-0-advisory-diagnostic.json').read_text())
        self.assertEqual('match', mod0_diag['classification'])
        self.assertEqual('live', mod0_diag['source'])
        self.assertEqual('forward_rotation_over_proven_verified_against_live', mod0_diag['provenSnapshotDrift'])
        for idx in (1, 2, 3):
            mod_diag = json.loads((self.evidence / f'module-audit-{idx}-advisory-diagnostic.json').read_text())
            self.assertEqual('match', mod_diag['classification'])
            self.assertEqual('proven', mod_diag['source'])
        vuln_curls = [call for call in self.calls() if call[0] == 'curl'
                      and any('vulnerabilities/' in str(value) for value in call)]
        self.assertEqual(6, len(vuln_curls))
        run_result = self.invoke('run-ci.sh')
        self.assertEqual(0, run_result.returncode, run_result.stdout + run_result.stderr)

    def test_source_persistent_mismatch_and_module_drift_fail_with_zero_source_retries(self):
        for mode, diag_file in (
            ('advisory-source-persistent-mismatch', 'source-advisories-diagnostic.json'),
            ('advisory-module-drift-fail', 'module-audit-0-advisory-diagnostic.json'),
        ):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                (self.root / 'dotnet-package-caches.jsonl').unlink(missing_ok=True)
                result = self.invoke('prepare-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn('persistent_mismatch', result.stderr)
                receipt = json.loads((self.evidence / 'preparation.json').read_text())
                self.assertEqual('failed', receipt['result'])
                private = Path(receipt['privateDirectory'])
                self.assertFalse((private / 'packages-retry-1').exists())
                self.assertFalse((private / 'source-http-retry-1').exists())
                dotnet_calls = [json.loads(line) for line in (self.root / 'dotnet-package-caches.jsonl').read_text().splitlines()]
                source_restores = [call for call in dotnet_calls if call['args'][0] == 'restore' and call['args'][1].startswith('src/')]
                self.assertEqual(5, len(source_restores))
                self.assertEqual([], [call for call in dotnet_calls if call['args'][0] == 'build'])
                diag = json.loads((self.evidence / diag_file).read_text())
                self.assertEqual('persistent_mismatch', diag['classification'])

    def test_source_attempt_1_non_rotation_failures_preserve_prior_rotation_diagnostic(self):
        for mode, expected_cls in (
            ('advisory-retry-unavailable', 'unavailable'),
            ('advisory-retry-nu1902', 'advisory_affecting_graph'),
        ):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                result = self.invoke('prepare-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn(expected_cls, result.stderr)
                diag = json.loads((self.evidence / 'source-advisories-diagnostic.json').read_text())
                self.assertEqual(expected_cls, diag['classification'])
                self.assertEqual(1, diag['recoveryAttempt'])
                self.assertIsNotNone(diag['priorRotationDiagnostic'])
                self.assertEqual('confirmed_rotation', diag['priorRotationDiagnostic']['classification'])

    def test_zero_exit_source_policy_or_advisory_violation_and_retry_1_missing_archive_fail_before_builds(self):
        for mode, expected_text, expected_cls in (
            ('advisory-zero-exit-nu1902', 'NU1902', 'advisory_affecting_graph'),
            ('advisory-zero-exit-weakened-policy', 'low-and-higher', 'advisory_affecting_graph'),
            ('advisory-missing-source-index', 'found 0 indexes', 'unavailable'),
            ('advisory-ambiguous-source-index', 'found 2 indexes', 'unavailable'),
        ):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                (self.root / 'calls.jsonl').unlink(missing_ok=True)
                result = self.invoke('prepare-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn(expected_text, result.stderr)
                diag = json.loads((self.evidence / 'source-advisories-diagnostic.json').read_text())
                self.assertEqual(expected_cls, diag['classification'])
                self.assertEqual([], [call for call in self.calls() if call[0] == 'dotnet' and call[2] == 'build'])

        self.fresh_evidence()
        (self.root / 'calls.jsonl').unlink(missing_ok=True)
        missing_archive = self.invoke('prepare-ci.sh', 'advisory-retry-missing-archive')
        self.assertNotEqual(0, missing_archive.returncode)
        self.assertIn('unambiguous package archive', missing_archive.stderr)
        self.assertEqual([], [call for call in self.calls() if call[0] == 'dotnet' and call[2] == 'build'])

    def test_projects_adapter_audit_suppression_fails_preparation(self):
        result = self.invoke('prepare-ci.sh', 'advisory-projects-adapter-nowarn')
        self.assertEqual(1, result.returncode)
        progress = result.stdout.splitlines()
        self.assertTrue(progress)
        self.assertTrue(all(line.startswith('Running (') for line in progress), result.stdout)
        error = ('AdvisoryVerificationError: The private native audit requires unsuppressed '
                 'low-and-higher all-dependency audits with every warning fatal.')
        self.assertEqual('Live CI failed: ' + error + '\n', result.stderr)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual(('failed', error), (receipt['result'], receipt['error']))
        diag = json.loads((self.evidence / 'source-advisories-diagnostic.json').read_text())
        self.assertEqual(('assets_policy', 'advisory_affecting_graph', True, 0),
                         (diag['source'], diag['classification'], diag['policyViolation'], diag['recoveryAttempt']))
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_source_cache_index_must_still_match_the_proven_snapshot_after_build(self):
        for mode, classification, detail in (
            ('advisory-missing-post-build-index', 'unavailable',
             'The native audit requires one complete freshly populated advisory cache (found 0 indexes).'),
            ('advisory-ambiguous-post-build-index', 'unavailable',
             'The native audit requires one complete freshly populated advisory cache (found 2 indexes).'),
            ('advisory-changed-post-build-index', 'persistent_mismatch',
             'The cache or its proven advisory snapshot changed after the source restore.'),
        ):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                (self.root / 'calls.jsonl').unlink(missing_ok=True)
                result = self.invoke('prepare-ci.sh', mode)
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertNotIn('Prepared live CI:', result.stdout)
                self.assertEqual(
                    'Live CI failed: AdvisoryVerificationError: The post-build source advisory cache is '
                    f'{classification} for page index: {detail}\n',
                    result.stderr,
                )
                receipt = json.loads((self.evidence / 'preparation.json').read_text())
                self.assertEqual('failed', receipt['result'])
                self.assertEqual('match', receipt['sourceAdvisories']['classification'])
                diag_path = self.evidence / 'source-advisories-post-build-diagnostic.json'
                self.assertEqual(str(diag_path), receipt['advisoryDiagnostics']['sourcePostBuild'])
                diagnostic = json.loads(diag_path.read_text())
                self.assertEqual(classification, diagnostic['classification'])
                self.assertEqual('source_advisory_snapshot_failed_post_build_check', diagnostic['reason'])
                self.assertEqual(0, diagnostic['recoveryAttempt'])
                self.assertEqual(['index'], diagnostic['offendingPages'])
                self.assertEqual(detail, diagnostic['errorDetail'])
                self.assertEqual(receipt['sourceAdvisories']['pages']['index']['sha256'], diagnostic['provenSha256'])
                builds = [call for call in self.calls() if call[0] == 'dotnet' and call[2] == 'build']
                self.assertEqual(['src/Hexalith.Tenants/Hexalith.Tenants.csproj'], [call[3] for call in builds])

    def test_prepared_provenance_rejects_tampered_advisory_directory_or_cache_escape(self):
        prepared = self.prepare()
        prep_path = self.evidence / 'preparation.json'
        original = prep_path.read_text()
        private = Path(prepared['privateDirectory'])
        symlink_dir = private / 'symlink-advisories'
        symlink_dir.symlink_to(private / 'source-advisories', target_is_directory=True)
        snapshot_dir = Path(prepared['sourceAdvisories']['directory'])
        symlink_page_dir = private / 'symlink-page-advisories'
        symlink_page_dir.mkdir()
        for item in snapshot_dir.iterdir():
            if item.name == 'index.json':
                (symlink_page_dir / item.name).symlink_to(item)
            elif item.is_file():
                shutil.copyfile(item, symlink_page_dir / item.name)
        cases = (
            ('sourceAdvisories', {**prepared['sourceAdvisories'], 'directory': str(self.root)}, 'advisory proof directory'),
            ('sourceAdvisories', {**prepared['sourceAdvisories'], 'directory': str(private)}, 'advisory proof directory'),
            ('sourceAdvisories', {**prepared['sourceAdvisories'], 'directory': str(symlink_dir)}, 'advisory proof directory'),
            ('sourceAdvisories', {**prepared['sourceAdvisories'], 'directory': 123}, 'advisory proof directory'),
            ('sourceAdvisories', {**prepared['sourceAdvisories'], 'classification': 'confirmed_rotation'}, 'verified match'),
            ('sourceAdvisories', {**prepared['sourceAdvisories'], 'pages': {}}, 'verified pages'),
            ('sourceAdvisories', {**prepared['sourceAdvisories'], 'pages': {'../escape': {'sha256': '0' * 64}}}, 'invalid page entry'),
            ('sourceAdvisories', {**prepared['sourceAdvisories'], 'directory': str(symlink_page_dir)}, 'changed after preparation'),
            ('nugetPackages', str(self.root), 'Prepared NuGet package cache'),
            ('nugetPackages', str(private), 'Prepared NuGet package cache'),
            ('nugetHttpCache', str(self.root), 'Prepared NuGet HTTP cache'),
            ('nugetHttpCache', str(private), 'Prepared NuGet HTTP cache'),
        )
        for index, (field, value, message) in enumerate(cases):
            with self.subTest(case=index, field=field):
                doc = json.loads(original)
                doc[field] = value
                prep_path.write_text(json.dumps(doc))
                try:
                    result = self.invoke('run-ci.sh')
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn(message, result.stderr)
                    self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                finally:
                    prep_path.write_text(original)

    def test_reader_audit_seals_complete_catalog_template_sources(self):
        module = self.ci_module()
        for relative in ("references/Hexalith.Platform/src/Hexalith.Platform.CatalogBuilder/PublishedCatalogArtifactCohort.cs",
                         "references/Hexalith.Platform/src/Hexalith.Platform.CatalogBuilder/OwnerPackageLock.cs",
                         "references/Hexalith.Builds/Props/Directory.Packages.props"):
            with self.subTest(relative=relative):
                path = self.root / relative
                original = path.read_bytes()
                try:
                    first = module.reader_audit_provenance()
                    self.assertEqual(hashlib.sha256(original).hexdigest(), first['inputs'][relative])
                    path.write_text('// changed source fixture')
                    second = module.reader_audit_provenance()
                    self.assertNotEqual(first['inputs'][relative], second['inputs'][relative])
                    path.unlink()
                    if path.suffix == '.cs' and path.name != 'Program.cs':
                        self.assertNotIn(relative, module.reader_audit_provenance()['inputs'])
                    else:
                        with self.assertRaises(FileNotFoundError):
                            module.reader_audit_provenance()
                finally:
                    path.write_bytes(original)

    def test_frozen_reader_without_cohort_source_prepares_and_rechecks_audit(self):
        relative = 'references/Hexalith.Platform/src/Hexalith.Platform.CatalogBuilder/PublishedCatalogArtifactCohort.cs'
        (self.root / relative).unlink()
        prepared = self.prepare()
        audit = json.loads(Path(prepared['readerAudit']['path']).read_text())
        self.assertNotIn(relative, audit['inputs'])
        self.assertIn(relative.replace('PublishedCatalogArtifactCohort.cs', 'Program.cs'), audit['inputs'])
        self.assertIn(relative.replace('PublishedCatalogArtifactCohort.cs', 'OwnerPackageLock.cs'), audit['inputs'])
        self.ci_module().require_reader_audit(prepared)
        (self.root / relative).write_text('// unexpected new source')
        try:
            with self.assertRaisesRegex(ValueError, 'online audit proof changed'):
                self.ci_module().require_reader_audit(prepared)
        finally:
            (self.root / relative).unlink()
        result = self.invoke('run-ci.sh')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        inherited = [json.loads(line) for line in (self.root / 'runner-reader-audit.jsonl').read_text().splitlines()]
        self.assertEqual(4, len(inherited))
        self.assertTrue(all(item == prepared['readerAudit'] for item in inherited))

    def test_current_source_policy_refuses_changed_missing_duplicate_conditional_and_unknown_root_rows(self):
        module = self.ci_module()
        original = (self.root / 'Directory.Build.props').read_text()
        self.assertEqual({name: version for name, (_, version) in SOURCE_PACKAGE_VERSIONS.items()},
                         module.source_package_versions(ET.fromstring(original)))
        for package in SOURCE_PACKAGE_VERSIONS:
            for defect in ('version', 'mode', 'missing', 'duplicate', 'conditional-row', 'conditional-group', 'metadata'):
                with self.subTest(package=package, defect=defect):
                    document = ET.fromstring(original)
                    group = document.find('ItemGroup')
                    row = next(item for item in group if (item.get('Update') or item.get('Include')) == package)
                    if defect == 'version': row.set('Version', '99.0.0')
                    if defect == 'mode':
                        mode = 'Include' if 'Include' in row.attrib else 'Update'
                        row.attrib.pop(mode)
                        row.set('Update' if mode == 'Include' else 'Include', package)
                    if defect == 'missing': group.remove(row)
                    if defect == 'duplicate': group.append(ET.fromstring(ET.tostring(row)))
                    if defect == 'conditional-row': row.set('Condition', "'$(TargetFramework)' == 'net11.0'")
                    if defect == 'conditional-group': group.set('Condition', 'false')
                    if defect == 'metadata': ET.SubElement(row, 'Version').text = '99.0.0'
                    with self.assertRaisesRegex(ValueError, 'exact finite unconditional root package overrides'):
                        module.source_package_versions(document)
        document = ET.fromstring(original)
        ET.SubElement(document.find('ItemGroup'), 'PackageVersion', {'Update': 'Unreviewed.Package', 'Version': '1.0.0'})
        with self.assertRaisesRegex(ValueError, 'exact finite unconditional root package overrides'):
            module.source_package_versions(document)
        document = ET.fromstring(original)
        nested = ET.SubElement(ET.SubElement(document, 'Target', {'Name': 'OverrideVersions'}), 'ItemGroup')
        ET.SubElement(nested, 'PackageVersion', {'Update': 'Microsoft.OpenApi', 'Version': '3.11.0'})
        with self.assertRaisesRegex(ValueError, 'exact finite unconditional root package overrides'):
            module.source_package_versions(document)

    def test_live_repository_directory_build_props_matches_source_package_versions(self):
        repository_props = ET.parse(HERE.parents[1] / 'Directory.Build.props').getroot()
        selected = ci.source_package_versions(repository_props)
        self.assertEqual('11.1.0', selected['Microsoft.Extensions.AI.Abstractions'])
        self.assertEqual({name: version for name, (_, version) in SOURCE_PACKAGE_VERSIONS.items()}, selected)

    def test_root_package_drift_refuses_preparation_and_execution_before_live(self):
        props = self.root / 'Directory.Build.props'
        original = props.read_text()
        error = 'The source package selections require the exact finite unconditional root package overrides.'
        props.write_text(original.replace('Version="5.12.0"', 'Version="5.9.0"'))
        result = self.invoke('prepare-ci.sh')
        self.assertEqual(1, result.returncode)
        self.assertEqual('Live CI failed: ValueError: ' + error + '\n', result.stderr)
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))
        self.assertEqual('ValueError: ' + error, json.loads((self.evidence / 'preparation.json').read_text())['error'])
        props.write_text(original)
        self.fresh_evidence()
        self.prepare()
        props.write_text(original.replace('Version="3.36.2"', 'Version="3.36.1"'))
        result = self.invoke('run-ci.sh')
        self.assertEqual(1, result.returncode)
        self.assertEqual('Live CI failed: ValueError: ' + error + '\n', result.stderr)
        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
        self.assertEqual('ValueError: ' + error, json.loads((self.evidence / 'ci-live.json').read_text())['error'])


    def test_mismatched_root_tenants_pin_refuses_before_source_builds(self):
        path = self.root / 'Directory.Build.props'
        path.write_text(path.read_text().replace('>8.2.5<', '>8.0.2<'))
        result = self.invoke('prepare-ci.sh')
        self.assertEqual(1, result.returncode)
        error = 'The qualified source catalog requires the exact root Tenants 8.2.5 pin.'
        self.assertEqual('Live CI failed: ValueError: ' + error + '\n', result.stderr)
        self.assertFalse(any(call[0] == 'dotnet' and call[2] in ('restore', 'build') and call[3].startswith('src/')
                             for call in self.calls()))
        self.assertEqual('ValueError: ' + error, json.loads((self.evidence / 'preparation.json').read_text())['error'])

    def test_mismatched_root_mcpcli_pin_refuses_before_source_builds(self):
        path = self.root / 'Directory.Build.props'
        path.write_text(path.read_text().replace('>6.0.3<', '>9.9.9<'))
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('exact root McpCli 6.0.3 pin', result.stderr)
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_reader_requires_complete_successful_online_graph_audits(self):
        module = self.ci_module()
        path = self.root / 'tests/Hexalith.McpCli.AppHost/obj/project.assets.json'
        original = path.read_text()
        for defect in ('disabled', 'direct-only', 'level', 'feed-failure', 'missing-package-hash',
                       'advisory-suppression', 'global-nowarn', 'package-nowarn', 'warn-not-error', 'not-all-errors'):
            with self.subTest(defect=defect):
                document = json.loads(original)
                if defect == 'disabled': document['project']['restore']['restoreAuditProperties']['enableAudit'] = 'false'
                if defect == 'direct-only': document['project']['restore']['restoreAuditProperties']['auditMode'] = 'direct'
                if defect == 'level': document['project']['restore']['restoreAuditProperties']['auditLevel'] = 'high'
                if defect == 'feed-failure': document['logs'] = [{'level': 'Warning', 'code': 'NU1900'}]
                if defect == 'missing-package-hash': next(iter(document['libraries'].values())).pop('sha512')
                if defect == 'advisory-suppression': document['project']['restore']['restoreAuditProperties']['suppressedAdvisories'] = {'https://github.com/advisories/GHSA-example': None}
                if defect == 'global-nowarn': document['project']['restore']['warningProperties']['noWarn'] = ['NU1903']
                if defect == 'warn-not-error': document['project']['restore']['warningProperties']['warnNotAsError'] = ['NU1901']
                if defect == 'not-all-errors': document['project']['restore']['warningProperties']['allWarningsAsErrors'] = False
                if defect == 'package-nowarn': document['project']['frameworks'] = {'net11.0': {'dependencies': {'Package': {'noWarn': ['NU1902']}}}}
                path.write_text(json.dumps(document))
                with self.assertRaisesRegex(ValueError, 'audit|content hashes'):
                    module.reader_audit_provenance()
        path.write_text(original)

    def test_audit_proof_drift_after_vectors_refuses_smoke(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'audit-before-smoke')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('online audit proof changed', result.stderr)
        self.assertEqual(2, len((self.root / 'runner-reader-audit.jsonl').read_text().splitlines()))

    def test_final_provenance_check_refuses_fixture_drift_during_smoke(self):
        diagnostic = 'The native reader online audit proof changed or is missing.'
        for phase in ('standalone', 'remaining'):
            with self.subTest(phase=phase):
                self.fresh_evidence()
                self.prepare()
                if phase == 'remaining':
                    boundary = self.invoke_ci('run-boundary')
                    self.assertEqual(0, boundary.returncode, boundary.stdout + boundary.stderr)
                    result = self.invoke_ci('run-remaining', 'audit-during-smoke')
                else:
                    result = self.invoke('run-ci.sh', 'audit-during-smoke')

                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertIn('run-vectors.py', result.stdout)
                self.assertIn('Hexalith.McpCli.Integration.Tests.GatewaySmokeTests', result.stdout)
                self.assertEqual('Live CI failed: ValueError: ' + diagnostic + '\n', result.stderr)
                report = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertEqual('passed', report['boundary']['result'])
                self.assertEqual('passed', report['vectors']['result'])
                self.assertEqual('passed', report['smoke']['result'])
                self.assertEqual('ValueError: ' + diagnostic, report['error'])

    def test_source_catalog_and_private_override_drift_refuse_before_live(self):
        prepared = self.prepare()
        private = Path(prepared['privateDirectory'])
        paths = [self.root / 'references/Hexalith.Builds/Props/Directory.Packages.props',
                 private / 'source-runtime-packages.props', private / 'source-runtime-overrides.targets',
                 private / 'source-runtime-after-directory.targets', private / 'source-restore.config',
                 private / 'Hexalith.Builds' / 'Props' / 'Directory.Packages.props',
                 private / 'Hexalith.Builds' / 'Props' / 'ContainerProvenance.targets']
        for path in paths:
            with self.subTest(path=path.name):
                original = path.read_bytes()
                try:
                    path.write_bytes(b'changed source build configuration')
                    result = self.invoke('run-ci.sh')
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn('source package', result.stderr)
                    self.assertIn('changed', result.stderr)
                    self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                finally:
                    path.write_bytes(original)

    def test_source_catalog_checkout_mismatch_or_owned_dirt_refuses_before_selection(self):
        self.env.update(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted')
        for mode in ('wrong-builds-source', 'dirty-builds-source'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                result = self.invoke('prepare-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn('pinned clean direct checkout', result.stderr)
                self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))
                self.assertFalse(any(call[0] == 'git' and call[2] in ('fetch', 'checkout') for call in self.calls()))

    def test_missing_container_provenance_targets_refuses_source_prepare(self):
        (self.root / 'references/Hexalith.Builds/Props/ContainerProvenance.targets').unlink()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('ContainerProvenance.targets', result.stderr)
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_after_preparation_source_and_selection_drift_refuse_before_vectors(self):
        self.prepare()
        selection_path = self.tools / 'native-runtime-current.json'
        original = selection_path.read_bytes()
        for mode in ('moved-source', 'dirty-source', 'foreign-source', 'selection'):
            with self.subTest(mode=mode):
                if mode == 'selection':
                    selection = json.loads(original)
                    selection['sources']['Hexalith.Parties']['commit'] = 'e' * 40
                    selection_path.write_text(json.dumps(selection))
                elif mode != 'dirty-source':
                    (self.root / 'source-drift.json').write_text(json.dumps({'source': 'Hexalith.Parties', 'mode': mode}))
                try:
                    result = self.invoke('run-ci.sh', 'dirty-source' if mode == 'dirty-source' else '')
                    self.assertNotEqual(0, result.returncode)
                    message = 'selection changed after preparation' if mode == 'selection' else 'source identity or clean owned files changed'
                    self.assertIn(message, result.stderr)
                    self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                    self.assertEqual('failed', json.loads((self.evidence / 'ci-live.json').read_text())['result'])
                finally:
                    selection_path.write_bytes(original)
                    (self.root / 'source-drift.json').unlink(missing_ok=True)

    def test_after_vector_source_and_selection_drift_refuse_before_independent_smoke(self):
        selection_path = self.tools / 'native-runtime-current.json'
        original = selection_path.read_bytes()
        for mode in ('moved-source', 'dirty-source', 'foreign-source', 'selection'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                try:
                    result = self.invoke('run-ci.sh', 'source-before-smoke-' + mode)
                    self.assertNotEqual(0, result.returncode)
                    message = 'selection changed after preparation' if mode == 'selection' else 'source identity or clean owned files changed'
                    self.assertIn(message, result.stderr)
                    runners = (self.root / 'runner-gateway-environment.jsonl').read_text().splitlines()
                    self.assertEqual(2, len(runners), 'Only the early boundary and vectors may run before source drift is refused.')
                    self.assertFalse((self.root / 'runner-smoke-output.json').exists())
                    self.assertEqual('failed', json.loads((self.evidence / 'ci-live.json').read_text())['result'])
                finally:
                    selection_path.write_bytes(original)
                    (self.root / 'source-drift.json').unlink(missing_ok=True)
                    (self.root / 'runner-gateway-environment.jsonl').unlink(missing_ok=True)

    def test_preparation_requires_exact_root_redis_override_before_builds(self):
        props = self.root / 'Directory.Build.props'
        for version in ('3.4.30', None):
            with self.subTest(version=version):
                self.fresh_evidence()
                props.write_text('<Project />' if version is None else
                    '<Project><ItemGroup><PackageVersion Update="StackExchange.Redis" Version="' + version + '" /></ItemGroup></Project>')
                result = self.invoke('prepare-ci.sh')
                self.assertNotEqual(0, result.returncode)
                self.assertIn('exact root Redis 3.5.0 override', result.stderr)
                self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))
                self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                self.assertEqual('failed', json.loads((self.evidence / 'preparation.json').read_text())['result'])

    def test_published_gateway_profile_binds_both_vector_and_independent_smoke(self):
        self.prepare()
        result = self.invoke('run-ci.sh')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        actual = [json.loads(line) for line in (self.root / 'runner-gateway-environment.jsonl').read_text().splitlines()]
        self.assertEqual([{'profile': 'true', 'sourceCommit': 'a' * 40}] * 4, actual)

    def test_changed_gateway_package_bytes_refuse_before_any_live_runner(self):
        self.prepare()
        with ZipFile(self.root / 'package-cache/hexalith.eventstore.gateway/7.6.0/hexalith.eventstore.gateway.7.6.0.nupkg', 'a') as archive:
            archive.writestr('changed.txt', b'changed')
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Public package archive hash mismatch: Hexalith.EventStore.Gateway', result.stderr)
        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())

    def test_actual_composition_and_client_public_tenants_bytes_are_sealed(self):
        self.prepare()
        for project, package in [('AppHost', 'Aspire'), ('ConformanceHost', 'Contracts')]:
            with self.subTest(project=project):
                path = self.root / 'tests' / ('Hexalith.McpCli.' + project) / 'bin/Release/net11.0' / ('Hexalith.Tenants.' + package + '.dll')
                original = path.read_bytes()
                try:
                    path.write_bytes(b'unpublished-local-candidate')
                    result = self.invoke('run-ci.sh')
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn('Deployed composition/client runtime differs from its authenticated public archive', result.stderr)
                    self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                finally:
                    path.write_bytes(original)

    def test_different_gateway_cohort_refuses_before_build_or_runtime(self):
        result = self.invoke('prepare-ci.sh', 'wrong-package-cohort')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('did not select the exact published EventStore cohort', result.stderr)
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_actual_domain_asset_version_and_project_mutations_refuse_prepare_and_execute(self):
        for phase in ('prepare', 'run'):
            self.fresh_evidence()
            source = self.root / 'references'
            if phase == 'run':
                source = Path(self.prepare()['sourceFixtureRoot'])
            for module in ('Tenants', 'Parties'):
                asset = source / f'Hexalith.{module}/src/Hexalith.{module}/obj/project.assets.json'
                original = asset.read_bytes()
                for defect in ('transitive-version', 'project-type'):
                    with self.subTest(module=module, phase=phase, defect=defect):
                        if phase == 'prepare':
                            self.fresh_evidence()
                        (self.root / 'runner-gateway-environment.jsonl').unlink(missing_ok=True)
                        changed = json.loads(original)
                        identity = 'Hexalith.EventStore.Contracts/7.6.0'
                        if defect == 'transitive-version':
                            changed['libraries']['Hexalith.EventStore.Contracts/4.0.3'] = changed['libraries'].pop(identity)
                        else:
                            changed['libraries'][identity]['type'] = 'project'
                        asset.write_text(json.dumps(changed))
                        try:
                            result = self.invoke('prepare-ci.sh' if phase == 'prepare' else 'run-ci.sh')
                            self.assertNotEqual(0, result.returncode)
                            self.assertIn('restored assets must contain only the exact published EventStore package cohort' if phase == 'prepare' else 'source fixture bytes changed', result.stderr)
                            self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                        finally:
                            asset.write_bytes(original)

    def test_archive_extracted_deployed_and_configuration_mutations_refuse_before_runners(self):
        package = self.root / 'package-cache/hexalith.eventstore.gateway/7.6.0'
        deployed = self.root / 'tests/Hexalith.McpCli.EventStoreGateway.TestHost/bin/Release/net11.0'
        source = self.root / 'references/Hexalith.EventStore/src/Hexalith.EventStore/appsettings.json'
        cases = [package / 'hexalith.eventstore.gateway.nuspec',
                 package / 'lib/net11.0/Hexalith.EventStore.Gateway.dll',
                 deployed / 'Hexalith.EventStore.Gateway.dll',
                 deployed / 'appsettings.gateway.json', source,
                 deployed.parents[2] / 'Configuration/appsettings.gateway.json',
                 deployed.parents[2] / 'Properties/launchSettings.json']
        for phase in ('prepare', 'run'):
            if phase == 'run':
                self.fresh_evidence()
                self.prepare()
            for path in cases:
                with self.subTest(phase=phase, path=str(path.relative_to(self.root))):
                    if phase == 'prepare':
                        self.fresh_evidence()
                    original = path.read_bytes()
                    path.write_bytes(original + b'changed')
                    try:
                        result = self.invoke('prepare-ci.sh' if phase == 'prepare' else 'run-ci.sh')
                        self.assertNotEqual(0, result.returncode)
                        self.assertIn('differs from', result.stderr)
                        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                    finally:
                        path.write_bytes(original)

    def test_preparation_requires_and_run_rechecks_the_gateway_apphost(self):
        apphost = self.root / 'tests/Hexalith.McpCli.EventStoreGateway.TestHost/bin/Release/net11.0/Hexalith.McpCli.EventStoreGateway.TestHost'
        apphost.chmod(0o644)
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('missing its regular executable apphost', result.stderr)

        apphost.chmod(0o755)
        self.fresh_evidence()
        prepared = self.prepare()
        self.assertEqual(hashlib.sha256(apphost.read_bytes()).hexdigest(),
                         prepared['gateway']['gatewayHost']['output'][apphost.name])
        apphost.write_bytes(b'changed SDK apphost')
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('gateway.gatewayHost.output.Hexalith.McpCli.EventStoreGateway.TestHost', result.stderr)
        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())

    def test_archive_only_utility_does_not_relax_actual_adapter_deployment_gate(self):
        project = self.root / 'references/Hexalith.Parties/src/Hexalith.Parties.EventStoreExtensions/Hexalith.Parties.EventStoreExtensions.csproj'
        output = project.parent / 'bin/Release/net11.0'
        transitive = output / 'Hexalith.EventStore.Server.dll'
        original = transitive.read_bytes()
        transitive.unlink()
        module = self.ci_module()
        utility = module.restored_cohort(project, 'Hexalith.EventStore.DomainService', deployed_required=False)
        self.assertIs(False, utility['deploymentRequired'])
        self.assertNotIn(transitive.name, utility['output'])
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Launched host is missing its restored EventStore binary', result.stderr)
        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
        transitive.write_bytes(original)
        copied = output / 'Hexalith.EventStore.DomainService.dll'
        copied.write_bytes(b'changed adapter copy')
        with self.assertRaisesRegex(ValueError, 'Deployed EventStore binary differs from its archive'):
            module.restored_cohort(project, 'Hexalith.EventStore.DomainService', deployed_required=False)


    def test_embedded_archive_identity_and_source_are_validated_before_preparation(self):
        folder = self.root / 'package-cache/hexalith.eventstore.gateway/7.6.0'
        archive = folder / 'hexalith.eventstore.gateway.7.6.0.nupkg'
        nuspec = folder / 'hexalith.eventstore.gateway.nuspec'
        original_archive, original_nuspec = archive.read_bytes(), nuspec.read_bytes()
        for before, after in ((b'<id>Hexalith.EventStore.Gateway</id>', b'<id>Wrong.Package</id>'),
                              (b'<version>7.6.0</version>', b'<version>4.0.3</version>'),
                              (b'a' * 40, b'not-a-source-commit')):
            with self.subTest(replacement=after):
                self.fresh_evidence()
                with ZipFile(archive) as opened:
                    files = {name: opened.read(name) for name in opened.namelist()}
                name = next(name for name in files if name.endswith('.nuspec'))
                files[name] = files[name].replace(before, after)
                with ZipFile(archive, 'w') as changed:
                    for name, value in files.items(): changed.writestr(name, value)
                nuspec.write_bytes(original_nuspec.replace(before, after))
                selection_path = self.tools / 'native-runtime-current.json'
                original_selection = selection_path.read_bytes()
                selection = json.loads(original_selection)
                next(package for package in selection['packages'] if package['id'] == 'Hexalith.EventStore.Gateway')['sha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
                selection_path.write_text(json.dumps(selection))
                try:
                    result = self.invoke('prepare-ci.sh')
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn('Public package identity or repository source differs', result.stderr)
                    self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                finally:
                    archive.write_bytes(original_archive)
                    nuspec.write_bytes(original_nuspec)
                    selection_path.write_bytes(original_selection)

    def test_configuration_change_with_preserved_native_parity_still_refuses(self):
        self.prepare()
        host = self.root / 'tests/Hexalith.McpCli.EventStoreGateway.TestHost'
        for path in (self.root / 'references/Hexalith.EventStore/src/Hexalith.EventStore/appsettings.json',
                     host / 'Configuration/appsettings.gateway.json',
                     host / 'bin/Release/net11.0/appsettings.gateway.json'):
            path.write_text('{"changedButMatching":true}')
        manifest = host / 'Configuration/provenance-current.json'
        changed = json.loads(manifest.read_text())
        changed['files']['Configuration/appsettings.gateway.json']['sha256'] = hashlib.sha256(
            (host / 'Configuration/appsettings.gateway.json').read_bytes()).hexdigest()
        manifest.write_text(json.dumps(changed))
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('gateway package identity or bytes changed', result.stderr)
        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())

    def test_snapshot_manifest_cohort_source_identity_and_blob_binding_refuse_before_runners(self):
        host = self.root / 'tests/Hexalith.McpCli.EventStoreGateway.TestHost'
        manifest = host / 'Configuration/provenance-current.json'
        original = manifest.read_text()
        cases = [('eventStoreVersion', '4.0.3'), ('sourceCommit', 'not-a-commit'),
                 ('sourceRepository', 'https://example.invalid/forged'), ('profile', 'native')]
        for phase in ('prepare', 'run'):
            if phase == 'run':
                self.fresh_evidence()
                self.prepare()
            for key, value in cases:
                with self.subTest(phase=phase, field=key):
                    if phase == 'prepare':
                        self.fresh_evidence()
                    changed = json.loads(original)
                    changed[key] = value
                    manifest.write_text(json.dumps(changed))
                    try:
                        result = self.invoke('prepare-ci.sh' if phase == 'prepare' else 'run-ci.sh')
                        self.assertNotEqual(0, result.returncode)
                        self.assertIn('snapshot must declare its exact published cohort and native source identity', result.stderr)
                        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())
                    finally:
                        manifest.write_text(original)
        # A freshly rehashed snapshot still must match the exact declared source blob.
        self.fresh_evidence()
        snapshot = host / 'Configuration/appsettings.gateway.json'
        snapshot.write_text('{"changed":true}')
        changed = json.loads(original)
        changed['files']['Configuration/appsettings.gateway.json']['sha256'] = hashlib.sha256(snapshot.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(changed))
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('snapshot differs from its exact native source blob', result.stderr)
        self.assertFalse((self.root / 'runner-gateway-environment.jsonl').exists())

    def test_second_provenance_check_refuses_drift_after_vectors_before_smoke(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'tamper-after-vectors')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Deployed EventStore binary differs from its archive', result.stderr)
        actual = (self.root / 'runner-gateway-environment.jsonl').read_text().splitlines()
        self.assertEqual(2, len(actual), 'Only the early boundary and vectors may run before post-vector drift is refused.')

    def test_fresh_pkcs8_private_keys_are_redacted_in_direct_escaped_and_xml_diagnostics(self):
        import base64
        from html import escape
        pem = subprocess.check_output(
            ['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048'],
            stderr=subprocess.DEVNULL)
        key = base64.b64encode(subprocess.check_output(
            ['openssl', 'pkcs8', '-topk8', '-nocrypt', '-outform', 'DER'], input=pem,
            stderr=subprocess.DEVNULL)).decode()
        module = self.ci_module()
        field = 'Authentication__BoundStreamRead__PrivateKey'
        direct = json.dumps({field: key, 'meaningful': 'retained', 'publicKey': 'nonsecret-public-trust'})
        for text in (direct, json.dumps({'diagnostic': direct}), field + '=' + key,
                     json.dumps({'diagnostic': json.dumps({'nested': direct})})):
            sanitized = module.sanitized(text)
            self.assertNotIn(key, sanitized)
            if text != field + '=' + key: self.assertIn('retained', sanitized)
        for text in ('<error message="' + escape(direct, quote=True) + '" />',
                     '<PrivateKey>' + key + '</PrivateKey>',
                     '<setting name="' + field + '" value="' + key + '" other="retained" />'):
            sanitized = module.sanitized_xml(text)
            self.assertNotIn(key, sanitized)
            self.assertIn('[REDACTED]', sanitized)

    def test_current_managed_resource_runtime_inventory_is_closed_before_source_builds(self):
        for mode in ('wrong-managed-runtime', 'missing-managed-aspnet'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                (self.root / 'calls.jsonl').unlink(missing_ok=True)
                result = self.invoke('prepare-ci.sh', mode=mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn('highest installed Core and ASP.NET runtime 11.0.1', result.stderr)
                self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_repository_sdk_rollforward_accepts_selected_newer_patch(self):
        result = self.invoke('prepare-ci.sh', 'sdk-patch-rollforward')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('prepared', receipt['result'])
        self.assertEqual('11.0.101', receipt['tools']['dotnet'])
        self.assertEqual({'version': '11.0.100', 'rollForward': 'latestPatch'}, receipt['tools']['sdkPolicy'])
        version_call = next(call for call in self.calls() if call[0] == 'dotnet' and call[2:] == ['--version'])
        self.assertEqual(str(self.root), version_call[1])

    def test_repository_sdk_resolution_failure_stops_before_source_builds(self):
        result = self.invoke('prepare-ci.sh', 'missing-sdk')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('dotnet --version exited 145', result.stderr)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertEqual('A compatible .NET SDK was not found.\n', (self.evidence / 'dotnet-version.stderr.txt').read_text())
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_prerequisite_failures_precede_source_builds(self):
        for mode, message in [('namespace-denied', 'unshare --user'),
                              ('docker-unavailable', 'docker info'),
                              ('wrong-dapr', 'Dapr CLI 1.19.1 and initialized runtime 1.19.3 are required'),
                              ('undeclared-source', 'Missing declared direct root source prerequisite'),
                              ('copied-source', 'is not its own Git working tree')]:
            with self.subTest(mode=mode):
                self.fresh_evidence()
                (self.root / 'calls.jsonl').unlink(missing_ok=True)
                result = self.invoke('prepare-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn(message, result.stderr)
                self.assertEqual('failed', json.loads((self.evidence / 'preparation.json').read_text())['result'])
                self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def assert_no_build_or_live(self):
        calls = self.calls() if (self.root / 'calls.jsonl').exists() else []
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' or
                             any(value.endswith(('run-vectors.py', 'run-isolated.py')) for value in call)
                             for call in calls))

    def test_platform_and_python_patch_prerequisites_stop_before_commands(self):
        module = self.ci_module()
        for version, system, machine in [((3, 11, 3), 'Linux', 'x86_64'),
                                          ((3, 12, 0), 'Windows', 'x86_64'),
                                          ((3, 12, 0), 'Linux', 'aarch64')]:
            with self.subTest(version=version, system=system, machine=machine):
                self.fresh_evidence()
                with patch.dict(os.environ, self.env, clear=True), patch.object(module.sys, 'version_info', version), \
                        patch.object(module.platform, 'system', return_value=system), \
                        patch.object(module.platform, 'machine', return_value=machine), patch.object(module, 'bounded') as command:
                    evidence = module.evidence_directory(preparing=True)
                    with self.assertRaisesRegex(RuntimeError, 'Live CI requires Linux amd64 and Python 3.11.4 or later.'):
                        module.prepare(evidence)
                    command.assert_not_called()
                self.assertEqual('failed', json.loads((evidence / 'preparation.json').read_text())['result'])

    def test_compression_libraries_are_required_before_commands(self):
        module = self.ci_module()
        for missing in ('z', 'zstd'):
            with self.subTest(missing=missing):
                self.fresh_evidence()
                with patch.dict(os.environ, self.env, clear=True), \
                        patch.object(module.ctypes.util, 'find_library', side_effect=lambda name: None if name == missing else name), \
                        patch.object(module, 'bounded') as command:
                    evidence = module.evidence_directory(preparing=True)
                    with self.assertRaisesRegex(RuntimeError, 'Missing prerequisite shared library: ' + missing):
                        module.prepare(evidence)
                    command.assert_not_called()
                self.assertEqual('failed', json.loads((evidence / 'preparation.json').read_text())['result'])

    def test_dapr_cli_and_initialized_runtime_are_independently_required(self):
        result = self.invoke('prepare-ci.sh', 'wrong-dapr-cli')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Dapr CLI 1.19.1 and initialized runtime 1.19.3 are required', result.stderr)
        self.assert_no_build_or_live()
        self.fresh_evidence()
        (self.fixture_home / '.dapr/bin/daprd').unlink()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Missing initialized Dapr runtime:', result.stderr)
        self.assert_no_build_or_live()

    def test_incomplete_embedded_bundle_stops_before_builds(self):
        (Path(self.env['HEXALITH_CI_ASPIRE_QUALIFIED_BUNDLE']) / 'dcp/dcp').unlink()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Selected qualified Aspire CLI did not extract its required embedded bundle files.', result.stderr)
        self.assert_no_build_or_live()

    def test_missing_git_marker_and_symlinked_source_stop_before_builds(self):
        checkout = self.root / 'references/Hexalith.Parties'
        (checkout / '.git').unlink()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Missing declared direct root source prerequisite:', result.stderr)
        self.assert_no_build_or_live()
        (checkout / '.git').touch()
        target = self.root / 'actual-parties'
        checkout.rename(target)
        checkout.symlink_to(target, target_is_directory=True)
        self.fresh_evidence()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Missing declared direct root source prerequisite:', result.stderr)
        self.assert_no_build_or_live()

    def test_diagnostic_copy_excludes_symlinked_runs_and_files(self):
        module = self.ci_module()
        runtime = self.root / 'runtime'
        runs = runtime / 'runs'
        runs.mkdir(parents=True)
        foreign = self.root / 'foreign'
        foreign.mkdir()
        (foreign / 'command.stdout.txt').write_text('foreign diagnostic')
        (runs / 'linked-run').symlink_to(foreign, target_is_directory=True)
        local = runs / 'local'
        local.mkdir()
        (local / 'command.stdout.txt').symlink_to(foreign / 'command.stdout.txt')
        (local / 'command.stderr.txt').write_text('owned diagnostic')
        output = self.root / 'copied'
        module.copy_diagnostics(runtime, output)
        self.assertEqual(['local/command.stderr.txt'], [str(path.relative_to(output)) for path in output.rglob('*') if path.is_file()])
        self.assertEqual('owned diagnostic', (output / 'local/command.stderr.txt').read_text())
        self.assertEqual('foreign diagnostic', (foreign / 'command.stdout.txt').read_text())

    def test_diagnostic_copy_does_not_write_through_existing_destination_leaves_or_directories(self):
        module = self.ci_module()
        runtime = self.root / 'runtime'
        local = runtime / 'runs' / 'local'
        local.mkdir(parents=True)
        name = 'command.stdout.txt'
        (local / name).write_text('owned diagnostic\n')
        foreign = self.root / 'foreign'
        foreign.mkdir()
        exterior = foreign / name
        exterior.write_text('foreign diagnostic\n')
        output = self.root / 'copied'
        (output / 'local').mkdir(parents=True)
        destination = output / 'local' / name
        destination.symlink_to(exterior)

        module.copy_diagnostics(runtime, output)
        self.assertFalse(destination.is_symlink())
        self.assertEqual('owned diagnostic\n', destination.read_text())
        self.assertEqual('foreign diagnostic\n', exterior.read_text())

        destination.unlink()
        destination.parent.rmdir()
        destination.parent.symlink_to(foreign, target_is_directory=True)
        with self.assertRaises(OSError):
            module.copy_diagnostics(runtime, output)
        self.assertEqual('foreign diagnostic\n', exterior.read_text())

    def test_retained_redaction_sanitizes_text_and_xml_without_retaining_oversized_content(self):
        module = self.ci_module()
        evidence = self.root / 'diagnostics'
        evidence.mkdir()
        generation = module.LiveGeneration(evidence, 'generation')
        run = generation.staging / 'run'
        run.mkdir()
        canary = 'private-retained-fixture-canary'
        (run / 'child.stdout.txt').write_text(f'prefix {canary} suffix\n')
        (run / 'child.stderr.txt').write_text('x' * 128 + canary)
        (run / 'tests.xml').write_text(f'<test secret="{canary}">preserved</test>')
        (run / 'result.json').write_text('{"result": "passed"}\n')

        with patch.dict(os.environ, {'MCPCLI_LIVE_TOKEN': canary}), patch.object(module, 'COMMAND_CHANNEL_LIMIT', 128):
            module.collect_live_diagnostics(None, generation)

        run = generation.output / 'run'
        self.assertEqual('prefix [REDACTED] suffix\n', (run / 'child.stdout.txt').read_text())
        self.assertEqual(f'[Output omitted: {128 + len(canary)} bytes exceed the 128-byte limit.]\n',
                         (run / 'child.stderr.txt').read_text())
        xml = ET.fromstring((run / 'tests.xml').read_bytes())
        self.assertEqual('[REDACTED]', xml.get('secret'))
        self.assertEqual('preserved', xml.text)
        self.assertEqual('{"result": "passed"}\n', (run / 'result.json').read_text())
        self.assertEqual({'child.stdout.txt', 'child.stderr.txt', 'tests.xml', 'result.json'},
                         {path.name for path in run.iterdir()})

    def test_unsafe_retained_diagnostics_withhold_only_the_current_generation(self):
        module = self.ci_module()
        evidence = self.root / 'diagnostic-evidence'
        evidence.mkdir()
        previous = evidence / 'previous'
        previous.mkdir()
        (previous / 'tests.xml').write_text('<previous />')
        outside = self.root / 'unrelated'
        outside.mkdir()
        exterior = outside / 'tests.xml'
        exterior.write_text('<outside />')
        for boundary in (False, True):
            for kind in ('leaf-symbolic-link', 'dangling-link', 'directory-symbolic-link', 'hard-link', 'fifo', 'directory',
                         'root-symbolic-link'):
                with self.subTest(boundary=boundary, kind=kind):
                    generation = module.LiveGeneration(evidence, 'unsafe')
                    if kind == 'root-symbolic-link':
                        generation.staging.rmdir()
                        generation.staging.symlink_to(outside, target_is_directory=True)
                    else:
                        run = generation.staging / 'run'
                        run.mkdir(parents=True)
                        if kind == 'directory-symbolic-link':
                            (run / 'directory').symlink_to(outside, target_is_directory=True)
                        elif kind == 'leaf-symbolic-link':
                            (run / 'tests.xml').symlink_to(exterior)
                        elif kind == 'dangling-link':
                            (run / 'child.stderr.txt').symlink_to(outside / 'missing')
                        elif kind == 'hard-link':
                            os.link(exterior, run / 'tests.xml')
                        elif kind == 'directory':
                            (run / 'tests.xml').mkdir()
                        else:
                            os.mkfifo(run / 'child.stdout.txt')
                    with self.assertRaises((OSError, ValueError)):
                        module.collect_live_diagnostics(None, generation, boundary=boundary)
                    self.assertFalse(generation.output.exists() or generation.output.is_symlink())
                    self.assertEqual('<previous />', (previous / 'tests.xml').read_text())
                    self.assertEqual('<outside />', exterior.read_text())

    def test_retained_diagnostic_open_uses_no_follow_nonblocking_and_checks_the_descriptor(self):
        module = self.ci_module()
        directory = self.root / 'read-diagnostics'
        directory.mkdir()
        name = 'child.stdout.txt'
        os.mkfifo(directory / name)
        native_open = os.open

        def verify_flags(leaf, flags, *, dir_fd):
            self.assertEqual(name, leaf)
            self.assertEqual(descriptor, dir_fd)
            self.assertEqual(os.O_NOFOLLOW | os.O_NONBLOCK, flags & (os.O_NOFOLLOW | os.O_NONBLOCK))
            return native_open(leaf, flags, dir_fd=dir_fd)

        with module.diagnostic_directory(directory) as descriptor, \
                patch.object(module.os, 'open', side_effect=verify_flags) as opening, \
                self.assertRaisesRegex(ValueError, 'regular file with one link'):
            module.read_diagnostic(descriptor, name)
        opening.assert_called_once()

    def test_retained_diagnostic_read_rejects_regular_file_with_multiple_links(self):
        module = self.ci_module()
        directory = self.root / 'read-diagnostics'
        directory.mkdir()
        original = self.root / 'unrelated.txt'
        original.write_text('leave unchanged\n')
        leaf = directory / 'child.stdout.txt'
        os.link(original, leaf)
        with module.diagnostic_directory(directory) as descriptor, \
                self.assertRaisesRegex(ValueError, 'regular file with one link'):
            module.read_diagnostic(descriptor, leaf.name)
        self.assertEqual('leave unchanged\n', original.read_text())

    def test_missing_created_generation_refuses_success_in_both_full_run_modes(self):
        module = self.ci_module()
        runtime = self.root / 'runtime'
        runtime.mkdir()
        prepared = {'runId': 'prepared', 'source_sha': 'source'}
        boundary = {'boundaryRunId': 'boundary', 'cases': {'boundary': {'receipt': 'receipt'}}}

        def finish_without_generation(*, generation, **_):
            generation.rmdir()

        for entry in (module.run, module.run_remaining):
            with self.subTest(entry=entry.__name__):
                evidence = self.root / entry.__name__
                evidence.mkdir()
                with (patch.object(module, 'load_prepared_context', return_value=(prepared, runtime, Path(sys.executable), {},
                                                                                 'owner', 'preparation-hash')),
                      patch.object(module, 'verify_boundary_receipt', return_value=(boundary, 'boundary-hash', [])),
                      patch.object(module, 'require_fresh_boundary_runtime'),
                      patch.object(module, 'execute_independent_cases'),
                      patch.object(module, 'execute_vectors_and_post_cases', side_effect=finish_without_generation),
                      patch.object(module, 'require_prepared_provenance') as provenance,
                      patch.object(module, 'require_preparation_digest'),
                      patch.object(module, 'require_prepared_source'),
                      self.assertRaises(FileNotFoundError)):
                    entry(evidence)
                provenance.assert_not_called()
                report = json.loads((evidence / 'ci-live.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertIn('FileNotFoundError', report['error'])

    def test_raw_generation_stays_outside_upload_when_redaction_and_cleanup_fail(self):
        module = self.ci_module()
        canary = 'private-live-generation-canary'
        prepared = {'runId': 'prepared', 'source_sha': 'source'}
        runtime = self.root / 'runtime'
        runtime.mkdir()
        boundary = {'boundaryRunId': 'boundary', 'cases': {'boundary': {'receipt': 'receipt'}}}
        for entry in (module.run, module.run_boundary, module.run_remaining):
            with self.subTest(entry=entry.__name__):
                # Even a custom evidence root nested under the default upload cannot put raw files there.
                upload = self.root / 'TestResults/live-ci'
                evidence = upload / entry.__name__
                evidence.mkdir(parents=True)
                prior = evidence / 'earlier-generation'
                prior.mkdir()
                (prior / 'kept.txt').write_text('previous generation\n')
                raw_artifacts = []

                def fail_child(*_, generation, **_kwargs):
                    artifact = generation / 'child.stdout.txt'
                    artifact.write_text(canary)
                    raw_artifacts.append(artifact)
                    self.assertFalse(artifact.is_relative_to(upload))
                    self.assertEqual(0o700, generation.parent.stat().st_mode & 0o777)
                    raise RuntimeError('primary live failure')

                with (patch.dict(os.environ, {'MCPCLI_LIVE_TOKEN': canary}),
                      patch.object(module, 'load_prepared_context', return_value=(prepared, runtime, Path(sys.executable), {},
                                                                                 'owner', 'preparation-hash')),
                      patch.object(module, 'verify_boundary_receipt', return_value=(boundary, 'boundary-hash', [])),
                      patch.object(module, 'require_fresh_boundary_runtime'),
                      patch.object(module, 'execute_independent_cases', side_effect=fail_child),
                      patch.object(module, 'execute_vectors_and_post_cases', side_effect=fail_child),
                      patch.object(module, 'redact_generation', side_effect=PermissionError('redaction failed')) as redact,
                      patch.object(module.LiveGeneration, 'discard', side_effect=PermissionError('cleanup failed')) as discard,
                      self.assertRaisesRegex(RuntimeError, 'primary live failure')):
                    entry(evidence)

                self.assertEqual(2 if entry is module.run_boundary else 1, redact.call_count)
                discard.assert_called_once()
                self.assertEqual(1, len(raw_artifacts))
                self.assertEqual(canary, raw_artifacts[0].read_text())
                self.assertEqual('previous generation\n', (prior / 'kept.txt').read_text())
                report = json.loads((evidence / 'ci-live.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertEqual('RuntimeError: primary live failure', report['error'])
                self.assertIn('redaction failed', report['diagnosticsError'])
                self.assertIn('Unable to remove private live diagnostics: PermissionError: cleanup failed', report['diagnosticsError'])
                self.assertFalse(Path(report['output']).exists())
                self.assertFalse((evidence / module.BOUNDARY_RECEIPT_FILE).exists())
                self.assertFalse(any(canary in path.read_text() for path in upload.rglob('*') if path.is_file()))

    def test_live_generation_refuses_replaced_private_or_staging_directory(self):
        module = self.ci_module()
        evidence = self.root / 'diagnostic-evidence'
        evidence.mkdir()
        for gate in ('redact', 'publish', 'discard'):
            for replace in ('private', 'staging'):
                with self.subTest(gate=gate, replace=replace):
                    generation = module.LiveGeneration(evidence, 'generation')
                    path = getattr(generation, replace)
                    path.rename(path.with_suffix('.original'))
                    path.mkdir()
                    foreign = path / 'child.stdout.txt'
                    foreign.write_text('leave replacement untouched\n')
                    with self.assertRaisesRegex(ValueError, 'staging directory changed'):
                        getattr(generation, gate)()
                    self.assertFalse(generation.output.exists())
                    self.assertEqual('leave replacement untouched\n', foreign.read_text())

    def test_live_generation_publication_never_replaces_or_copies_on_failure(self):
        module = self.ci_module()
        evidence = self.root / 'diagnostic-evidence'
        evidence.mkdir()
        generation = module.LiveGeneration(evidence, 'generation')
        (generation.staging / 'child.stdout.txt').write_text('sanitized output\n')
        generation.output.mkdir()
        destination = generation.output.stat()
        with self.assertRaises(FileExistsError):
            generation.publish()
        self.assertTrue(os.path.samestat(destination, generation.output.stat()))
        self.assertEqual([], list(generation.output.iterdir()))
        generation.output.rmdir()
        with (patch.object(module.ctypes, 'CDLL') as libc, patch.object(module.ctypes, 'get_errno', return_value=errno.EXDEV),
              self.assertRaises(OSError) as move):
            libc.return_value.renameat2.return_value = -1
            generation.publish()
        self.assertEqual(errno.EXDEV, move.exception.errno)
        self.assertFalse(generation.output.exists())
        self.assertEqual('sanitized output\n', (generation.staging / 'child.stdout.txt').read_text())
        generation.discard()

    def test_live_generation_refuses_replaced_evidence_and_symlinked_ancestor(self):
        module = self.ci_module()
        evidence = self.root / 'diagnostic-evidence'
        evidence.mkdir()
        generation = module.LiveGeneration(evidence, 'generation')
        evidence.rename(evidence.with_suffix('.original'))
        evidence.mkdir()
        (evidence / 'previous.txt').write_text('leave unchanged\n')
        with self.assertRaisesRegex(ValueError, 'evidence directory changed'):
            generation.publish()
        self.assertEqual(['previous.txt'], [path.name for path in evidence.iterdir()])
        self.assertTrue(generation.staging.is_dir())
        generation.discard()

        upload = self.root / module.DEFAULT_EVIDENCE_PATH
        nested_evidence = upload / 'custom/evidence'
        nested_evidence.mkdir(parents=True)
        alias = self.root / 'alias'
        alias.symlink_to(upload, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'must not traverse symbolic links'):
            module.LiveGeneration(alias / 'custom/evidence', 'generation')
        self.assertEqual([nested_evidence], list((upload / 'custom').iterdir()))

    def test_live_generation_init_failure_cleans_private_workspace_and_keeps_cancellation(self):
        module = self.ci_module()
        evidence = self.root / 'diagnostic-evidence'
        evidence.mkdir()
        native_mkdir = os.mkdir
        interrupted = KeyboardInterrupt('generation setup canceled')

        def cancel_after_mkdir(path, mode=0o777, *, dir_fd=None):
            native_mkdir(path, mode, dir_fd=dir_fd)
            if path == 'generation':
                raise interrupted

        with (patch.object(module.os, 'mkdir', side_effect=cancel_after_mkdir),
              self.assertRaises(KeyboardInterrupt) as raised):
            module.LiveGeneration(evidence, 'generation')
        self.assertIs(interrupted, raised.exception)
        self.assertEqual([], list(evidence.parent.glob('.mcpcli-live-stage-*')))

    def test_live_generation_early_destination_collision_does_not_launch_children(self):
        module = self.ci_module()
        evidence = self.root / 'diagnostic-evidence'
        evidence.mkdir()
        runtime = self.root / 'runtime'
        runtime.mkdir()
        run_id = module.uuid.uuid4()
        destination = evidence / run_id.hex
        destination.symlink_to(self.root / 'missing', target_is_directory=True)
        prepared = {'runId': 'prepared', 'source_sha': 'source'}
        with (patch.object(module.uuid, 'uuid4', return_value=run_id),
              patch.object(module, 'load_prepared_context', return_value=(prepared, runtime, Path(sys.executable), {},
                                                                         'owner', 'preparation-hash')),
              patch.object(module, 'execute_independent_cases') as boundary,
              patch.object(module, 'execute_vectors_and_post_cases') as vectors,
              self.assertRaises(FileExistsError)):
            module.run(evidence)
        boundary.assert_not_called()
        vectors.assert_not_called()
        self.assertTrue(destination.is_symlink())
        report = json.loads((evidence / 'ci-live.json').read_text())
        self.assertEqual('failed', report['result'])
        self.assertNotIn('output', report)
        self.assertEqual([], list(evidence.parent.glob('.mcpcli-live-stage-*')))

    def test_live_generation_cleanup_reports_secondary_failures_without_replacing_phase_control(self):
        module = self.ci_module()
        prepared = {'runId': 'prepared', 'source_sha': 'source'}
        runtime = self.root / 'runtime'
        runtime.mkdir()
        boundary = {'boundaryRunId': 'boundary', 'cases': {'boundary': {'receipt': 'receipt'}}}
        for entry in (module.run, module.run_boundary, module.run_remaining):
            for redaction_fails in (False, True):
                with self.subTest(entry=entry.__name__, redaction_fails=redaction_fails):
                    evidence = self.root / f'{entry.__name__}-{redaction_fails}'
                    evidence.mkdir()
                    primary = KeyboardInterrupt('first phase cancellation') if redaction_fails else SystemExit(143)
                    cleanup = SystemExit(137) if redaction_fails else PermissionError('private cleanup failed')
                    redaction = ([PermissionError('private redaction failed'), PermissionError('retry failed')]
                                 if redaction_fails else None)
                    with (patch.object(module, 'load_prepared_context', return_value=(prepared, runtime, Path(sys.executable), {},
                                                                                     'owner', 'preparation-hash')),
                          patch.object(module, 'verify_boundary_receipt', return_value=(boundary, 'boundary-hash', [])),
                          patch.object(module, 'require_fresh_boundary_runtime'),
                          patch.object(module, 'execute_independent_cases', side_effect=primary),
                          patch.object(module, 'execute_vectors_and_post_cases', side_effect=primary),
                          patch.object(module, 'redact_generation', wraps=module.redact_generation, side_effect=redaction),
                          patch.object(module.LiveGeneration, 'discard', side_effect=cleanup),
                          self.assertRaises(type(primary)) as raised):
                        entry(evidence)
                    self.assertIs(primary, raised.exception)
                    report = json.loads((evidence / 'ci-live.json').read_text())
                    self.assertEqual('failed', report['result'])
                    self.assertIn(type(primary).__name__, report['error'])
                    self.assertIn(str(cleanup), report['diagnosticsError'])
                    if redaction_fails:
                        self.assertIn('private redaction failed', report['diagnosticsError'])
                    self.assertEqual(not redaction_fails, Path(report['output']).is_dir())

    def test_live_generation_secondary_control_note_is_safe_before_exception_rendering(self):
        module = self.ci_module()
        canary = 'private-discard-exception-canary'
        primary = KeyboardInterrupt('first phase cancellation')
        with patch.dict(os.environ, {'MCPCLI_LIVE_TOKEN': canary}):
            self.assertFalse(module.report_live_diagnostics_failure({'result': 'failed'}, PermissionError(canary), primary))
        self.assertEqual(['Additional live diagnostics failure: PermissionError: [REDACTED]'], primary.__notes__)

    def test_setup_failure_before_generation_creation_keeps_its_original_diagnostic(self):
        module = self.ci_module()
        for entry in (module.run, module.run_boundary, module.run_remaining):
            with self.subTest(entry=entry.__name__):
                evidence = self.root / entry.__name__
                evidence.mkdir()
                primary = ValueError('synthetic preparation failure')
                with (patch.object(module, 'load_prepared_context', side_effect=primary),
                      patch.object(module, 'redact_generation') as redact,
                      self.assertRaises(ValueError) as raised):
                    entry(evidence)
                self.assertIs(primary, raised.exception)
                redact.assert_not_called()
                report = json.loads((evidence / 'ci-live.json').read_text())
                self.assertEqual('failed', report['result'])
                self.assertEqual(f'ValueError: {primary}', report['error'])
                self.assertNotIn('diagnosticsError', report)
                self.assertFalse((evidence / report['runId']).exists())

    def test_withholding_cancellation_respects_redaction_control_exception_order(self):
        module = self.ci_module()
        evidence = self.root / 'unsafe'
        evidence.mkdir()
        for boundary in (False, True):
            for first in (KeyboardInterrupt('first control failure'), PermissionError('first ordinary failure')):
                with self.subTest(boundary=boundary, first=type(first).__name__):
                    generation = module.LiveGeneration(evidence, 'test')
                    withholding = SystemExit(143)
                    expected = withholding if isinstance(first, Exception) else first
                    with (patch.object(module, 'redact_generation', side_effect=[first, ValueError('ordinary retry failure')]),
                          patch.object(generation, 'discard', side_effect=withholding),
                          self.assertRaises(type(expected)) as raised):
                        module.collect_live_diagnostics(None, generation, boundary=boundary)
                    self.assertIs(expected, raised.exception)
                    self.assertIn('Additional diagnostics failure:', '\n'.join(raised.exception.__notes__))

    def test_hosted_product_probe_requires_prepared_namespaces_without_reconfiguring_host(self):
        self.env.update(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted')
        result = self.invoke('prepare-ci.sh', 'namespace-needs-setup')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('unshare --user', result.stderr)
        self.assert_no_build_or_live()
        self.assertFalse(any(call[0] == 'sudo' for call in self.calls()))
        self.assertFalse((self.root / 'namespace-enabled').exists())

    def test_prepared_hosted_namespaces_are_rechecked_before_private_source_builds(self):
        self.env.update(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted')
        (self.root / 'namespace-enabled').touch()
        self.prepare_result = self.prepare()
        calls = self.calls()
        probes = [index for index, call in enumerate(calls) if call[0] == 'unshare']
        build = next(index for index, call in enumerate(calls) if call[0] == 'dotnet' and call[2] == 'build')
        self.assertEqual(1, len(probes))
        self.assertLess(probes[0], build)
        self.assertFalse(any(call[0] == 'sudo' for call in calls))

    def test_self_hosted_namespace_failure_never_changes_host_configuration(self):
        self.env.update(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='self-hosted')
        result = self.invoke('prepare-ci.sh', 'namespace-denied')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('unshare --user', result.stderr)
        self.assertFalse(any(call[0] == 'sudo' for call in self.calls()))

    def test_missing_source_is_named_before_build(self):
        source = self.root / 'references/Hexalith.Parties/src/Hexalith.Parties/Hexalith.Parties.csproj'
        source.unlink()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn(str(source), result.stderr)
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_missing_tool_is_named_before_build(self):
        for tool in ('python3', 'bash', 'curl', 'dirname'):
            (self.bin / tool).unlink(missing_ok=True)
            (self.bin / tool).symlink_to(shutil.which(tool))
        self.env['PATH'] = str(self.bin)
        (self.bin / 'ip').unlink()
        result = self.invoke('prepare-ci.sh', real_subprocess=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Missing prerequisite: ip', result.stderr)

    def test_missing_shared_bundle_is_named_and_never_reinstalled_by_product_preparation(self):
        dashboard = self.fixture_home / '.aspire/bundle/dashboard/Aspire.Dashboard'
        dashboard.unlink()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Qualified Aspire bundle mismatch: dashboard/Aspire.Dashboard', result.stderr)
        self.assertFalse(dashboard.exists())
        self.assertFalse(any(call[0] == 'aspire' and call[2] == 'setup' for call in self.calls()))
        self.assert_no_build_or_live()

    def test_source_failure_and_timeout_never_prepare_or_execute_live(self):
        for mode, code in [('build-failure', 23), ('build-timeout', 124)]:
            with self.subTest(mode=mode):
                self.fresh_evidence()
                (self.root / 'calls.jsonl').unlink(missing_ok=True)
                result = self.invoke('prepare-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn(f'exited {code}', result.stderr)
                self.assertIn('dotnet build ', result.stderr)
                self.assertFalse(any('run-vectors.py' in str(call) or 'bootstrap-runtime.py' in str(call) for call in self.calls()))

    def test_stdout_only_source_failure_names_both_retained_output_paths(self):
        result = self.invoke('prepare-ci.sh', 'build-stdout-failure')
        self.assertEqual(1, result.returncode)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        overlay = Path(receipt['privateDirectory']) / 'source-runtime-packages.props'
        provenance = self.root / 'references/Hexalith.Builds/Props/ContainerProvenance.targets'
        command = ('dotnet build src/Hexalith.Tenants/Hexalith.Tenants.csproj --no-restore --configuration Release '
                   '-warnaserror -m:1 -p:NuGetAudit=true -p:NuGetAuditMode=all -p:NuGetAuditLevel=low '
                   '-p:TreatWarningsAsErrors=true -p:WarningsNotAsErrors= -p:UseHexalithProjectReferences=false -p:UseNuGetDeps=true '
                   '-p:HexalithEventStoreFromSource=false -p:HexalithEventStoreVersion=7.6.0 '
                   '-p:HexalithMcpCliVersion=6.0.3 '
                   f'-p:HexalithBuildPackageVersions1={overlay} '
                   f'-p:Hexalith1BuildPackageProps={overlay} '
                   f'-p:Hexalith2BuildPackageProps={overlay} '
                   f'-p:Hexalith3BuildPackageProps={overlay} '
                   f'-p:HexalithContainerProvenanceTargets={provenance}')
        stdout = self.evidence / 'Hexalith.Tenants-build.stdout.txt'
        stderr = self.evidence / 'Hexalith.Tenants-build.stderr.txt'
        error = f'{command} exited 23; stdout: {stdout}; stderr: {stderr}'
        self.assertEqual(f'Live CI failed: RuntimeError: {error}\n', result.stderr)
        self.assertIn('Running (300s): ' + command, result.stdout)
        self.assertEqual('named source build failure\n', stdout.read_text())
        self.assertEqual('', stderr.read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertEqual('RuntimeError: ' + error, receipt['error'])
        self.assertEqual({'result': 'not-run', 'fullLiveAccepted': False},
                         json.loads((self.evidence / 'ci-live.json').read_text()))
        self.assertFalse(any(any(value.endswith(('bootstrap-runtime.py', 'run-vectors.py', 'run-isolated.py'))
                                 for value in call) for call in self.calls()))

    def test_complete_lane_and_smoke_acceptance_retains_only_sanitized_diagnostics(self):
        prepared = self.prepare()
        result = self.invoke('run-ci.sh')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertIs(True, receipt['fullLiveAccepted'])
        self.assertEqual(21, receipt['vectors']['count'])
        self.assertEqual('passed', receipt['projects-qualification']['result'])
        self.assertEqual('passed', receipt['smoke']['result'])
        self.assertEqual('passed', receipt['boundary']['result'])
        files = list(Path(receipt['output']).rglob('*'))
        self.assertEqual(24, len([file for file in files if file.name == 'result.json']))
        self.assertFalse(any(file.name in ('issuer.key', 'dump.rdb') for file in files))
        content = ''.join(file.read_text() for file in files if file.is_file())
        secrets = ['fixture credential', 'fixture-secret-token', 'eyJfixture.payload.signature',
                   *(self.root / 'generated-signing-keys.txt').read_text().splitlines()]
        for secret in secrets:
            self.assertNotIn(secret, content)
        deadlines = [call[4] for call in self.calls() if call[0] == 'timeout' and any(value.endswith(('run-vectors.py', 'run-isolated.py')) for value in call)]
        self.assertEqual(['960', '10320', '960', '960'], deadlines)
        vector_process = json.loads((Path(receipt['output']) / 'vectors-process.command.json').read_text())
        self.assertEqual(['--max-workers', '1', '--output'], vector_process['command'][-4:-1])
        raw_output = Path(vector_process['command'][-1])
        self.assertFalse(raw_output.is_relative_to(self.evidence))
        self.assertFalse(raw_output.parent.parent.exists())
        self.assertEqual(str(Path(receipt['output']) / 'vectors/live-lane.json'), receipt['vectors']['receipt'])
        self.assertIn(['timeout', str(self.root), '--signal=TERM', '--kill-after=30s', '13800',
                       'python3', 'tools/live-topology/ci.py', 'run'], self.calls())
        self.assertFalse(Path(prepared['privateDirectory']).exists())
        self.assertFalse(Path(prepared['runtime']).exists())
        self.fresh_evidence()
        failed_preparation = self.invoke('prepare-ci.sh', 'wrong-dapr')
        self.assertNotEqual(0, failed_preparation.returncode)
        self.assertIn('Dapr CLI 1.19.1 and initialized runtime 1.19.3 are required', failed_preparation.stderr)
        self.assertIs(False, json.loads((self.evidence / 'ci-live.json').read_text())['fullLiveAccepted'])

    def test_boundary_skip_or_wrong_case_cannot_grant_live_acceptance(self):
        self.prepare()
        for mode in ('skipped-boundary', 'wrong-boundary-case'):
            with self.subTest(mode=mode):
                # One prepared input can be reused only with a fresh empty execution runtime.
                if mode != 'skipped-boundary':
                    self.fresh_evidence()
                    self.prepare()
                result = self.invoke('run-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertFalse(receipt['fullLiveAccepted'])
                self.assertNotIn('smoke', receipt)
                self.assertEqual('not-run', receipt['vectors']['result'])
                self.assertFalse(any(any(value.endswith('run-vectors.py') for value in call) for call in self.calls()))
                self.assertEqual('failed', receipt['boundary']['result'])
                self.assertIn('SharedHeadBoundaryTests.SharedHeadsPreserveAuthorizationAndDeactivationSafety', result.stderr)

    def test_projects_qualification_skip_or_wrong_case_cannot_grant_live_acceptance(self):
        for phase in ('standalone', 'remaining'):
            for mode in ('skipped-projects-qualification', 'wrong-projects-qualification-case'):
                with self.subTest(phase=phase, mode=mode):
                    self.fresh_evidence()
                    self.prepare()
                    if phase == 'remaining':
                        boundary = self.invoke_ci('run-boundary')
                        self.assertEqual(0, boundary.returncode, boundary.stdout + boundary.stderr)
                        result = self.invoke_ci('run-remaining', mode)
                    else:
                        result = self.invoke('run-ci.sh', mode)
                    self.assertNotEqual(0, result.returncode)
                    receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                    self.assertFalse(receipt['fullLiveAccepted'])
                    self.assertEqual('passed', receipt['boundary']['result'])
                    self.assertEqual('passed', receipt['vectors']['result'])
                    self.assertEqual('failed', receipt['projects-qualification']['result'])
                    self.assertEqual('passed', receipt['smoke']['result'])
                    self.assertIn('ProjectsReadQualificationTests.QualifiesPopulatedReadsAndAccessDenial', result.stderr)

    def test_post_vector_unexpected_error_after_vector_failure_names_missing_cases(self):
        for phase in ('standalone', 'remaining'):
            with self.subTest(phase=phase):
                self.fresh_evidence()
                self.prepare()
                if phase == 'remaining':
                    boundary = self.invoke_ci('run-boundary')
                    self.assertEqual(0, boundary.returncode, boundary.stdout + boundary.stderr)
                module = self.ci_module()
                original_execute = module.execute_independent_cases

                def fail_before_post_cases(cases, **kwargs):
                    if cases == module.POST_VECTOR_CASES:
                        raise RuntimeError('post-vector harness fault')
                    return original_execute(cases, **kwargs)

                self.env['FIXTURE_MODE'] = 'failed-vectors'
                with patch.dict(os.environ, self.env, clear=True), \
                        patch.object(module, 'execute_independent_cases', side_effect=fail_before_post_cases):
                    with self.assertRaisesRegex(RuntimeError, r'independent projects-qualification, smoke failed: post-vector harness fault'):
                        if phase == 'remaining':
                            module.run_remaining(self.evidence)
                        else:
                            module.run(self.evidence)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertEqual('failed', receipt['result'])
                self.assertIs(False, receipt['fullLiveAccepted'])
                self.assertIn('independent projects-qualification, smoke failed: post-vector harness fault', receipt['error'])

    def test_independent_cases_cannot_share_one_runtime_receipt(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'reused-independent-receipt')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Independent cases reused an isolated runtime receipt.', result.stderr)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('passed', receipt['boundary']['result'])
        self.assertEqual('passed', receipt['vectors']['result'])
        self.assertEqual('failed', receipt['smoke']['result'])
        self.assertIn('Independent cases reused an isolated runtime receipt.', receipt['smoke']['error'])
        self.assertIs(False, receipt['fullLiveAccepted'])

    def test_vector_and_runtime_counts_follow_inventory_growth(self):
        extra = self.root / 'tools/conformance-vectors/v1/current/modules/additional.vector.json'
        extra.write_text(json.dumps({'operation': 'fixture.additional'}))
        (self.tools / 'plans-current/fixture.additional.json').write_text('{}')
        self.prepare()
        result = self.invoke('run-ci.sh')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual(22, receipt['vectors']['count'])
        self.assertEqual('passed', receipt['boundary']['result'])
        self.assertEqual('passed', receipt['projects-qualification']['result'])
        self.assertEqual(25, len(list((Path(receipt['output']) / 'runtime-diagnostics').glob('*/result.json'))))

    def test_inventory_growth_after_preparation_refuses_before_any_live_child(self):
        self.prepare()
        extra = self.root / 'tools/conformance-vectors/v1/current/modules/additional.vector.json'
        extra.write_text(json.dumps({'operation': 'fixture.additional'}))
        (self.tools / 'plans-current/fixture.additional.json').write_text('{}')
        preparation_bytes = (self.evidence / 'preparation.json').read_bytes()
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Prepared Integration test discovery or binary changed after preparation', result.stderr)
        report = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('failed', report['result'])
        self.assertIs(False, report['fullLiveAccepted'])
        self.assertNotIn('vectors', report)
        self.assertEqual(preparation_bytes, (self.evidence / 'preparation.json').read_bytes())
        self.assertFalse(any(any(value.endswith(('run-vectors.py', 'run-isolated.py')) for value in call) for call in self.calls()))

    def test_approved_vector_without_a_plan_is_loopback_only_and_not_expected_live(self):
        self.prepare()
        extra = self.root / 'tools/conformance-vectors/v1/current/modules/additional.vector.json'
        extra.write_text(json.dumps({'operation': 'fixture.loopback-only'}))
        result = self.invoke('run-ci.sh')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual(21, receipt['vectors']['count'])
        self.assertEqual(24, len(list((Path(receipt['output']) / 'runtime-diagnostics').glob('*/result.json'))))

    def test_early_independent_rebuild_drift_is_refused_before_any_vector(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'tamper-after-boundary')
        self.assertNotEqual(0, result.returncode)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('passed', receipt['boundary']['result'])
        self.assertEqual('not-run', receipt['vectors']['result'])
        self.assertFalse(receipt['fullLiveAccepted'])
        self.assertIn('Deployed EventStore binary differs from its archive', result.stderr)
        self.assertFalse(any(any(value.endswith('run-vectors.py') for value in call) for call in self.calls()))

    def test_tenant_output_rebuild_drift_is_refused_before_any_vector(self):
        tenant = self.root / 'references/Hexalith.Tenants/src/Hexalith.Tenants/bin/Release/net11.0/Hexalith.Tenants.dll'
        tenant.write_bytes(b'prepared-tenant-host')
        self.prepare()
        result = self.invoke('run-ci.sh', 'tamper-tenant-after-boundary')
        self.assertNotEqual(0, result.returncode)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('passed', receipt['boundary']['result'])
        self.assertEqual('not-run', receipt['vectors']['result'])
        self.assertFalse(receipt['fullLiveAccepted'])
        self.assertIn('separately built source fixture bytes changed after preparation', result.stderr)
        self.assertFalse(any(any(value.endswith('run-vectors.py') for value in call) for call in self.calls()))

    def test_vector_nonacceptance_and_nonzero_exits_still_run_smoke(self):
        for mode in ('partial-vectors', 'skipped-vector', 'incomplete-vectors', 'failed-vectors', 'missing-vectors', 'malformed-vectors', 'vector-exit', 'vector-timeout',
                     'duplicate-isolation', 'aliased-isolation', 'stale-isolation'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                result = self.invoke('run-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertIs(False, receipt['fullLiveAccepted'])
                self.assertEqual('passed', receipt['smoke']['result'])
                expected = {'missing-vectors': 'live-lane.json', 'malformed-vectors': 'Expecting property name enclosed in double quotes',
                            'vector-exit': 'exited 19', 'failed-vectors': 'exited 1',
                            'vector-timeout': 'exited 124', 'stale-isolation': 'Isolated receipt is outside the prepared runtime.',
                            'duplicate-isolation': 'Vectors reused an isolated runtime directory.',
                            'aliased-isolation': 'Vectors reused an isolated runtime directory.'}
                self.assertIn(expected.get(mode, 'Complete current passing evidence for every approved live vector is required'), result.stderr)
                if mode == 'failed-vectors':
                    self.assertIn('failed Operations: sample.operation-00', result.stderr)
                    self.assertEqual([{'operation': 'sample.operation-00', 'result': 'failed',
                                       'error': 'phase observe-party: gateway_error 500'}], receipt['vectors']['failures'])

    def test_each_vector_acceptance_field_is_independently_required(self):
        for mode in ('wrong-coverage', 'wrong-lane-result', 'wrong-passed-count', 'wrong-failed-count',
                     'wrong-outcome-operation', 'wrong-outcome-exit', 'extra-approved-vector', 'duplicate-approved-operation'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                modules = self.root / 'tools/conformance-vectors/v1/current/modules'
                extra = modules / 'extra.vector.json'
                if mode == 'extra-approved-vector':
                    extra.write_text(json.dumps({'operation': 'sample.operation-00'}))
                original = (modules / '0.vector.json').read_text()
                if mode == 'duplicate-approved-operation':
                    (modules / '0.vector.json').write_text((modules / '1.vector.json').read_text())
                if mode in ('extra-approved-vector', 'duplicate-approved-operation'):
                    prior_generation = self.evidence / 'prior-generation'
                    prior_generation.mkdir()
                    (prior_generation / 'prior.json').write_text('{"retained":true}\n')
                    (self.evidence / 'ci-live.json').write_text(json.dumps(
                        {'result': 'failed', 'fullLiveAccepted': False, 'output': str(prior_generation)}))
                try:
                    before_calls = len(self.calls())
                    preparation_bytes = (self.evidence / 'preparation.json').read_bytes()
                    prior = json.loads((self.evidence / 'ci-live.json').read_text())
                    prior_generation = Path(prior['output']) if prior.get('output') else None
                    old_receipts = {path: path.read_bytes() for path in prior_generation.rglob('*') if path.is_file()} if prior_generation else {}
                    result = self.invoke('run-ci.sh', mode)
                    self.assertNotEqual(0, result.returncode)
                    if mode in ('extra-approved-vector', 'duplicate-approved-operation'):
                        self.assertIn('Live discovery requires unique approved vectors with companion plans', result.stderr)
                        self.assertFalse(any(any(value.endswith(('run-vectors.py', 'run-isolated.py')) for value in call)
                                             for call in self.calls()[before_calls:]))
                        report = json.loads((self.evidence / 'ci-live.json').read_text())
                        self.assertEqual('failed', report['result'])
                        self.assertIs(False, report['fullLiveAccepted'])
                        self.assertNotIn('vectors', report)
                        self.assertEqual(preparation_bytes, (self.evidence / 'preparation.json').read_bytes())
                        self.assertEqual(old_receipts, {path: path.read_bytes() for path in old_receipts})
                    else:
                        self.assertIn('Complete current passing evidence for every approved live vector is required', result.stderr)
                        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                        self.assertIs(False, receipt['fullLiveAccepted'])
                        self.assertEqual('passed', receipt['smoke']['result'])
                finally:
                    extra.unlink(missing_ok=True)
                    (modules / '0.vector.json').write_text(original)

    def test_lane_level_errors_are_named_and_only_failed_operations_are_failures(self):
        for mode in ('lane-preflight', 'lane-admission', 'lane-coverage', 'lane-runtime'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                result = self.invoke('run-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                message = 'named ' + mode + ' prerequisite failure'
                self.assertIn(message, result.stderr)
                self.assertIn(' exited 1; stdout: ', result.stderr)
                self.assertIn('vectors-process.stdout.txt', result.stderr)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertEqual(message, receipt['vectors']['laneError'])
                self.assertIn(message, receipt['vectors']['error'])
                lane_receipt = 'lane receipt: ' + str(Path(receipt['output']) / 'vectors/live-lane.json')
                self.assertIn(lane_receipt, result.stderr)
                self.assertIn(lane_receipt, receipt['vectors']['error'])
                self.assertIs(False, receipt['fullLiveAccepted'])
                self.assertEqual('passed', receipt['smoke']['result'])
                self.assertEqual([], receipt['vectors']['failures'])
                self.assertNotIn('failed Operations:', result.stderr)

    def test_aggregate_deadline_names_interrupted_operation_from_pending_lane(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'lane-timeout')
        self.assertNotEqual(0, result.returncode)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertIs(False, receipt['fullLiveAccepted'])
        self.assertEqual('passed', receipt['smoke']['result'])
        self.assertIsNone(receipt['vectors']['laneError'])
        self.assertEqual([{'operation': 'sample.operation-00', 'result': 'failed',
                           'error': 'phase observe: assertion mismatch'}], receipt['vectors']['failures'])
        self.assertEqual([{'operation': 'sample.operation-01', 'result': 'running', 'error': None}],
                         receipt['vectors']['interrupted'])
        for message in ('exited 124', 'failed Operations: sample.operation-00;',
                        'interrupted Operations: sample.operation-01;', 'vectors-process.stdout.txt'):
            self.assertIn(message, result.stderr)
            self.assertIn(message, receipt['vectors']['error'])
        self.assertNotIn('sample.operation-02', result.stderr)

    def test_smoke_requires_exactly_one_runtime_receipt(self):
        for mode in ('missing-smoke-receipt', 'duplicate-smoke-receipt'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                result = self.invoke('run-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIn('Independent smoke omitted its isolated runtime receipt.', result.stderr)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertEqual('passed', receipt['vectors']['result'])
                self.assertIs(False, receipt['fullLiveAccepted'])

    def test_smoke_skips_missing_receipts_nonzero_and_cleanup_fail_closed(self):
        for mode in ('skipped-smoke', 'missing-smoke', 'smoke-exit', 'missing-cleanup', 'wrong-smoke-case', 'skipped-smoke-count', 'empty-smoke',
                     'smoke-assembly-error', 'wrong-smoke-type'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                result = self.invoke('run-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                self.assertIs(False, json.loads((self.evidence / 'ci-live.json').read_text())['fullLiveAccepted'])
                expected = {'missing-smoke': 'tests.xml', 'smoke-exit': 'exited 17',
                            'missing-cleanup': 'Private runtime did not prove prerequisites, private namespaces and owned cleanup.'}
                self.assertIn(expected.get(mode, 'Independent case must contain exactly one passing, unskipped Hexalith.McpCli.Integration.Tests.GatewaySmokeTests.AuthenticatedQueryReturnsSuccessfulDocument.'), result.stderr)

    def test_smoke_cleanup_proof_is_required_after_all_vectors_pass(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'smoke-missing-cleanup')
        self.assertNotEqual(0, result.returncode)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('passed', receipt['vectors']['result'])
        self.assertIs(False, receipt['fullLiveAccepted'])
        self.assertIn('Private runtime did not prove prerequisites, private namespaces and owned cleanup.', receipt['error'])
        self.assertIn('Private runtime did not prove prerequisites', result.stderr)

    def test_child_handoffs_refuse_linked_runtime_receipts_without_resolving_the_leaf(self):
        for mode, phase, case in (
                ('linked-independent-receipt', 'run-boundary', 'boundary'),
                ('linked-vector-receipt', 'run', 'vectors')):
            with self.subTest(case=case):
                self.fresh_evidence()
                prepared = self.prepare()
                result = self.invoke_ci(phase, mode)
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertIn('Too many levels of symbolic links', result.stderr)
                report = json.loads((self.evidence / 'ci-live.json').read_bytes())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertEqual('failed', report[case]['result'])
                self.assertIn('Too many levels of symbolic links', report[case]['error'])
                self.assertFalse((self.evidence / ci.BOUNDARY_RECEIPT_FILE).exists())
                if case == 'vectors':
                    self.assertEqual('passed', report['smoke']['result'])
                else:
                    self.assertEqual('not-run', report['vectors']['result'])
                if phase == 'run-boundary':
                    runtime = Path(prepared['runtime'])
                    target = runtime / 'runs/valid-receipt-target/result.json'
                    self.assertIs(True, ci.require_owned(target, runtime)['prerequisitesReady'])
                else:
                    self.assertFalse(Path(prepared['privateDirectory']).exists())
                    copied_target = Path(report['output']) / 'runtime-diagnostics/valid-receipt-target/result.json'
                    self.assertIs(True, json.loads(copied_target.read_text())['prerequisitesReady'])

    def test_smoke_runtime_must_be_distinct_from_every_vector_runtime(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'smoke-reuses-vector')
        self.assertNotEqual(0, result.returncode)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('passed', receipt['vectors']['result'])
        self.assertEqual('passed', receipt['smoke']['result'])
        self.assertIs(False, receipt['fullLiveAccepted'])
        self.assertIn('An independent case reused a vector isolated runtime directory.', result.stderr)

    def test_complete_lane_requires_exactly_the_verified_runtime_directories(self):
        for mode in ('extra-runtime', 'renamed-vector-runtime', 'linked-vector-runtime', 'file-instead-of-vector-runtime'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                result = self.invoke('run-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertEqual('passed', receipt['vectors']['result'])
                self.assertEqual('passed', receipt['smoke']['result'])
                self.assertIs(False, receipt['fullLiveAccepted'])
                self.assertIn('Expected exactly 21 fresh vector runtimes and 3 independent runtimes matching the verified receipts.', result.stderr)

    def test_generation_child_logs_and_xml_are_redacted(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'generation-secrets')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        content = ''.join(path.read_text() for path in Path(receipt['output']).rglob('*') if path.is_file())
        secrets = ['fixture credential', 'fixture-secret-token', 'eyJfixture.payload.signature',
                   *(self.root / 'generated-signing-keys.txt').read_text().splitlines()]
        for secret in secrets:
            self.assertNotIn(secret, content)
        for name in ('child.stdout.txt', 'tests.xml'):
            child = Path(receipt['output']) / 'vectors/sample.operation-00' / name
            self.assertIn('[REDACTED PEM]', child.read_text())
            self.assertIn('[REDACTED JWT]', child.read_text())
            self.assertIn('"SigningKey": "[REDACTED]"', child.read_text())

    def test_opaque_bearer_truncated_pem_and_malformed_xml_are_redacted_in_retained_children(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'generation-redaction-regressions')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        output = Path(receipt['output'])
        content = result.stdout + result.stderr + ''.join(path.read_text() for path in output.rglob('*') if path.is_file())
        for canary in ('retained-pem-canary', 'retained-bearer-canary', 'retained-xml-canary'):
            self.assertNotIn(canary, content)
        child = output / 'vectors/sample.operation-00'
        self.assertIn('retained child diagnostic', (child / 'child.stdout.txt').read_text())
        self.assertIn('retained sibling', (child / 'child.stdout.txt').read_text())
        self.assertIn('[REDACTED PEM]', (child / 'child.stderr.txt').read_text())
        self.assertIn('[REDACTED]', (child / 'tests.xml').read_text())
        self.assertIn('retained process stdout', (output / 'vectors-process.stdout.txt').read_text())
        self.assertIn('retained process stderr', (output / 'vectors-process.stderr.txt').read_text())

    def test_missing_preparation_and_reused_runtime_refuse_live(self):
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('A task-owned prepared evidence directory is required.', result.stderr)
        prepared = self.prepare()
        stale = Path(prepared['runtime']) / 'runs/old-generation'
        stale.mkdir(parents=True)
        (stale / 'command.stdout.txt').write_text('previous invocation diagnostics')
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('fresh prepared runtime', result.stderr)
        self.assertFalse(any('run-vectors.py' in str(call) for call in self.calls()))
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertFalse((self.evidence / receipt['runId']).exists())
        self.assertEqual('previous invocation diagnostics', (stale / 'command.stdout.txt').read_text())

    def test_changed_prepared_binary_refuses_live(self):
        prepared = self.prepare()
        (Path(prepared['runtime']) / 'bin/sentry').write_text('tampered')
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('binary hash mismatch: sentry', result.stderr)
        self.assertFalse(any('run-vectors.py' in str(call) for call in self.calls()))

    def test_different_path_dotnet_refuses_live_before_any_dotnet_child(self):
        prepared = self.prepare()
        self.assertEqual(str(self.bin / 'dotnet'), prepared['tools']['executables']['dotnet']['path'])
        other = self.root / 'other-bin'
        other.mkdir()
        shutil.copy2(self.bin / 'dotnet', other / 'dotnet')
        self.env['PATH'] = str(other) + os.pathsep + self.env['PATH']
        (self.root / 'calls.jsonl').unlink()
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('The current PATH no longer selects the prepared dotnet executable.', result.stderr)
        self.assertEqual('failed', json.loads((self.evidence / 'ci-live.json').read_text())['result'])
        calls = self.calls() if (self.root / 'calls.jsonl').exists() else []
        self.assertFalse(any(call[0] == 'dotnet' for call in calls), calls)
        self.assert_no_build_or_live()

    def test_caller_contract_and_unsafe_evidence_paths_are_refused(self):
        for key, value, message in [('ASPIRE_TEST_PROJECT', 'other-tests', 'ASPIRE_TEST_PROJECT must be tests/Hexalith.McpCli.Integration.Tests.'),
                                   ('TEST_PLATFORM', 'vstest', 'TEST_PLATFORM must be microsoft-testing-platform.'),
                                   ('ASPIRE_EVIDENCE_PATH', '../outside', 'ASPIRE_EVIDENCE_PATH must be a repository-relative directory without traversal.'),
                                   ('ASPIRE_EVIDENCE_PATH', '.', 'ASPIRE_EVIDENCE_PATH must be a repository-relative directory without traversal.')]:
            with self.subTest(key=key, value=value):
                self.fresh_evidence()
                old = self.env.get(key)
                self.env[key] = value
                result = self.invoke('prepare-ci.sh')
                self.assertNotEqual(0, result.returncode)
                self.assertIn(message, result.stderr)
                if old is None:
                    self.env.pop(key)
                else:
                    self.env[key] = old

    def test_runner_contract_mismatch_refuses_live_after_preparation(self):
        self.prepare()
        for key, value, message in [('ASPIRE_TEST_PROJECT', 'other-tests', 'ASPIRE_TEST_PROJECT must be tests/Hexalith.McpCli.Integration.Tests.'),
                                   ('TEST_PLATFORM', 'vstest', 'TEST_PLATFORM must be microsoft-testing-platform.')]:
            with self.subTest(key=key, value=value):
                (self.root / 'calls.jsonl').unlink()
                self.env[key] = value
                try:
                    result = self.invoke('run-ci.sh')
                finally:
                    self.env.pop(key)
                self.assertEqual(1, result.returncode)
                self.assertEqual('', result.stdout)
                self.assertEqual(f'Live CI failed: ValueError: {message}\n', result.stderr)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertRegex(receipt['runId'], r'\A[0-9a-f]{32}\Z')
                self.assertEqual({'result': 'failed', 'fullLiveAccepted': False, 'runId': receipt['runId'],
                                  'error': f'ValueError: {message}'}, receipt)
                self.assertFalse(any(value.endswith(('run-vectors.py', 'run-isolated.py'))
                                     for call in self.calls() for value in call))

    def test_symlinked_evidence_is_refused_without_touching_its_target(self):
        target = self.root / 'outside-evidence'
        target.mkdir()
        original = target / 'owned-by-user.txt'
        original.write_text('preserve user data')
        self.evidence.symlink_to(target, target_is_directory=True)
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('ASPIRE_EVIDENCE_PATH must not traverse symbolic links.', result.stderr)
        self.assertEqual([original], list(target.iterdir()))
        self.assertEqual('preserve user data', original.read_text())
        (self.root / 'linked-parent').symlink_to(target, target_is_directory=True)
        self.env['ASPIRE_EVIDENCE_PATH'] = 'linked-parent/evidence'
        result = self.invoke('prepare-ci.sh')
        self.assertEqual(1, result.returncode)
        self.assertEqual('', result.stdout)
        self.assertEqual('Live CI failed: ValueError: ASPIRE_EVIDENCE_PATH must not traverse symbolic links.\n', result.stderr)
        self.assertEqual([original], list(target.iterdir()))

    def test_preparation_path_and_ownership_must_match_current_evidence(self):
        prepared = self.prepare()
        alternate = self.root / 'other-preparation.json'
        alternate.write_text(json.dumps(prepared))
        self.env['MCPCLI_CI_PREPARATION'] = str(alternate)
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Preparation must come from the current evidence directory.', result.stderr)
        # Without an override, the run step reads the current evidence receipt, as in CI.
        self.env.pop('MCPCLI_CI_PREPARATION')
        owner = prepared['ownershipId']
        prepared['ownershipId'] = '0' * 32
        (self.evidence / 'preparation.json').write_text(json.dumps(prepared))
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Current successful preparation receipt is required.', result.stderr)
        # A current receipt that still names its runtime must also report success.
        prepared.update(ownershipId=owner, result='failed')
        (self.evidence / 'preparation.json').write_text(json.dumps(prepared))
        result = self.invoke('run-ci.sh')
        self.assertEqual(1, result.returncode)
        self.assertEqual('', result.stdout)
        message = 'ValueError: Current successful preparation receipt is required.'
        self.assertEqual(f'Live CI failed: {message}\n', result.stderr)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual({'result': 'failed', 'fullLiveAccepted': False, 'runId': receipt['runId'], 'error': message}, receipt)
        self.assertFalse(any('run-vectors.py' in str(call) for call in self.calls()))

    def test_malformed_ownership_marker_refuses_live(self):
        self.prepare()
        (self.evidence / '.mcpcli-ci-owner').write_text('user file\n')
        result = self.invoke('run-ci.sh')
        self.assertEqual(1, result.returncode)
        self.assertEqual('', result.stdout)
        self.assertEqual('Live CI failed: ValueError: A task-owned prepared evidence directory is required.\n', result.stderr)
        self.assertEqual({'result': 'not-run', 'fullLiveAccepted': False},
                         json.loads((self.evidence / 'ci-live.json').read_text()))
        self.assertFalse(any(value.endswith(('run-vectors.py', 'run-isolated.py')) for call in self.calls() for value in call))

    def test_inherited_live_and_gateway_variables_never_reach_vectors_or_smoke(self):
        self.prepare()
        inherited_output = self.root / 'untrusted-output'
        self.env.update(MCPCLI_LIVE_TOKEN='inherited-live-token', EVENTSTORE_TENANT='inherited-tenant',
                        MCPCLI_LIVE_OUTPUT=str(inherited_output), MCPCLI_LIVE_OPERATION='inherited-operation')
        result = self.invoke('run-ci.sh')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        recorded = [json.loads(line) for line in (self.root / 'runner-environment.jsonl').read_text().splitlines()]
        self.assertEqual([['run-isolated.py', ['MCPCLI_LIVE_OUTPUT']], ['run-vectors.py', []],
                          ['run-isolated.py', ['MCPCLI_LIVE_OUTPUT']], ['run-isolated.py', ['MCPCLI_LIVE_OUTPUT']]], recorded)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        for case in ('boundary', 'projects-qualification', 'smoke'):
            output = Path(json.loads((self.root / f'runner-{case}-output.json').read_text()))
            self.assertEqual(case, output.name)
            self.assertFalse(output.is_relative_to(self.evidence))
            self.assertFalse(output.exists())
            self.assertTrue((Path(receipt['output']) / case / 'tests.xml').is_file())
        self.assertFalse(inherited_output.exists())

    def test_missing_built_integration_tests_refuses_live(self):
        self.prepare()
        tests = self.root / 'tests/Hexalith.McpCli.Integration.Tests/bin/Release/net11.0/Hexalith.McpCli.Integration.Tests.dll'
        tests.unlink()
        result = self.invoke('run-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Hexalith.McpCli.Integration.Tests.dll', result.stderr)
        self.assertFalse(any('run-vectors.py' in str(call) for call in self.calls()))

    def test_wrong_aspire_version_refuses_source_builds(self):
        result = self.invoke('prepare-ci.sh', 'wrong-aspire')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Aspire CLI 17.0.2 is required.', result.stderr)
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_bootstrapped_binary_hash_mismatch_refuses_preparation(self):
        result = self.invoke('prepare-ci.sh', 'bootstrap-hash-mismatch')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Private runtime binary hash mismatch: redis-server', result.stderr)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])

    def test_missing_shared_aspire_is_named_before_any_product_installation_or_build(self):
        (self.bin / 'aspire').unlink()
        for tool in ('python3', 'bash', 'dirname'):
            (self.bin / tool).symlink_to(shutil.which(tool))
        self.env['PATH'] = str(self.bin)
        result = self.invoke('prepare-ci.sh', real_subprocess=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Missing prerequisite: aspire', result.stderr)
        self.assertFalse(any(call[0] == 'curl' for call in self.calls()))
        self.assert_no_build_or_live()

    def test_exact_openssl_three_sonames_are_required_before_builds(self):
        module = self.ci_module()
        for missing in ('libssl.so.3', 'libcrypto.so.3'):
            with self.subTest(missing=missing):
                self.fresh_evidence()
                def load(name):
                    if name == missing:
                        raise OSError('missing exact soname')
                    return object()
                with patch.dict(os.environ, self.env, clear=True), patch.object(module.ctypes, 'CDLL', side_effect=load):
                    evidence = module.evidence_directory(preparing=True)
                    with self.assertRaisesRegex(RuntimeError, 'Missing prerequisite shared library: ' + re.escape(missing)):
                        module.prepare(evidence)
                receipt = json.loads((self.evidence / 'preparation.json').read_text())
                self.assertEqual('failed', receipt['result'])
                self.assertIn(missing, receipt['error'])

    def test_nested_python_uses_prepared_venv_and_its_installed_modules(self):
        prepared = self.prepare()
        result = self.invoke('run-ci.sh', real_subprocess=True)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        nested = json.loads((self.root / 'nested-python.json').read_text())
        self.assertEqual(str(Path(prepared['python']).parent / 'python3'), nested['executable'])
        self.assertEqual(str(Path(prepared['python']).parents[1]), nested['prefix'])
        self.assertEqual('prepared-venv-only', nested['marker'])

    def test_evidence_refuses_short_credentials_before_launching_or_writing(self):
        module = self.ci_module()
        output = self.root / 'short-credential' / 'run'
        environment = {'SECRET_ENABLED': 'true', 'X_TOKEN_TTL': '12'}
        with patch.object(module.subprocess, 'Popen') as launch:
            with self.assertRaisesRegex(ValueError, 'Structured evidence requires known environment credentials'):
                module.bounded(['would-launch'], 5, output, environment=environment)
            launch.assert_not_called()
        self.assertFalse(output.parent.exists())
        receipt = self.root / 'previous.json'
        contents = '{"hash":"ab12cd34ef","ok":true}\n'
        receipt.write_text(contents)
        with self.assertRaisesRegex(ValueError, 'Structured evidence requires known environment credentials'):
            module.save(receipt, {'hash': 'ab12cd34ef', 'ok': True}, environment=environment)
        self.assertEqual(contents, receipt.read_text())
        runtime = self.root / 'runtime'
        source = runtime / 'runs' / 'example' / 'result.json'
        source.parent.mkdir(parents=True)
        source.write_text(contents)
        copied = self.root / 'diagnostics'
        with patch.dict('os.environ', environment):
            with self.assertRaisesRegex(ValueError, 'Structured evidence requires known environment credentials'):
                module.copy_diagnostics(runtime, copied)
        self.assertFalse(copied.exists())

    def test_bounded_command_console_and_retained_arguments_are_sanitized(self):
        module = self.ci_module()
        output = self.root / 'bounded'
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = module.bounded([sys.executable, '-c', 'print("retained child")',
                                     '--PrivateKey=bounded-private-canary'], 5, output)
        self.assertEqual('retained child', result)
        self.assertEqual('', stderr.getvalue())
        self.assertIn('--PrivateKey=[REDACTED]', stdout.getvalue())
        self.assertNotIn('bounded-private-canary', stdout.getvalue())
        receipt = json.loads(output.with_suffix('.command.json').read_text())
        self.assertEqual('--PrivateKey=[REDACTED]', receipt['command'][-1])
        self.assertEqual('retained child\n', output.with_suffix('.stdout.txt').read_text())
        self.assertEqual('', output.with_suffix('.stderr.txt').read_text())

    def test_bounded_redacts_adjacent_argv_before_formatting_console_and_failure(self):
        module = self.ci_module()
        output = self.root / 'bounded-private-argv'
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), self.assertRaises(RuntimeError) as failure:
            module.bounded([sys.executable, '-c', 'raise SystemExit(7)', '--PrivateKey',
                            'first synthetic-canary', '--safe', 'kept'], 5, output)
        receipt = json.loads(output.with_suffix('.command.json').read_text())
        self.assertEqual(['--PrivateKey', '[REDACTED]', '--safe', 'kept'], receipt['command'][-4:])
        for diagnostic in (stdout.getvalue(), str(failure.exception)):
            self.assertIn('--PrivateKey [REDACTED] --safe kept', diagnostic)
            self.assertNotIn('synthetic-canary', diagnostic)

    def test_bounded_omits_oversized_channels_and_requires_complete_machine_output(self):
        module = self.ci_module()
        secret = 'boundary-private-value'
        environment = {**os.environ, 'REVIEW_SECRET': secret}
        command = [sys.executable, '-c',
                   'import os, sys; secret = os.environ["REVIEW_SECRET"]; '
                   'sys.stdout.write("x" * 120 + secret); sys.stderr.write("y" * 120 + secret)']
        with patch.object(module, 'COMMAND_CHANNEL_LIMIT', 128), contextlib.redirect_stdout(io.StringIO()):
            for required in (True, False):
                with self.subTest(required=required):
                    output = self.root / f'large-{required}'
                    if required:
                        with self.assertRaisesRegex(RuntimeError, 'stdout exceeded the evidence capture limit'):
                            module.bounded(command, 5, output, environment=environment)
                    else:
                        self.assertEqual('', module.bounded(command, 5, output, environment=environment,
                                                            require_complete_stdout=False))
                    size = 120 + len(secret)
                    marker = f'[Output omitted: {size} bytes exceed the 128-byte limit.]\n'
                    self.assertEqual(marker, output.with_suffix('.stdout.txt').read_text())
                    self.assertEqual(marker, output.with_suffix('.stderr.txt').read_text())
                    receipt = json.loads(output.with_suffix('.command.json').read_text())
                    self.assertEqual({'stdout': size, 'stderr': size}, receipt['omittedOutputBytes'])
                    self.assertEqual(0, receipt['exitCode'])

    def test_large_runtime_log_is_omitted_before_copying_evidence(self):
        module = self.ci_module()
        runtime = self.root / 'runtime'
        run = runtime / 'runs/example'
        run.mkdir(parents=True)
        (run / 'command.stdout.txt').write_text('x' * 128 + 'Bearer boundary-private-value')
        (run / 'command.stderr.txt').write_text('safe diagnostic\n')
        copied = self.root / 'runtime-diagnostics'
        with patch.object(module, 'COMMAND_CHANNEL_LIMIT', 128):
            module.copy_diagnostics(runtime, copied)
        self.assertEqual('[Output omitted: 157 bytes exceed the 128-byte limit.]\n',
                         (copied / 'example/command.stdout.txt').read_text())
        self.assertEqual('safe diagnostic\n', (copied / 'example/command.stderr.txt').read_text())

    def test_child_only_environment_secrets_are_redacted_on_success_failure_and_cancellation(self):
        module = self.ci_module()
        secret = 'child-only-opaque-credential'
        environment = {**os.environ, 'REVIEW_SECRET': secret}
        self.assertNotEqual(secret, os.environ.get('REVIEW_SECRET'))
        real_popen = module.subprocess.Popen
        for mode in ('success', 'failure', 'cancel'):
            with self.subTest(mode=mode):
                output = self.root / ('child-env-' + mode)
                ready = self.root / ('ready-' + mode)
                code = ('import os,sys,time; from pathlib import Path; '
                        'value=os.environ["REVIEW_SECRET"]; print(value,flush=True); '
                        'print(value,file=sys.stderr,flush=True); Path(sys.argv[1]).touch(); '
                        + ('time.sleep(60)' if mode == 'cancel' else 'sys.exit(' + ('7' if mode == 'failure' else '0') + ')'))
                command = [sys.executable, '-c', code, str(ready), secret]
                def launch(*args, **kwargs):
                    child = real_popen(*args, **kwargs)
                    wait = child.wait
                    interrupted = False
                    def interrupt(*args, **kwargs):
                        nonlocal interrupted
                        if mode == 'cancel' and not interrupted:
                            deadline = time.monotonic() + 5
                            while not ready.exists() and child.poll() is None and time.monotonic() < deadline:
                                time.sleep(.01)
                            self.assertTrue(ready.exists(), 'Child did not write its diagnostics before cancellation.')
                            interrupted = True
                            raise KeyboardInterrupt()
                        return wait(*args, **kwargs)
                    child.wait = interrupt
                    return child
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch.object(module.subprocess, 'Popen', side_effect=launch), \
                        contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    if mode == 'success':
                        self.assertEqual('[REDACTED]', module.bounded(command, 10, output, environment=environment))
                    elif mode == 'failure':
                        with self.assertRaises(RuntimeError) as failure:
                            module.bounded(command, 10, output, environment=environment)
                        self.assertNotIn(secret, str(failure.exception))
                    else:
                        with self.assertRaises(KeyboardInterrupt):
                            module.bounded(command, 10, output, environment=environment)
                self.assertEqual('', stderr.getvalue())
                self.assertNotIn(secret, stdout.getvalue())
                self.assertIn('[REDACTED]', stdout.getvalue())
                self.assertEqual('[REDACTED]\n', output.with_suffix('.stdout.txt').read_text())
                self.assertEqual('[REDACTED]\n', output.with_suffix('.stderr.txt').read_text())
                receipt = json.loads(output.with_suffix('.command.json').read_text())
                self.assertEqual('[REDACTED]', receipt['command'][-1])
                self.assertNotIn(secret, json.dumps(receipt))
                if mode == 'cancel':
                    self.assertIn(receipt['exitCode'], (-15, 124))
                else:
                    self.assertEqual(7 if mode == 'failure' else 0, receipt['exitCode'])

    def test_generated_signing_keys_are_redacted_without_breaking_json(self):
        import base64
        module = self.ci_module()
        secret = base64.b64encode(os.urandom(32)).decode()
        self.assertNotIn(secret, self.env.values())
        diagnostic = {'SigningKey': secret, 'Authentication:JwtBearer:SigningKey': secret,
                      'escaped': json.dumps({'SigningKey': secret, 'message': 'retain this'}),
                      'twiceEscaped': json.dumps(json.dumps({'signingKey': secret}))}
        result = module.sanitized(json.dumps(diagnostic))
        self.assertNotIn(secret, result)
        parsed = json.loads(result)
        self.assertEqual('[REDACTED]', parsed['SigningKey'])
        self.assertEqual('[REDACTED]', parsed['Authentication:JwtBearer:SigningKey'])
        self.assertEqual({'SigningKey': '[REDACTED]', 'message': 'retain this'}, json.loads(parsed['escaped']))
        self.assertEqual({'signingKey': '[REDACTED]'}, json.loads(json.loads(parsed['twiceEscaped'])))
        escaped_fragment = json.dumps(json.dumps({'SigningKey': secret}))[1:-1]
        escaped_result = module.sanitized('log: ' + escaped_fragment).removeprefix('log: ')
        self.assertNotIn(secret, escaped_result)
        self.assertEqual({'SigningKey': '[REDACTED]'}, json.loads(json.loads('"' + escaped_result + '"')))
        # The fixture passes its key as an unquoted command-line argument.
        for line, marker in [(f'dotnet Gateway.dll --Authentication:JwtBearer:SigningKey={secret}', 'SigningKey=[REDACTED]'),
                             (f'Authentication__JwtBearer__SigningKey: {secret}', 'SigningKey: [REDACTED]')]:
            with self.subTest(marker=marker):
                redacted = module.sanitized(line)
                self.assertNotIn(secret, redacted)
                self.assertIn(marker, redacted)
        xml = module.sanitized_xml(f'<failure message="args --Authentication:JwtBearer:SigningKey={secret}" />')
        self.assertNotIn(secret, xml)
        self.assertIn('SigningKey=[REDACTED]', xml)

    def test_json_escaped_known_environment_secrets_are_redacted_without_changing_ordinary_text(self):
        module = self.ci_module()
        ordinary = 'retain "quotes", back\\slashes and new\nlines'
        for key in ('TEST_SECRET_TOKEN', 'NUGET_API_KEY'):
            for secret in ('opaque-api-credential', 'quoted-"credential"', 'back\\slash-credential', 'new\nline-credential'):
                with self.subTest(key=key, secret=repr(secret)), patch.dict(os.environ, {key: secret}):
                    diagnostic = {'diagnostic': secret, 'ordinary': ordinary}
                    result = module.sanitized(json.dumps(diagnostic))
                    self.assertEqual({'diagnostic': '[REDACTED]', 'ordinary': ordinary}, json.loads(result))
                    self.assertNotIn(json.dumps(secret)[1:-1], result)
                    nested = module.sanitized(json.dumps({'nested': json.dumps(diagnostic)}))
                    self.assertEqual({'diagnostic': '[REDACTED]', 'ordinary': ordinary}, json.loads(json.loads(nested)['nested']))
                    self.assertEqual('before [REDACTED] after', module.sanitized('before ' + secret + ' after'))
                    self.assertEqual(ordinary, module.sanitized(ordinary))

    def test_unowned_evidence_is_untouched_and_retry_requires_fresh_directory(self):
        self.evidence.mkdir()
        key = self.evidence / 'issuer.key'
        key.write_bytes(os.urandom(48))
        original = key.read_bytes()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('fresh empty evidence directory', result.stderr)
        self.assertEqual(original, key.read_bytes())
        self.assertEqual([key], list(self.evidence.iterdir()))
        self.fresh_evidence()
        self.prepare()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('fresh empty evidence directory', result.stderr)

    def test_private_temp_root_must_not_overlap_evidence(self):
        for child in ('', 'raw-private'):
            with self.subTest(child=child):
                self.fresh_evidence()
                temporary = self.evidence / child
                self.env['RUNNER_TEMP'] = str(temporary)
                result = self.invoke('prepare-ci.sh')
                self.assertNotEqual(0, result.returncode)
                self.assertIn('RUNNER_TEMP must be outside', result.stderr)
                self.assertFalse(any(self.evidence.rglob('live-*')))
                self.assertNotIn('privateDirectory', json.loads((self.evidence / 'preparation.json').read_text()))

    def test_failed_preparation_retains_owned_private_location(self):
        (self.fixture_home / '.aspire/bundle/dashboard/Aspire.Dashboard').unlink()
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Qualified Aspire bundle mismatch', result.stderr)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        private = Path(receipt['privateDirectory'])
        self.assertFalse(private.is_relative_to(self.evidence))
        self.assertFalse(private.exists())
        self.assertFalse(private.is_symlink())

    def test_hosted_product_preparation_rejects_stale_shared_bundle_without_repairing_it(self):
        self.env.update(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted')
        managed = self.fixture_home / '.aspire/bundle/managed/aspire-managed'
        managed.write_text('older cached managed bundle')
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Qualified Aspire bundle mismatch: managed/aspire-managed', result.stderr)
        self.assertEqual('older cached managed bundle', managed.read_text())
        self.assertFalse(any(call[0] == 'aspire' and call[2] == 'setup' for call in self.calls()))
        self.assert_no_build_or_live()

    def test_shared_comparison_bundle_is_required_and_never_reconstructed_by_product(self):
        self.env.pop('HEXALITH_CI_ASPIRE_QUALIFIED_BUNDLE')
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('shared environment must supply its authenticated Aspire comparison bundle', result.stderr)
        self.assertFalse(any(call[0] == 'aspire' and call[2] == 'setup' for call in self.calls()))
        self.assert_no_build_or_live()

    def test_installed_bundle_must_match_fresh_selected_cli_bytes(self):
        installed = self.fixture_home / '.aspire/bundle/dcp/dcp'
        installed.write_text('stale or replaced bundle')
        result = self.invoke('prepare-ci.sh')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('Qualified Aspire bundle mismatch: dcp/dcp', result.stderr)
        self.assertEqual('stale or replaced bundle', installed.read_text())
        self.assertFalse(any(call[0] == 'dotnet' and call[2] == 'build' for call in self.calls()))

    def test_malformed_native_ownership_proof_is_refused(self):
        module = self.ci_module()
        runtime = self.root / 'native-runtime'
        run = runtime / 'runs/example'
        run.mkdir(parents=True)
        namespaces = {name: name + ':[' + str(index + 2000) + ']' for index, name in enumerate(('user', 'pid', 'net', 'mnt'))}
        baseline = {'commandExitCode': 0, 'supervisorPid': 1, 'prerequisitesReady': True, 'namespaces': namespaces,
                    'ownedInfrastructureStopped': {name: -15 for name in ('redis', 'sentry', 'placement', 'scheduler')}}
        outside = {'namespaces': {name: name + ':[' + str(index + 1000) + ']' for index, name in enumerate(namespaces)}}
        (run / 'result.json').write_text(json.dumps(baseline))
        (run / 'outside.json').write_text(json.dumps(outside))
        self.assertEqual(baseline, module.require_owned(run / 'result.json', runtime))
        mutations = [('namespaces', 'user', None), ('namespaces', 'user', 'arbitrary-string'),
                     ('ownedInfrastructureStopped', 'redis', '0'), ('ownedInfrastructureStopped', 'redis', False),
                     ('ownedInfrastructureStopped', 'redis', 9999), (None, 'supervisorPid', 2),
                     (None, 'supervisorPid', '1'), (None, 'supervisorPid', True), (None, 'commandExitCode', False),
                     (None, 'error', None), (None, 'cleanupErrors', {})]
        for section, key, value in mutations:
            with self.subTest(section=section, key=key, value=value):
                document = json.loads(json.dumps(baseline))
                (document[section] if section else document)[key] = value
                (run / 'result.json').write_text(json.dumps(document))
                with self.assertRaises(ValueError):
                    module.require_owned(run / 'result.json', runtime)
        (run / 'result.json').write_text(json.dumps(baseline))
        for identity in (None, 'user:[0]', namespaces['user']):
            outside['namespaces']['user'] = identity
            (run / 'outside.json').write_text(json.dumps(outside))
            with self.assertRaises(ValueError):
                module.require_owned(run / 'result.json', runtime)

    def test_sigterm_stops_detached_child_and_retains_failed_receipt_and_diagnostics(self):
        self.prepare()
        self.env['FIXTURE_MODE'] = 'cancel-vectors'
        process = subprocess.Popen(['bash', str(self.tools / 'run-ci.sh')], env=self.env,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        child = None
        try:
            deadline = time.monotonic() + 30
            while not (self.root / 'cancel-child.json').exists():
                if process.poll() is not None:
                    self.fail('Detached child did not become ready: ' + ''.join(process.communicate(timeout=2)))
                if time.monotonic() >= deadline:
                    self.fail('Detached child did not become ready within 30 seconds.')
                time.sleep(0.01)
            child = json.loads((self.root / 'cancel-child.json').read_text())
            self.assertEqual(child['pid'], child['pgid'])
            self.assertNotEqual(process.pid, child['pgid'])
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=8)
            self.assertEqual(143, process.returncode, stdout + stderr)
            with self.assertRaises(ProcessLookupError):
                os.kill(child['pid'], 0)
            self.assertTrue((self.root / 'cancel-child-stopped').exists())
            receipt = json.loads((self.evidence / 'ci-live.json').read_text())
            self.assertEqual('failed', receipt['result'])
            self.assertIs(False, receipt['fullLiveAccepted'])
            self.assertEqual('SystemExit: 143', receipt['error'])
            self.assertEqual([{'operation': 'sample.operation-00', 'result': 'running', 'error': None}],
                             receipt['vectors']['interrupted'])
            self.assertIn('interrupted Operations: sample.operation-00;', receipt['vectors']['error'])
            self.assertIn('interrupted Operations: sample.operation-00;', stderr)
            self.assertNotIn('smoke', receipt)
            output = Path(receipt['output'])
            self.assertIn('detached vector stopped', (output / 'vectors-process.stdout.txt').read_text())
            self.assertIn('detached vector stderr stopped', (output / 'vectors-process.stderr.txt').read_text())
            self.assertEqual(143, json.loads((output / 'vectors-process.command.json').read_text())['exitCode'])
            content = stdout + stderr + ''.join(path.read_text() for path in output.rglob('*') if path.is_file())
            for canary in ('cancel-pem-canary', 'cancel-bearer-canary', 'cancel-xml-canary'):
                self.assertNotIn(canary, content)
            child_output = output / 'vectors/sample.operation-00'
            self.assertIn('[REDACTED PEM]', (child_output / 'child.stdout.txt').read_text())
            self.assertIn('[REDACTED]', (child_output / 'tests.xml').read_text())
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=3)
            if child:
                try:
                    os.killpg(child['pgid'], signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.stdout.close()
            process.stderr.close()

    def test_xml_entities_cannot_hide_known_secrets(self):
        module = self.ci_module()
        secret = 'quote-"secret&value'
        xml = '<assemblies><failure message="quote-&quot;secret&amp;value">quote-"secret&amp;value</failure></assemblies>'
        with patch.dict(os.environ, {'TEST_SECRET_TOKEN': secret}):
            result = module.sanitized_xml(xml)
        self.assertNotIn('secret', result)
        self.assertEqual(2, result.count('[REDACTED]'))
        clean = '<assemblies>\n  <assembly passed="1" />\n</assemblies>'
        self.assertEqual(clean, module.sanitized_xml(clean))
        self.env['TEST_SECRET_TOKEN'] = secret
        self.prepare()
        result = self.invoke('run-ci.sh', 'generation-xml-secrets')
        self.assertEqual(0, result.returncode, result.stderr)
        report = json.loads((self.evidence / 'ci-live.json').read_text())
        for path in Path(report['output']).rglob('tests.xml'):
            self.assertNotIn('secret', path.read_text())

    def test_vector_and_smoke_failures_are_both_named(self):
        self.prepare()
        result = self.invoke('run-ci.sh', 'both-fail')
        self.assertNotEqual(0, result.returncode)
        self.assertIn('failed Operations: sample.operation-00', result.stderr)
        self.assertIn('independent smoke failed:', result.stderr)
        self.assertIn('exited 17', result.stderr)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertIs(False, receipt['fullLiveAccepted'])
        self.assertIn('failed Operations: sample.operation-00', receipt['error'])
        self.assertIn('exited 17', receipt['error'])

    def test_sigterm_during_smoke_preserves_cancellation_after_vector_failure(self):
        self.prepare()
        self.env['FIXTURE_MODE'] = 'cancel-smoke-after-vector-failure'
        process = subprocess.Popen(['bash', str(self.tools / 'run-ci.sh')], env=self.env,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        child = None
        try:
            # Smoke starts after the vector process exits and its owned cleanup completes.
            deadline = time.monotonic() + 60
            while not (self.root / 'cancel-child.json').exists():
                if process.poll() is not None:
                    self.fail('Smoke child did not become ready: ' + ''.join(process.communicate(timeout=2)))
                if time.monotonic() >= deadline:
                    self.fail('Smoke child did not become ready within 60 seconds.')
                time.sleep(.01)
            child = json.loads((self.root / 'cancel-child.json').read_text())
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=8)
            self.assertEqual(143, process.returncode, stdout + stderr)
            with self.assertRaises(ProcessLookupError):
                os.kill(child['pid'], 0)
            self.assertTrue((self.root / 'cancel-child-stopped').exists())
            receipt = json.loads((self.evidence / 'ci-live.json').read_text())
            self.assertEqual('failed', receipt['result'])
            self.assertIs(False, receipt['fullLiveAccepted'])
            self.assertEqual('SystemExit: 143', receipt['error'])
            self.assertEqual('sample.operation-00', receipt['vectors']['failures'][0]['operation'])
            self.assertNotIn('independent smoke failed:', stderr)
            output = Path(receipt['output']) / 'smoke'
            self.assertIn('independent smoke stopped', (output / 'process.stdout.txt').read_text())
            self.assertEqual(143, json.loads((output / 'process.command.json').read_text())['exitCode'])
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=3)
            if child:
                try:
                    os.killpg(child['pgid'], signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.stdout.close()
            process.stderr.close()

    def test_smoke_control_exceptions_are_not_combined_with_vector_failure(self):
        module = self.ci_module()
        bounded = module.bounded
        for error in (SystemExit(143), KeyboardInterrupt()):
            with self.subTest(error=type(error).__name__):
                self.fresh_evidence()
                self.prepare()
                self.env['FIXTURE_MODE'] = 'failed-vectors'
                def execute(command, *args, **kwargs):
                    if 'Hexalith.McpCli.Integration.Tests.GatewaySmokeTests' in command:
                        raise error
                    return bounded(command, *args, **kwargs)
                with patch.dict(os.environ, self.env, clear=True), patch.object(module, 'bounded', side_effect=execute):
                    with self.assertRaises(type(error)) as raised:
                        module.run(self.evidence)
                self.assertIs(error, raised.exception)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertEqual(f'{type(error).__name__}: {error}', receipt['error'])
                self.assertIs(False, receipt['fullLiveAccepted'])
                self.assertEqual('failed', receipt['vectors']['result'])

    def test_cancellation_waits_for_real_vector_runner_detached_child_cleanup(self):
        # Scale every production teardown/cleanup constant by 0.12x so the ratios match exactly.
        scale = 0.12
        output = self.root / 'nested-cancellation'
        wrapper = output / 'tools/live-topology/run-isolated.py'
        wrapper.parent.mkdir(parents=True)
        wrapper.write_text('''
import os
from pathlib import Path
import signal
import time

output = Path(os.environ['MCPCLI_ISOLATED_RUNTIME_DIR'])
parent = os.getppid()

def repeat_cancellation(*_):
    os.kill(parent, signal.SIGTERM)
    (output / 'repeated-term').touch()

# Repeat TERM while the real vector runner's worker is draining this process.
signal.signal(signal.SIGTERM, repeat_cancellation)
staged_pid = output / 'child.pid.staged'
staged_pid.write_text(str(os.getpid()))
staged_pid.replace(output / 'child.pid')
time.sleep(120)
''')
        runner = output / 'vector.py'
        runner.write_text(f'''
import importlib.util
import os
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
spec = importlib.util.spec_from_file_location('lane', Path(sys.argv[1]) / 'run-vectors.py')
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)
from live_plans import BINDING_KEYS

lane.STOP_GROUP_GRACE_SECONDS = lane.STOP_GROUP_GRACE_SECONDS * {scale!r}
lane.KILL_GROUP_GRACE_SECONDS = lane.KILL_GROUP_GRACE_SECONDS * {scale!r}

output = Path(sys.argv[2]).parent
lane.ROOT = output
os.environ['MCPCLI_ISOLATED_RUNTIME_DIR'] = str(output)
operation = 'fixture.operation'
lane.expected_operations = lambda: [operation]
lane.preflight = lambda *args, **kwargs: [{{'operation': operation, **dict.fromkeys(BINDING_KEYS, 'fixture')}}]
sys.exit(lane.main(['--output', str(output / 'vectors'), '--max-workers', '1']))
''')
        supervisor = output / 'ci.py'
        supervisor.write_text(f'''
import importlib.util,pathlib,signal,sys
spec=importlib.util.spec_from_file_location('ci',pathlib.Path(sys.argv[1])/'ci.py')
ci=importlib.util.module_from_spec(spec);spec.loader.exec_module(ci)
ci.BOUNDED_KILL_AFTER_SECONDS = int(round(ci.BOUNDED_KILL_AFTER_SECONDS * {scale!r}))
ci.BOUNDED_CLEANUP_GRACE_SECONDS = ci.BOUNDED_CLEANUP_GRACE_SECONDS * {scale!r}
ci.BOUNDED_KILL_REAP_SECONDS = ci.BOUNDED_KILL_REAP_SECONDS * {scale!r}
signal.signal(signal.SIGTERM,lambda *_:sys.exit(143))
ci.bounded([sys.executable,sys.argv[2],sys.argv[1],sys.argv[3]],120,pathlib.Path(sys.argv[3]).parent/'process')
''')
        pid_file = output / 'child.pid'
        process = subprocess.Popen([sys.executable, str(supervisor), str(HERE), str(runner), str(pid_file)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        child = None
        try:
            deadline = time.monotonic() + 10
            while not pid_file.exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    self.fail('Nested child did not start: ' + ''.join(process.communicate(timeout=2)))
                time.sleep(.01)
            child = int(pid_file.read_text())
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=29)
            self.assertEqual(143, process.returncode, stdout + stderr)
            try:
                state, parent, group, session, *_ = Path(f'/proc/{child}/stat').read_text().rsplit(')', 1)[1].split()
                diagnostic = f'Detached child {child}: state {state}, parent {parent}, group {group}, session {session}'
            except (FileNotFoundError, ProcessLookupError):
                diagnostic = f'Detached child {child} was absent from procfs'
            with self.assertRaises(ProcessLookupError, msg=diagnostic):
                os.kill(child, 0)
            self.assertTrue((output / 'repeated-term').is_file())
            lane = json.loads((output / 'vectors/live-lane.json').read_text())
            self.assertEqual(('failed', False, 'SystemExit: 143'),
                             (lane['result'], lane['fullLiveAccepted'], lane['error']))
            vector = lane['vectors'][0]
            self.assertEqual(('failed', 143), (vector['result'], vector.get('exitCode')))
            self.assertTrue((output / 'process.stderr.txt').is_file())
            # uutils reports external TERM as 124; GNU propagates the child's 143.
            self.assertIn(json.loads((output / 'process.command.json').read_text())['exitCode'], (124, 143))
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=3)
            if child:
                try:
                    os.kill(child, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def test_full_stop_and_kill_teardown_still_seals_cancellation_before_sigkill(self):
        # Scale every production teardown/cleanup constant by 0.12x so the ratios match exactly.
        scale = 0.12
        output = self.root / 'full-teardown-sealing'
        wrapper = output / 'tools/live-topology/run-isolated.py'
        wrapper.parent.mkdir(parents=True)
        wrapper.write_text('''
import os
from pathlib import Path
import signal
import time

output = Path(os.environ['MCPCLI_ISOLATED_RUNTIME_DIR'])
signal.signal(signal.SIGTERM, signal.SIG_IGN)
staged_pid = output / 'child.pid.staged'
staged_pid.write_text(str(os.getpid()))
staged_pid.replace(output / 'child.pid')
time.sleep(120)
''')
        runner = output / 'vector.py'
        runner.write_text(f'''
import importlib.util
import os
from pathlib import Path
import signal
import sys
import time

sys.path.insert(0, sys.argv[1])
spec = importlib.util.spec_from_file_location('lane', Path(sys.argv[1]) / 'run-vectors.py')
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)
from live_plans import BINDING_KEYS

lane.STOP_GROUP_GRACE_SECONDS = lane.STOP_GROUP_GRACE_SECONDS * {scale!r}
lane.KILL_GROUP_GRACE_SECONDS = lane.KILL_GROUP_GRACE_SECONDS * {scale!r}

real_killpg = lane.os.killpg
real_group_alive = lane.group_has_live_members
kill_started_at = {{}}

def tracked_killpg(pgid, sig):
    if sig == signal.SIGKILL and pgid not in kill_started_at:
        kill_started_at[pgid] = time.monotonic()
    return real_killpg(pgid, sig)

def consume_full_kill_grace(pgid):
    alive = real_group_alive(pgid)
    if pgid in kill_started_at:
        # Hold stop_child_group through the entire KILL grace so full STOP+KILL elapses.
        return True
    return alive

lane.os.killpg = tracked_killpg
lane.group_has_live_members = consume_full_kill_grace

output = Path(sys.argv[2]).parent
lane.ROOT = output
os.environ['MCPCLI_ISOLATED_RUNTIME_DIR'] = str(output)
operation = 'fixture.operation'
lane.expected_operations = lambda: [operation]
lane.preflight = lambda *args, **kwargs: [{{'operation': operation, **dict.fromkeys(BINDING_KEYS, 'fixture')}}]
sys.exit(lane.main(['--output', str(output / 'vectors'), '--max-workers', '1']))
''')
        supervisor = output / 'ci.py'
        supervisor.write_text(f'''
import importlib.util, pathlib, signal, sys
spec = importlib.util.spec_from_file_location('ci', pathlib.Path(sys.argv[1]) / 'ci.py')
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)
ci.BOUNDED_KILL_AFTER_SECONDS = int(round(ci.BOUNDED_KILL_AFTER_SECONDS * {scale!r}))
ci.BOUNDED_CLEANUP_GRACE_SECONDS = ci.BOUNDED_CLEANUP_GRACE_SECONDS * {scale!r}
ci.BOUNDED_KILL_REAP_SECONDS = ci.BOUNDED_KILL_REAP_SECONDS * {scale!r}
signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
ci.bounded([sys.executable, sys.argv[2], sys.argv[1], sys.argv[3]], 120, pathlib.Path(sys.argv[3]).parent / 'process')
''')
        pid_file = output / 'child.pid'
        process = subprocess.Popen([sys.executable, str(supervisor), str(HERE), str(runner), str(pid_file)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        child = None
        try:
            deadline = time.monotonic() + 10
            while not pid_file.exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    self.fail('Nested child did not start: ' + ''.join(process.communicate(timeout=2)))
                time.sleep(.01)
            child = int(pid_file.read_text())
            started = time.monotonic()
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=15)
            elapsed = time.monotonic() - started
            self.assertEqual(143, process.returncode, stdout + stderr)
            with self.assertRaises(ProcessLookupError):
                os.kill(child, 0)
            import importlib.util
            lane_spec = importlib.util.spec_from_file_location('lane_budget_probe', HERE / 'run-vectors.py')
            lane_mod = importlib.util.module_from_spec(lane_spec)
            lane_spec.loader.exec_module(lane_mod)
            expected_teardown = (lane_mod.STOP_GROUP_GRACE_SECONDS + lane_mod.KILL_GROUP_GRACE_SECONDS) * scale
            scaled_cleanup = ci.BOUNDED_CLEANUP_GRACE_SECONDS * scale
            self.assertGreaterEqual(elapsed, expected_teardown - 0.15)
            self.assertLess(elapsed, scaled_cleanup)
            sealed = json.loads((output / 'vectors/live-lane.json').read_text())
            self.assertEqual(('failed', False, 'SystemExit: 143'),
                             (sealed['result'], sealed['fullLiveAccepted'], sealed['error']))
            self.assertTrue(sealed['failFastTriggered'])
            vector = sealed['vectors'][0]
            self.assertEqual(('failed', 143), (vector['result'], vector.get('exitCode')))
            self.assertIn('ProcessGroupTeardownError', vector['error'])
            # Runner must exit cleanly on TERM (124 under uutils, 143 under GNU), never SIGKILL (-9/137).
            self.assertIn(json.loads((output / 'process.command.json').read_text())['exitCode'], (124, 143))
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=3)
            if child:
                try:
                    os.kill(child, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def test_exited_supervisor_still_stops_remaining_owned_group(self):
        module = self.ci_module()
        child = type('Exited', (), {'pid': 123456789, 'returncode': 0,
                                    'wait': lambda *_, **__: 0, 'poll': lambda *_: 0})()
        with patch.object(module.subprocess, 'Popen', return_value=child), patch.object(module.os, 'killpg') as kill:
            module.bounded(['inert-child'], 1, self.root / 'exited-supervisor')
        kill.assert_called_once_with(child.pid, signal.SIGKILL)

    def test_exited_child_signal_race_preserves_cancellation_diagnostics(self):
        module = self.ci_module()
        class ExitedBetweenPollAndSignal:
            pid = 123456789
            returncode = None
            calls = 0
            def poll(self):
                return None
            def wait(self, **_):
                self.calls += 1
                if self.calls == 1:
                    raise SystemExit(143)
                self.returncode = 0
                return 0
        child = ExitedBetweenPollAndSignal()
        def launch(*_, **kwargs):
            kwargs['stdout'].write(b'last child diagnostic\n')
            kwargs['stdout'].flush()
            return child
        output = self.root / 'race/output'
        with patch.object(module.subprocess, 'Popen', side_effect=launch), \
                patch.object(module.os, 'killpg', side_effect=ProcessLookupError) as kill:
            with self.assertRaises(SystemExit):
                module.bounded(['inert-child'], 1, output)
        self.assertEqual([(child.pid, signal.SIGKILL)], [call.args for call in kill.call_args_list if call.args[1] != 0])
        self.assertIn('last child diagnostic', output.with_name('output.stdout.txt').read_text())
        self.assertEqual(0, json.loads(output.with_name('output.command.json').read_text())['exitCode'])

    def test_cancellation_escalation_finishes_within_outer_kill_grace(self):
        module = self.ci_module()
        class IgnoresTerm:
            pid = 123456789
            returncode = None
            timeouts = []
            def poll(self):
                return None
            def wait(self, *, timeout):
                self.timeouts.append(timeout)
                if len(self.timeouts) == 1:
                    raise SystemExit(143)
                if len(self.timeouts) == 2:
                    raise subprocess.TimeoutExpired('inert-child', timeout)
                self.returncode = -9
                return self.returncode
        child = IgnoresTerm()
        def signal_group(pid, signum):
            if signum == 0:
                raise ProcessLookupError
        with patch.object(module.subprocess, 'Popen', return_value=child), patch.object(module.os, 'killpg', side_effect=signal_group) as kill:
            with self.assertRaises(SystemExit):
                module.bounded(['inert-child'], 1, self.root / 'escalation')
        self.assertEqual([41, 25, 1], child.timeouts)
        self.assertEqual([(child.pid, signal.SIGKILL), (child.pid, signal.SIGKILL)], [call.args for call in kill.call_args_list if call.args[1] != 0])

    def test_split_phases_refuse_missing_or_invalid_discovery_before_any_live_child(self):
        prepared = self.prepare()
        preparation_path = self.evidence / 'preparation.json'
        preparation_bytes = preparation_path.read_bytes()
        discovery_path = Path(prepared['discovery']['path'])
        discovery_bytes = discovery_path.read_bytes()
        other_discovery = discovery_path.with_name('other-discovery.json')
        other_discovery.write_bytes(discovery_bytes)
        report_path = self.evidence / 'ci-live.json'

        def verify_refusals(phase):
            prior_report = report_path.read_bytes() if report_path.exists() else None
            child_count = len(self.calls())
            for mode in ('missing', 'wrong-path', 'receipt-digest', 'inventory', 'binary-digest'):
                with self.subTest(phase=phase, mode=mode):
                    if prior_report is not None:
                        report_path.write_bytes(prior_report)
                    discovery_path.write_bytes(discovery_bytes)
                    modified = json.loads(preparation_bytes)
                    if mode == 'missing':
                        del modified['discovery']
                        expected = 'discovery receipt is required in the current evidence directory'
                    elif mode == 'wrong-path':
                        modified['discovery']['path'] = str(other_discovery)
                        expected = 'discovery receipt is required in the current evidence directory'
                    elif mode == 'receipt-digest':
                        modified['discovery']['sha256'] = '0' * 64
                        expected = 'discovery changed after preparation'
                    else:
                        receipt = json.loads(discovery_bytes)
                        if mode == 'inventory':
                            receipt['tests'].pop()
                        else:
                            receipt['binarySha256'] = '0' * 64
                        raw = json.dumps(receipt).encode()
                        discovery_path.write_bytes(raw)
                        modified['discovery']['sha256'] = hashlib.sha256(raw).hexdigest()
                        expected = 'discovery or binary changed after preparation'
                    preparation_path.write_text(json.dumps(modified))
                    result = self.invoke_ci(phase)
                    self.assertEqual(1, result.returncode)
                    self.assertEqual(f'Live CI failed: ValueError: Prepared Integration test {expected}.\n', result.stderr)
                    report = json.loads(report_path.read_bytes())
                    self.assertEqual('failed', report['result'])
                    self.assertIs(False, report['fullLiveAccepted'])
            self.assertFalse(any(any(value.endswith(('run-vectors.py', 'run-isolated.py')) for value in call)
                                 for call in self.calls()[child_count:]))
            preparation_path.write_bytes(preparation_bytes)
            discovery_path.write_bytes(discovery_bytes)

        verify_refusals('run-boundary')
        self.assertFalse((self.evidence / 'boundary-receipt.json').exists())
        boundary = self.invoke_ci('run-boundary')
        self.assertEqual(0, boundary.returncode, boundary.stderr)
        verify_refusals('run-remaining')

    def test_split_run_boundary_and_run_remaining_completes_full_live_acceptance(self):
        prepared = self.prepare()
        self.assertEqual('a' * 40, prepared['source_sha'])
        boundary_result = self.invoke_ci('run-boundary')
        self.assertEqual(0, boundary_result.returncode, boundary_result.stdout + boundary_result.stderr)
        self.assertIn('Running (960s):', boundary_result.stdout)
        self.assertIn('-class Hexalith.McpCli.Integration.Tests.SharedHeadBoundaryTests', boundary_result.stdout)
        self.assertNotIn('run-vectors.py', boundary_result.stdout)
        self.assertNotIn('ProjectsReadQualificationTests', boundary_result.stdout)
        self.assertNotIn('GatewaySmokeTests', boundary_result.stdout)
        self.assertEqual('', boundary_result.stderr)
        boundary_ci = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('boundary-passed', boundary_ci['result'])
        self.assertIs(False, boundary_ci['fullLiveAccepted'])
        self.assertEqual('passed', boundary_ci['boundary']['result'])
        self.assertEqual('not-run', boundary_ci['vectors']['result'])
        self.assertEqual('Boundary phase only; remaining live vectors, Projects qualification, and smoke have not executed yet.',
                         boundary_ci['vectors']['reason'])
        receipt_path = self.evidence / 'boundary-receipt.json'
        self.assertTrue(receipt_path.is_file())
        boundary_receipt = json.loads(receipt_path.read_text())
        self.assertEqual('passed', boundary_receipt['result'])
        self.assertIs(False, boundary_receipt['fullLiveAccepted'])
        self.assertFalse(any(any(value.endswith('run-vectors.py') for value in call) for call in self.calls()))

        report_path = self.evidence / 'ci-live.json'
        original_report = report_path.read_bytes()
        original_receipt = receipt_path.read_bytes()
        repeated_boundary = self.invoke_ci('run-boundary')
        self.assertEqual(1, repeated_boundary.returncode)
        self.assertEqual('', repeated_boundary.stdout)
        self.assertEqual('Live CI failed: ValueError: CI requires a fresh prepared evidence directory without an existing boundary receipt.\n',
                         repeated_boundary.stderr)
        self.assertEqual(original_report, report_path.read_bytes())
        self.assertEqual(original_receipt, receipt_path.read_bytes())

        remaining_result = self.invoke_ci('run-remaining')
        self.assertEqual(0, remaining_result.returncode, remaining_result.stdout + remaining_result.stderr)
        self.assertIn('Running (10320s):', remaining_result.stdout)
        self.assertIn('run-vectors.py', remaining_result.stdout)
        self.assertIn('-class Hexalith.McpCli.Integration.Tests.ProjectsReadQualificationTests', remaining_result.stdout)
        self.assertIn('-class Hexalith.McpCli.Integration.Tests.GatewaySmokeTests', remaining_result.stdout)
        self.assertNotIn('SharedHeadBoundaryTests', remaining_result.stdout)
        self.assertEqual('', remaining_result.stderr)
        final_ci = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('passed', final_ci['result'])
        self.assertIs(True, final_ci['fullLiveAccepted'])
        self.assertEqual('passed', final_ci['boundary']['result'])
        self.assertEqual('passed', final_ci['vectors']['result'])
        self.assertEqual(21, final_ci['vectors']['count'])
        self.assertEqual('passed', final_ci['projects-qualification']['result'])
        self.assertEqual('passed', final_ci['smoke']['result'])
        self.assertEqual(24, len(list((Path(final_ci['output']) / 'runtime-diagnostics').glob('*/result.json'))))
        vector_process = json.loads((Path(final_ci['output']) / 'vectors-process.command.json').read_text())
        self.assertEqual(['--max-workers', '1', '--output'], vector_process['command'][-4:-1])
        raw_output = Path(vector_process['command'][-1])
        self.assertFalse(raw_output.is_relative_to(self.evidence))
        self.assertFalse(raw_output.parent.parent.exists())
        self.assertEqual(str(Path(final_ci['output']) / 'vectors/live-lane.json'), final_ci['vectors']['receipt'])
        boundary_xml = Path(boundary_receipt['cases']['boundary']['testsXml'])
        self.assertEqual(Path(boundary_ci['output']) / 'boundary/tests.xml', boundary_xml)
        self.assertEqual(hashlib.sha256(boundary_xml.read_bytes()).hexdigest(), boundary_receipt['cases']['boundary']['testsXmlSha256'])
        for output, expected in ((Path(boundary_ci['output']) / 'boundary/process.command.json', 960),
                                 (Path(final_ci['output']) / 'vectors-process.command.json', 10320),
                                 (Path(final_ci['output']) / 'projects-qualification/process.command.json', 960),
                                 (Path(final_ci['output']) / 'smoke/process.command.json', 960)):
            self.assertEqual(expected, json.loads(output.read_text())['timeoutSeconds'])

    def test_split_live_phases_refuse_root_drift_before_launching_children(self):
        self.prepare()
        drift = self.root / 'source-drift.json'
        report_path = self.evidence / 'ci-live.json'
        for phase in ('run-boundary', 'run-remaining'):
            if phase == 'run-remaining':
                boundary = self.invoke_ci('run-boundary')
                self.assertEqual(0, boundary.returncode, boundary.stderr)
            prior_report = report_path.read_bytes()
            for mode in ('moved-source', 'dirty-source', 'untracked-source', 'staged-gitlink'):
                with self.subTest(phase=phase, mode=mode):
                    drift.write_text(json.dumps({'source': self.root.name, 'mode': mode}))
                    try:
                        before = len(self.calls())
                        result = self.invoke_ci(phase)
                        self.assertEqual(1, result.returncode)
                        self.assertIn('exact clean McpCli checkout SHA', result.stderr)
                        report = json.loads(report_path.read_text())
                        self.assertEqual('failed', report['result'])
                        self.assertIs(False, report['fullLiveAccepted'])
                        self.assertFalse(any(any(arg.endswith(('run-isolated.py', 'run-vectors.py')) for arg in call)
                                             for call in self.calls()[before:]))
                    finally:
                        drift.unlink()
                        report_path.write_bytes(prior_report)

    def test_split_live_phases_preserve_existing_and_dangling_report_links(self):
        self.prepare()
        report_path = self.evidence / 'ci-live.json'
        target = self.root / 'report-target'
        for phase in ('run-boundary', 'run-remaining'):
            if phase == 'run-remaining':
                boundary = self.invoke_ci('run-boundary')
                self.assertEqual(0, boundary.returncode, boundary.stderr)
            prior_report = report_path.read_bytes()
            for content in (b'owner data\n', None):
                with self.subTest(phase=phase, existing_target=content is not None):
                    if content is not None:
                        target.write_bytes(content)
                    report_path.unlink()
                    report_path.symlink_to(target)
                    try:
                        before = len(self.calls())
                        result = self.invoke_ci(phase)
                        self.assertEqual(1, result.returncode)
                        self.assertIn('ci-live.json report must not be a symbolic link', result.stderr)
                        self.assertEqual(target, report_path.readlink())
                        self.assertEqual(before + 1, len(self.calls()), 'Only the outer fixture timeout should run.')
                        if content is None:
                            self.assertFalse(target.exists())
                        else:
                            self.assertEqual(content, target.read_bytes())
                    finally:
                        report_path.unlink()
                        report_path.write_bytes(prior_report)
                        target.unlink(missing_ok=True)

    def test_run_remaining_rejects_report_swap_after_read_without_clobbering_target(self):
        self.prepare()
        boundary = self.invoke_ci('run-boundary')
        self.assertEqual(0, boundary.returncode, boundary.stderr)
        module = self.ci_module()
        read_receipt = module.read_receipt_bytes
        report_path = self.evidence / 'ci-live.json'
        prior_report = report_path.read_bytes()
        target = self.root / 'report-target'
        target.write_bytes(b'owner data\n')
        for kind in ('symlink', 'hardlink', 'fifo'):
            with self.subTest(kind=kind), contextlib.ExitStack() as cleanup:
                if kind == 'fifo':
                    fifo = self.root / 'report-fifo'
                    os.mkfifo(fifo)
                    # Keep a reader open so a regressed blocking writer returns and fails the assertion.
                    cleanup.callback(os.close, os.open(fifo, os.O_RDONLY | os.O_NONBLOCK))

                def read(path):
                    data = read_receipt(path)
                    if path == report_path:
                        path.unlink()
                        if kind == 'symlink':
                            path.symlink_to(target)
                        elif kind == 'hardlink':
                            path.hardlink_to(target)
                        else:
                            fifo.rename(path)
                    return data

                with patch.object(module, 'read_receipt_bytes', side_effect=read), patch.object(module, 'bounded') as child:
                    with self.assertRaisesRegex(ValueError, r'ci-live\.json report must'):
                        module.run_remaining(self.evidence)
                child.assert_not_called()
                self.assertEqual(b'owner data\n', target.read_bytes())
                if kind == 'symlink':
                    self.assertEqual(target, report_path.readlink())
                elif kind == 'hardlink':
                    self.assertTrue(report_path.samefile(target))
                else:
                    self.assertTrue(report_path.is_fifo())
                report_path.unlink()
                report_path.write_bytes(prior_report)

    def test_preparation_and_boundary_refuse_drift_after_their_children(self):
        module = self.ci_module()
        bounded = module.bounded
        drift = self.root / 'source-drift.json'
        for phase, change in (('prepare', 'moved-source'), ('boundary', 'dirty-source'), ('boundary', 'preparation')):
            with self.subTest(phase=phase, change=change):
                self.fresh_evidence()
                preparation = self.evidence / 'preparation.json'
                if phase == 'boundary':
                    self.prepare()
                else:
                    with patch.dict(os.environ, self.env, clear=True):
                        module.evidence_directory(preparing=True)

                def execute(command, *args, **kwargs):
                    result = bounded(command, *args, **kwargs)
                    if (phase == 'prepare' and any(arg.endswith('bootstrap-runtime.py') for arg in command)
                            or phase == 'boundary' and 'Hexalith.McpCli.Integration.Tests.SharedHeadBoundaryTests' in command):
                        if change == 'preparation':
                            document = json.loads(preparation.read_bytes())
                            document['source_sha'] = 'e' * 40
                            preparation.write_text(json.dumps(document))
                        else:
                            drift.write_text(json.dumps({'source': self.root.name, 'mode': change}))
                    return result

                try:
                    with patch.dict(os.environ, self.env, clear=True), patch.object(module, 'bounded', side_effect=execute):
                        message = 'preparation.json receipt changed' if change == 'preparation' else 'exact clean McpCli checkout SHA'
                        with self.assertRaisesRegex(ValueError, message):
                            (module.prepare if phase == 'prepare' else module.run_boundary)(self.evidence)
                    self.assertFalse((self.evidence / 'boundary-receipt.json').exists())
                    report = json.loads((self.evidence / 'ci-live.json').read_bytes())
                    self.assertIs(False, report['fullLiveAccepted'])
                    if phase == 'prepare':
                        self.assertEqual('failed', json.loads(preparation.read_bytes())['result'])
                        self.assertEqual('not-run', report['result'])
                    else:
                        self.assertEqual('failed', report['result'])
                        self.assertEqual('passed', report['boundary']['result'])
                finally:
                    drift.unlink(missing_ok=True)

    def test_run_remaining_rechecks_root_and_every_sealed_boundary_artifact_after_smoke(self):
        drift = self.root / 'source-drift.json'
        module = self.ci_module()
        bounded = module.bounded
        for artifact_kind, expected in (
                ('testsXml', 'boundary tests.xml artifact changed'),
                ('runtimeReceipt', 'boundary runtime receipt changed'),
                ('outside', 'boundary namespace proof changed'),
                ('seal', 'verified boundary-passed ci-live.json matching boundary-receipt.json is required'),
                ('preparation', 'preparation.json receipt changed'),
                ('drift', 'exact clean McpCli checkout SHA')):
            with self.subTest(artifact=artifact_kind):
                self.fresh_evidence()
                self.prepare()
                boundary = self.invoke_ci('run-boundary')
                self.assertEqual(0, boundary.returncode, boundary.stderr)
                report_path = self.evidence / 'ci-live.json'
                seal = self.evidence / 'boundary-receipt.json'
                case = json.loads(seal.read_text())['cases']['boundary']
                runtime_receipt = Path(case['receipt'])
                boundary_run = runtime_receipt.parent
                artifact = {
                    'testsXml': Path(case['testsXml']),
                    'runtimeReceipt': runtime_receipt,
                    'outside': boundary_run / 'outside.json',
                    'seal': seal,
                    'preparation': self.evidence / 'preparation.json',
                    'drift': drift,
                }[artifact_kind]
                content = artifact.read_bytes() if artifact != drift else None

                def execute(command, *args, **kwargs):
                    result = bounded(command, *args, **kwargs)
                    if 'Hexalith.McpCli.Integration.Tests.GatewaySmokeTests' in command:
                        artifact.write_bytes(content + b' ' if content is not None else
                                             json.dumps({'source': self.root.name, 'mode': 'moved-source'}).encode())
                    return result

                try:
                    with patch.dict(os.environ, self.env, clear=True), patch.object(module, 'bounded', side_effect=execute):
                        with self.assertRaisesRegex(ValueError, expected):
                            module.run_remaining(self.evidence)
                    report = json.loads(report_path.read_text())
                    self.assertEqual('failed', report['result'])
                    self.assertIs(False, report['fullLiveAccepted'])
                    self.assertEqual('passed', report['vectors']['result'])
                    self.assertEqual('passed', report['smoke']['result'])
                    self.assertIn(expected, report['error'])
                finally:
                    if content is None:
                        artifact.unlink(missing_ok=True)

    def test_run_remaining_attempts_smoke_after_failed_vector_receipt_read(self):
        module = self.ci_module()
        read_receipt = module.read_receipt_bytes

        for mode in ('unreadable', 'nested', 'oversized'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                boundary = self.invoke_ci('run-boundary')
                self.assertEqual(0, boundary.returncode, boundary.stderr)
                report_path = self.evidence / 'ci-live.json'

                def read(path):
                    if path.name == 'live-lane.json':
                        if mode == 'unreadable':
                            raise PermissionError('fixture denied reading the vector receipt')
                        if mode == 'nested':
                            depth = sys.getrecursionlimit() + 20
                            path.write_bytes(b'[' * depth + b']' * depth)
                        else:
                            path.write_bytes(b' ' * (module.COMMAND_CHANNEL_LIMIT + 1))
                    return read_receipt(path)

                with patch.dict(os.environ, {**self.env, 'FIXTURE_MODE': 'vector-exit'}, clear=True), \
                        patch.object(module, 'read_receipt_bytes', side_effect=read):
                    with self.assertRaisesRegex(RuntimeError, r'run-vectors\.py .* exited 19'):
                        module.run_remaining(self.evidence)
                report = json.loads(report_path.read_bytes())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertIn('exited 19', report['vectors']['error'])
                self.assertIn(str(Path(report['output']) / 'vectors-process.stdout.txt'), report['vectors']['error'])
                self.assertNotIn('.mcpcli-live-stage-', report['vectors']['error'])
                self.assertNotIn('denied reading', report['error'])
                self.assertEqual('passed', report['smoke']['result'])

    def test_run_remaining_preserves_primary_failure_when_copying_diagnostics_fails(self):
        module = self.ci_module()
        secondary = PermissionError('fixture diagnostics copying failed')

        for mode in ('vector-exit', ''):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                boundary = self.invoke_ci('run-boundary')
                self.assertEqual(0, boundary.returncode, boundary.stderr)
                report_path = self.evidence / 'ci-live.json'
                with patch.dict(os.environ, {**self.env, 'FIXTURE_MODE': mode}, clear=True), \
                        patch.object(module, 'copy_diagnostics', side_effect=secondary):
                    if mode:
                        with self.assertRaisesRegex(RuntimeError, r'run-vectors\.py .* exited 19'):
                            module.run_remaining(self.evidence)
                    else:
                        with self.assertRaises(PermissionError) as raised:
                            module.run_remaining(self.evidence)
                        self.assertIs(secondary, raised.exception)
                report = json.loads(report_path.read_bytes())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertEqual('passed', report['smoke']['result'])
                if mode:
                    self.assertIn('exited 19', report['error'])
                    self.assertEqual(f'PermissionError: {secondary}', report['diagnosticsError'])
                else:
                    self.assertEqual(f'PermissionError: {secondary}', report['error'])

    def test_run_boundary_preserves_primary_failure_when_copying_diagnostics_fails(self):
        self.prepare()
        module = self.ci_module()
        primary = RuntimeError('fixture boundary case failed')
        secondary = PermissionError('fixture diagnostics copying failed')
        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(module, 'execute_independent_cases', side_effect=primary), \
                patch.object(module, 'copy_diagnostics', side_effect=secondary), \
                patch.object(module, 'redact_generation', wraps=module.redact_generation) as redact:
            with self.assertRaises(RuntimeError) as raised:
                module.run_boundary(self.evidence)
        self.assertIs(primary, raised.exception)
        report = json.loads((self.evidence / 'ci-live.json').read_bytes())
        self.assertEqual('failed', report['result'])
        self.assertIs(False, report['fullLiveAccepted'])
        self.assertEqual(f'RuntimeError: {primary}', report['error'])
        self.assertEqual(f'PermissionError: {secondary}', report['diagnosticsError'])
        redact.assert_called_once()
        self.assertFalse(redact.call_args.args[0].is_relative_to(self.evidence))
        self.assertFalse((self.evidence / 'boundary-receipt.json').exists())

    def test_run_boundary_failure_writes_no_boundary_receipt(self):
        self.prepare()
        result = self.invoke_ci('run-boundary', 'skipped-boundary')
        self.assertNotEqual(0, result.returncode)
        receipt = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertIs(False, receipt['fullLiveAccepted'])
        self.assertFalse((self.evidence / 'boundary-receipt.json').exists())

    def test_run_boundary_refuses_existing_receipt_or_runs_including_dangling_symlinks(self):
        prepared = self.prepare()
        receipt_path = self.evidence / 'boundary-receipt.json'
        runs_path = Path(prepared['runtime']) / 'runs'
        for mode, expected_error in (
                ('existing-receipt', 'without an existing boundary receipt'),
                ('dangling-receipt-symlink', 'without an existing boundary receipt'),
                ('existing-runs', 'fresh prepared runtime with no previous runs'),
                ('dangling-runs-symlink', 'fresh prepared runtime with no previous runs')):
            with self.subTest(mode=mode):
                try:
                    if mode == 'existing-receipt':
                        receipt_path.write_text('{}')
                    elif mode == 'dangling-receipt-symlink':
                        receipt_path.symlink_to(self.root / 'missing-boundary-receipt.json')
                    elif mode == 'existing-runs':
                        runs_path.mkdir()
                    elif mode == 'dangling-runs-symlink':
                        runs_path.symlink_to(self.root / 'missing-runs-dir')
                    prior_report = (self.evidence / 'ci-live.json').read_bytes()
                    before_calls = len(self.calls())
                    result = self.invoke_ci('run-boundary')
                finally:
                    if receipt_path.is_symlink() or receipt_path.exists():
                        receipt_path.unlink()
                    if runs_path.is_symlink():
                        runs_path.unlink()
                    elif runs_path.is_dir():
                        shutil.rmtree(runs_path)
                self.assertEqual(1, result.returncode)
                report_bytes = (self.evidence / 'ci-live.json').read_bytes()
                if mode in ('existing-receipt', 'dangling-receipt-symlink'):
                    self.assertEqual('', result.stdout)
                    self.assertEqual('Live CI failed: ValueError: CI requires a fresh prepared evidence directory without an existing boundary receipt.\n',
                                     result.stderr)
                    self.assertEqual(prior_report, report_bytes)
                else:
                    self.assertIn(expected_error, result.stderr)
                    report = json.loads(report_bytes)
                    self.assertEqual('failed', report['result'])
                    self.assertIs(False, report['fullLiveAccepted'])
                self.assertFalse(any(any(value.endswith(('run-isolated.py', 'run-vectors.py')) for value in call)
                                     for call in self.calls()[before_calls:]))

    def test_boundary_verification_checks_namespace_file_before_reading_ownership(self):
        prepared = self.prepare()
        boundary = self.invoke_ci('run-boundary')
        self.assertEqual(0, boundary.returncode, boundary.stdout + boundary.stderr)
        report = json.loads((self.evidence / 'ci-live.json').read_text())
        receipt = json.loads((self.evidence / 'boundary-receipt.json').read_text())
        outside = Path(receipt['cases']['boundary']['receipt']).with_name('outside.json')
        sibling = outside.with_name('namespace-fixture.json')
        outside.rename(sibling)
        outside.symlink_to(sibling)

        with patch.object(ci, 'require_owned') as require_owned:
            with self.assertRaisesRegex(ValueError, r'^The boundary namespace proof must be a regular file: boundary\.$'):
                ci.verify_boundary_receipt(self.evidence, prepared, receipt['preparationSha256'], Path(prepared['runtime']),
                                           prepared['ownershipId'], report)
        require_owned.assert_not_called()

    def test_run_remaining_fails_closed_on_missing_tampered_or_drifted_state(self):
        prepared = self.prepare()
        boundary_result = self.invoke_ci('run-boundary')
        self.assertEqual(0, boundary_result.returncode, boundary_result.stderr)
        ci_live_path = self.evidence / 'ci-live.json'
        receipt_path = self.evidence / 'boundary-receipt.json'
        prep_path = self.evidence / 'preparation.json'
        original_ci_live = ci_live_path.read_bytes()
        original_receipt = receipt_path.read_bytes()
        original_prep = prep_path.read_bytes()
        boundary_receipt = json.loads(original_receipt.decode('utf-8'))
        tests_xml_path = Path(boundary_receipt['cases']['boundary']['testsXml'])
        runtime_receipt_path = Path(boundary_receipt['cases']['boundary']['receipt'])
        outside_path = runtime_receipt_path.parent / 'outside.json'
        original_tests_xml = tests_xml_path.read_bytes()
        original_runtime_receipt = runtime_receipt_path.read_bytes()
        original_outside = outside_path.read_bytes()
        gateway = self.root / 'tests/Hexalith.McpCli.EventStoreGateway.TestHost/bin/Release/net11.0/Hexalith.EventStore.Gateway.dll'
        original_gateway = gateway.read_bytes()
        module = self.ci_module()
        runs_dir = Path(prepared['runtime']) / 'runs'
        expected_run_names = {path.name for path in runs_dir.iterdir()}

        def sync_ci_live_digest(raw: bytes) -> None:
            ci_doc = json.loads(original_ci_live.decode('utf-8'))
            ci_doc['boundaryReceipt']['sha256'] = hashlib.sha256(raw).hexdigest()
            ci_live_path.write_text(json.dumps(ci_doc, indent=2) + '\n')

        cases = (
            ('missing-receipt', 'Verified boundary-receipt.json is required'),
            ('missing-ci-live', 'verified boundary-passed ci-live.json matching boundary-receipt.json is required'),
            ('non-boundary-ci-live', 'verified boundary-passed ci-live.json matching boundary-receipt.json is required'),
            ('tampered-field-prior-digest', 'verified boundary-passed ci-live.json matching boundary-receipt.json is required'),
            ('tampered-content-sha256', 'content hash does not match its fields'),
            ('tampered-metadata-recomputed-hash', 'metadata does not match the current prepared evidence'),
            ('tampered-tests-xml', 'boundary tests.xml artifact changed or is missing'),
            ('tampered-runtime-receipt', 'boundary runtime receipt changed after run-boundary'),
            ('tampered-outside-json', 'boundary namespace proof changed after run-boundary'),
            ('tampered-preparation-json', 'metadata does not match the current prepared evidence'),
            ('symlinked-boundary-receipt', 'Verified boundary-receipt.json is required'),
            ('symlinked-tests-xml', 'boundary tests.xml artifact must be a regular file'),
            ('extra-runtime', 'fresh prepared runtime containing only the verified boundary run'),
            ('post-conformance-drift', 'Deployed EventStore binary differs from its archive'),
            ('smoke-reuses-boundary-receipt', 'Independent cases reused an isolated runtime receipt.'),
        )
        for defect, expected_stderr in cases:
            with self.subTest(defect=defect):
                symlink_target = self.root / f'symlink-target-{defect}'
                try:
                    if defect == 'missing-receipt':
                        receipt_path.unlink()
                    elif defect == 'missing-ci-live':
                        ci_live_path.unlink()
                    elif defect == 'non-boundary-ci-live':
                        ci_doc = json.loads(original_ci_live.decode('utf-8'))
                        ci_doc['result'] = 'failed'
                        ci_live_path.write_text(json.dumps(ci_doc))
                    elif defect == 'tampered-field-prior-digest':
                        doc = json.loads(original_receipt.decode('utf-8'))
                        doc['result'] = 'tampered'
                        receipt_path.write_text(json.dumps(doc))
                    elif defect == 'tampered-content-sha256':
                        doc = json.loads(original_receipt.decode('utf-8'))
                        doc['result'] = 'tampered'
                        raw = (json.dumps(doc, indent=2) + '\n').encode('utf-8')
                        receipt_path.write_bytes(raw)
                        sync_ci_live_digest(raw)
                    elif defect == 'tampered-metadata-recomputed-hash':
                        doc = json.loads(original_receipt.decode('utf-8'))
                        doc['ownershipId'] = '0' * 32
                        payload = {k: v for k, v in doc.items() if k != 'contentSha256'}
                        doc['contentSha256'] = module.canonical_digest(payload)
                        raw = (json.dumps(doc, indent=2) + '\n').encode('utf-8')
                        receipt_path.write_bytes(raw)
                        sync_ci_live_digest(raw)
                    elif defect == 'tampered-tests-xml':
                        tests_xml_path.write_text('<assemblies />')
                    elif defect == 'tampered-runtime-receipt':
                        runtime_receipt_path.write_bytes(original_runtime_receipt + b' ')
                    elif defect == 'tampered-outside-json':
                        outside_path.write_bytes(original_outside + b' ')
                    elif defect == 'tampered-preparation-json':
                        prep_path.write_bytes(original_prep + b' ')
                    elif defect == 'symlinked-boundary-receipt':
                        symlink_target.write_bytes(original_receipt)
                        receipt_path.unlink()
                        receipt_path.symlink_to(symlink_target)
                    elif defect == 'symlinked-tests-xml':
                        symlink_target.write_bytes(original_tests_xml)
                        tests_xml_path.unlink()
                        tests_xml_path.symlink_to(symlink_target)
                    elif defect == 'extra-runtime':
                        (runs_dir / 'unexpected').mkdir()
                    elif defect == 'post-conformance-drift':
                        gateway.write_bytes(b'mutated-during-conformance')
                    before_calls = len(self.calls())
                    mode = 'reused-independent-receipt' if defect == 'smoke-reuses-boundary-receipt' else ''
                    remaining = self.invoke_ci('run-remaining', mode)
                finally:
                    if receipt_path.is_symlink():
                        receipt_path.unlink()
                    receipt_path.write_bytes(original_receipt)
                    if tests_xml_path.is_symlink():
                        tests_xml_path.unlink()
                    tests_xml_path.write_bytes(original_tests_xml)
                    if runs_dir.is_dir():
                        runtime_receipt_path.write_bytes(original_runtime_receipt)
                        outside_path.write_bytes(original_outside)
                        for child in list(runs_dir.iterdir()):
                            if child.name not in expected_run_names:
                                shutil.rmtree(child, ignore_errors=True)
                    prep_path.write_bytes(original_prep)
                    gateway.write_bytes(original_gateway)
                    symlink_target.unlink(missing_ok=True)
                    final_ci = json.loads(ci_live_path.read_text())
                    ci_live_path.write_bytes(original_ci_live)
                self.assertNotEqual(0, remaining.returncode)
                self.assertIn(expected_stderr, remaining.stderr)
                self.assertEqual('failed', final_ci['result'])
                self.assertIs(False, final_ci['fullLiveAccepted'])
                if defect == 'smoke-reuses-boundary-receipt':
                    self.assertFalse(Path(prepared['privateDirectory']).exists())
                else:
                    self.assertFalse(any(any(value.endswith('run-vectors.py') for value in call)
                                         for call in self.calls()[before_calls:]))

    def test_fail_fast_vectors_surface_skipped_summary_and_still_run_smoke(self):
        for invocation in ('run-ci.sh', 'run-remaining'):
            with self.subTest(invocation=invocation):
                self.fresh_evidence()
                self.prepare()
                if invocation == 'run-remaining':
                    boundary = self.invoke_ci('run-boundary')
                    self.assertEqual(0, boundary.returncode, boundary.stderr)
                    result = self.invoke_ci('run-remaining', 'fail-fast-vectors')
                else:
                    result = self.invoke('run-ci.sh', 'fail-fast-vectors')
                self.assertNotEqual(0, result.returncode)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertIs(False, receipt['fullLiveAccepted'])
                self.assertEqual('passed', receipt['smoke']['result'])
                self.assertEqual(2, len(receipt['vectors']['failures']))
                self.assertEqual(19, len(receipt['vectors']['skippedFailFast']))
                self.assertEqual('reached --max-failures 2 after sample.operation-01', receipt['vectors']['failFastReason'])
                self.assertIn('failed Operations: sample.operation-00, sample.operation-01', result.stderr)
                self.assertIn('skipped-fail-fast Operations (19):', result.stderr)
                self.assertIn('fail-fast reason: reached --max-failures 2 after sample.operation-01', result.stderr)

    def test_forged_fail_fast_lane_cannot_grant_acceptance(self):
        for mode in ('forged-fail-fast-passed', 'forged-fail-fast-flag-only', 'forged-fail-fast-nonbool',
                     'forged-skipped-only', 'forged-skipped-bool'):
            with self.subTest(mode=mode):
                self.fresh_evidence()
                self.prepare()
                result = self.invoke('run-ci.sh', mode)
                self.assertNotEqual(0, result.returncode)
                receipt = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertIs(False, receipt['fullLiveAccepted'])
                self.assertEqual('passed', receipt['smoke']['result'])
                self.assertIn('Complete current passing evidence for every approved live vector is required', result.stderr)

    def test_standalone_run_refuses_root_drift_on_entry_and_exit(self):
        self.prepare()
        drift = self.root / 'source-drift.json'
        report_path = self.evidence / 'ci-live.json'
        prior_report = report_path.read_bytes()
        for mode in ('moved-source', 'dirty-source', 'untracked-source', 'staged-gitlink'):
            with self.subTest(stage='entry', mode=mode):
                drift.write_text(json.dumps({'source': self.root.name, 'mode': mode}))
                try:
                    before = len(self.calls())
                    result = self.invoke('run-ci.sh')
                    self.assertEqual(1, result.returncode)
                    self.assertIn('exact clean McpCli checkout SHA', result.stderr)
                    report = json.loads(report_path.read_bytes())
                    self.assertEqual('failed', report['result'])
                    self.assertIs(False, report['fullLiveAccepted'])
                    self.assertFalse(any(any(arg.endswith(('run-isolated.py', 'run-vectors.py')) for arg in call)
                                         for call in self.calls()[before:]))
                finally:
                    drift.unlink(missing_ok=True)
                    report_path.write_bytes(prior_report)

        module = self.ci_module()
        bounded = module.bounded
        for mode, expected in (
                ('moved-source', 'exact clean McpCli checkout SHA'),
                ('dirty-source', 'exact clean McpCli checkout SHA'),
                ('preparation', 'preparation.json receipt changed')):
            with self.subTest(stage='exit', mode=mode):
                self.fresh_evidence()
                self.prepare()
                report_path = self.evidence / 'ci-live.json'
                prep_path = self.evidence / 'preparation.json'
                original_prep = prep_path.read_bytes()

                def execute(command, *args, **kwargs):
                    result = bounded(command, *args, **kwargs)
                    if 'Hexalith.McpCli.Integration.Tests.GatewaySmokeTests' in command:
                        if mode == 'preparation':
                            prep_path.write_bytes(original_prep + b' ')
                        else:
                            drift.write_text(json.dumps({'source': self.root.name, 'mode': mode}))
                    return result

                try:
                    with patch.dict(os.environ, self.env, clear=True), patch.object(module, 'bounded', side_effect=execute):
                        with self.assertRaisesRegex(ValueError, expected):
                            module.run(self.evidence)
                    report = json.loads(report_path.read_bytes())
                    self.assertEqual('failed', report['result'])
                    self.assertIs(False, report['fullLiveAccepted'])
                    self.assertEqual('passed', report['smoke']['result'])
                    self.assertIn(expected, report['error'])
                finally:
                    drift.unlink(missing_ok=True)

    def test_finally_isolates_diagnostics_and_redaction_and_preserves_errors_across_all_run_modes(self):
        secret = 'fixture-secret-token-value'
        for phase in ('run', 'run-boundary', 'run-remaining'):
            for scenario in ('success-copy-fails', 'primary-error-copy-fails',
                             'primary-error-copy-sigterm', 'primary-error-copy-interrupt'):
                with self.subTest(phase=phase, scenario=scenario):
                    self.fresh_evidence()
                    self.prepare()
                    if phase == 'run-remaining':
                        boundary = self.invoke_ci('run-boundary')
                        self.assertEqual(0, boundary.returncode, boundary.stderr)
                    module = self.ci_module()
                    bounded = module.bounded
                    primary = RuntimeError(f'fixture {phase} primary failure')
                    secondary = (
                        PermissionError('fixture diagnostics copy failed')
                        if scenario in ('success-copy-fails', 'primary-error-copy-fails')
                        else SystemExit(143) if scenario == 'primary-error-copy-sigterm'
                        else KeyboardInterrupt('fixture interrupt')
                    )
                    injected_xml: list[Path] = []

                    def execute_with_secret(command, *args, **kwargs):
                        result = bounded(command, *args, **kwargs)
                        if '-result-xml' in command:
                            xml_path = Path(command[command.index('-result-xml') + 1])
                            xml_path.write_text(xml_path.read_text() + f'<!-- {secret} -->')
                            injected_xml.append(xml_path)
                        if scenario != 'success-copy-fails':
                            target_class = (
                                'Hexalith.McpCli.Integration.Tests.SharedHeadBoundaryTests'
                                if phase == 'run-boundary'
                                else 'Hexalith.McpCli.Integration.Tests.GatewaySmokeTests'
                            )
                            if target_class in command:
                                raise primary
                        return result

                    entry = {'run': module.run, 'run-boundary': module.run_boundary,
                             'run-remaining': module.run_remaining}[phase]
                    env = {**self.env, 'MCPCLI_LIVE_TOKEN': secret}
                    expected_primary = f'independent {"boundary" if phase == "run-boundary" else "smoke"} failed: {primary}'
                    with patch.dict(os.environ, env, clear=True), \
                            patch.object(module, 'bounded', side_effect=execute_with_secret), \
                            patch.object(module, 'copy_diagnostics', side_effect=secondary), \
                            patch.object(module, 'redact_generation', wraps=module.redact_generation) as redact:
                        if scenario == 'primary-error-copy-fails':
                            with self.assertRaises(RuntimeError) as raised:
                                entry(self.evidence)
                            self.assertEqual(expected_primary, str(raised.exception))
                        else:
                            with self.assertRaises(type(secondary)) as raised:
                                entry(self.evidence)
                            self.assertIs(secondary, raised.exception)

                    report = json.loads((self.evidence / 'ci-live.json').read_bytes())
                    self.assertEqual('failed', report['result'])
                    self.assertIs(False, report['fullLiveAccepted'])
                    redact.assert_called_once()
                    staging = redact.call_args.args[0]
                    self.assertFalse(staging.is_relative_to(self.evidence))
                    self.assertTrue(injected_xml)
                    for xml_path in injected_xml:
                        retained = Path(report['output']) / xml_path.relative_to(staging)
                        self.assertNotIn(secret, retained.read_text())
                    if scenario == 'success-copy-fails':
                        self.assertEqual(f'PermissionError: {secondary}', report['error'])
                        self.assertNotIn('diagnosticsError', report)
                    else:
                        self.assertEqual(f'RuntimeError: {expected_primary}', report['error'])
                        self.assertEqual(f'{type(secondary).__name__}: {secondary}', report['diagnosticsError'])
                    if phase == 'run-boundary':
                        self.assertFalse((self.evidence / 'boundary-receipt.json').exists())

    def test_final_acceptance_rechecks_each_seal_and_source_after_provenance(self):
        for phase in ('run', 'run-remaining'):
            for drift in ('evidence', 'source'):
                with self.subTest(phase=phase, drift=drift):
                    self.fresh_evidence()
                    self.prepare()
                    seal_input = self.evidence / 'preparation.json'
                    expected = 'The preparation.json receipt changed during the live phase.'
                    if phase == 'run-remaining':
                        boundary = self.invoke_ci('run-boundary')
                        self.assertEqual(0, boundary.returncode, boundary.stderr)
                        seal = json.loads((self.evidence / ci.BOUNDARY_RECEIPT_FILE).read_bytes())
                        seal_input = Path(seal['cases']['boundary']['testsXml'])
                        expected = 'The boundary tests.xml artifact changed or is missing: boundary.'
                    source_drift = self.root / 'source-drift.json'
                    if drift == 'source':
                        expected = 'source drift is refused'
                    module = self.ci_module()
                    provenance = module.require_prepared_provenance
                    redact = module.redact_generation
                    redacted = False

                    def complete_redaction(generation, **identity):
                        nonlocal redacted
                        redact(generation, **identity)
                        redacted = True

                    def drift_in_final_provenance(*args):
                        result = provenance(*args)
                        if redacted:
                            if drift == 'source':
                                source_drift.write_text(json.dumps({'source': self.root.name, 'mode': 'dirty-source'}))
                            else:
                                seal_input.write_bytes(seal_input.read_bytes() + b'\n')
                        return result

                    entry = module.run if phase == 'run' else module.run_remaining
                    try:
                        with patch.dict(os.environ, self.env, clear=True), \
                                patch.object(module, 'redact_generation', side_effect=complete_redaction), \
                                patch.object(module, 'require_prepared_provenance', side_effect=drift_in_final_provenance), \
                                self.assertRaisesRegex(ValueError, re.escape(expected)):
                            entry(self.evidence)
                        report = json.loads((self.evidence / 'ci-live.json').read_bytes())
                        self.assertEqual('failed', report['result'])
                        self.assertIs(False, report['fullLiveAccepted'])
                        self.assertIn(expected, report['error'])
                        self.assertEqual('passed', report['smoke']['result'])
                    finally:
                        source_drift.unlink(missing_ok=True)

    def test_boundary_redaction_retries_or_withholds_raw_artifacts_without_passing(self):
        canary = 'fixture-boundary-retry-canary'
        for persistent in (False, True):
            with self.subTest(persistent=persistent):
                self.fresh_evidence()
                self.prepare()
                module = self.ci_module()
                bounded = module.bounded
                redact = module.redact_generation
                attempts = []

                def write_unredacted_child(command, *args, **kwargs):
                    result = bounded(command, *args, **kwargs)
                    if '-result-xml' in command:
                        path = Path(command[command.index('-result-xml') + 1])
                        path.write_text(path.read_text() + f'<!-- {canary} -->')
                    return result

                def fail_redaction(generation, **identity):
                    attempts.append(generation)
                    self.assertFalse(generation.is_relative_to(self.evidence))
                    if len(attempts) == 1 or persistent:
                        self.assertIn(canary, (generation / 'boundary/tests.xml').read_text())
                        raise PermissionError('synthetic redaction failure')
                    redact(generation, **identity)

                with patch.dict(os.environ, {**self.env, 'MCPCLI_LIVE_TOKEN': canary}, clear=True), \
                        patch.object(module, 'bounded', side_effect=write_unredacted_child), \
                        patch.object(module, 'redact_generation', side_effect=fail_redaction), \
                        self.assertRaisesRegex(PermissionError, 'synthetic redaction failure'):
                    module.run_boundary(self.evidence)
                report = json.loads((self.evidence / 'ci-live.json').read_bytes())
                generation = self.evidence / report['runId']
                self.assertEqual(2, len(attempts))
                self.assertEqual(attempts[0], attempts[1])
                self.assertFalse(attempts[0].parent.exists())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertIn('synthetic redaction failure', report['error'])
                self.assertFalse((self.evidence / ci.BOUNDARY_RECEIPT_FILE).exists())
                if persistent:
                    self.assertFalse(generation.exists())
                    self.assertIn('Additional diagnostics failure: PermissionError', report['error'])
                    self.assertEqual([], list(self.evidence.parent.glob('.mcpcli-live-stage-*')))
                else:
                    self.assertNotIn(canary, (generation / 'boundary/tests.xml').read_text())

    def test_copy_cancellation_survives_redaction_failure_in_both_full_run_modes(self):
        for phase in ('run', 'run-remaining'):
            with self.subTest(phase=phase):
                self.fresh_evidence()
                self.prepare()
                if phase == 'run-remaining':
                    boundary = self.invoke_ci('run-boundary')
                    self.assertEqual(0, boundary.returncode, boundary.stderr)
                module = self.ci_module()
                interruption = SystemExit(143) if phase == 'run' else KeyboardInterrupt()
                redact_error = PermissionError('synthetic later redaction failure')
                entry = module.run if phase == 'run' else module.run_remaining
                with patch.dict(os.environ, self.env, clear=True), \
                        patch.object(module, 'copy_diagnostics', side_effect=interruption), \
                        patch.object(module, 'redact_generation', side_effect=redact_error) as redact, \
                        self.assertRaises(type(interruption)) as raised:
                    entry(self.evidence)
                self.assertIs(interruption, raised.exception)
                self.assertIs(redact_error, raised.exception.__cause__)
                report = json.loads((self.evidence / 'ci-live.json').read_bytes())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertIn(type(interruption).__name__, report['error'])
                self.assertIn(str(redact_error), report['error'])
                redact.assert_called_once()
                self.assertFalse(redact.call_args.args[0].is_relative_to(self.evidence))
                self.assertFalse((self.evidence / report['runId']).exists())

    def test_interruption_after_final_report_replacement_publishes_refusal_in_all_modes(self):
        for phase in ('run-boundary', 'run', 'run-remaining'):
            with self.subTest(phase=phase):
                self.fresh_evidence()
                self.prepare()
                seal_path = self.evidence / ci.BOUNDARY_RECEIPT_FILE
                report_path = self.evidence / 'ci-live.json'
                predecessor_receipt = None
                if phase == 'run-remaining':
                    boundary = self.invoke_ci('run-boundary')
                    self.assertEqual(0, boundary.returncode, boundary.stderr)
                    predecessor_receipt = seal_path.read_bytes()
                module = self.ci_module()
                replace = Path.replace
                publications = []

                def interrupt_after_replace(staged, destination):
                    result = replace(staged, destination)
                    if destination == report_path:
                        published = json.loads(result.read_bytes())
                        publications.append(published['result'])
                        if published['result'] in ('passed', 'boundary-passed'):
                            raise SystemExit(143)
                    return result

                entry = {'run': module.run, 'run-boundary': module.run_boundary,
                         'run-remaining': module.run_remaining}[phase]
                with patch.dict(os.environ, self.env, clear=True), \
                        patch.object(Path, 'replace', interrupt_after_replace), \
                        self.assertRaises(SystemExit) as raised:
                    entry(self.evidence)
                self.assertEqual(143, raised.exception.code)
                success = 'boundary-passed' if phase == 'run-boundary' else 'passed'
                self.assertEqual(['running', success, 'failed'], publications)
                report = json.loads(report_path.read_bytes())
                self.assertEqual('failed', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])
                self.assertEqual('SystemExit: 143', report['error'])
                if predecessor_receipt is None:
                    self.assertNotIn('boundaryReceipt', report)
                    self.assertFalse(seal_path.exists())
                else:
                    self.assertEqual(predecessor_receipt, seal_path.read_bytes())

    def test_failed_final_report_publication_preserves_the_active_failure_in_all_modes(self):
        for phase in ('run-boundary', 'run', 'run-remaining'):
            with self.subTest(phase=phase):
                self.fresh_evidence()
                self.prepare()
                if phase == 'run-remaining':
                    boundary = self.invoke_ci('run-boundary')
                    self.assertEqual(0, boundary.returncode, boundary.stderr)
                module = self.ci_module()
                report_path = self.evidence / 'ci-live.json'
                primary = RuntimeError('fixture phase failure')
                publication = PermissionError('synthetic final report write failure')
                real_save = module.save_live_report
                attempted = []

                def publish(evidence, report):
                    attempted.append(report['result'])
                    if report['result'] == 'failed':
                        raise publication
                    real_save(evidence, report)

                def execute_failure(*args, **kwargs):
                    if phase != 'run-boundary':
                        kwargs['report']['vectors'] = {'result': 'failed', 'error': 'synthetic vector failure'}
                    raise primary

                entry = {'run': module.run, 'run-boundary': module.run_boundary,
                         'run-remaining': module.run_remaining}[phase]
                failure_point = 'execute_independent_cases' if phase == 'run-boundary' else 'execute_vectors_and_post_cases'
                with patch.dict(os.environ, self.env, clear=True), \
                        patch.object(module, failure_point, side_effect=execute_failure), \
                        patch.object(module, 'save_live_report', side_effect=publish), \
                        self.assertRaises(RuntimeError) as raised:
                    entry(self.evidence)
                if phase == 'run-boundary':
                    self.assertIs(primary, raised.exception)
                else:
                    missing = ', '.join(name for name, _, _ in module.POST_VECTOR_CASES)
                    self.assertEqual(f'synthetic vector failure; independent {missing} failed: {primary}',
                                     str(raised.exception))
                    self.assertIs(primary, raised.exception.__cause__)
                self.assertEqual([f'Unable to publish final live report: PermissionError: {publication}'],
                                 raised.exception.__notes__)
                self.assertEqual(['running', 'failed'], attempted)
                report = json.loads(report_path.read_bytes())
                self.assertEqual('running', report['result'])
                self.assertIs(False, report['fullLiveAccepted'])

    def test_failed_final_report_publication_does_not_mask_active_control_exit(self):
        module = self.ci_module()
        primary = SystemExit(143)
        canary = 'fixture-control-publication-secret-token'
        publication = PermissionError(f'synthetic report failure with {canary}')
        with patch.dict(os.environ, {**self.env, 'MCPCLI_LIVE_TOKEN': canary}, clear=True), \
                patch.object(module, 'load_prepared_context', side_effect=primary), \
                patch.object(module, 'save_live_report', side_effect=[None, publication]), \
                self.assertRaises(SystemExit) as raised:
            module.run(self.evidence)
        self.assertIs(primary, raised.exception)
        self.assertEqual(143, raised.exception.code)
        self.assertEqual(['Unable to publish final live report: PermissionError: synthetic report failure with [REDACTED]'],
                         raised.exception.__notes__)

    def test_final_report_publication_failure_without_a_primary_or_with_cancellation_propagates(self):
        module = self.ci_module()
        report = {'result': 'failed', 'fullLiveAccepted': False}
        for primary, publication in ((None, PermissionError('standalone publication failure')),
                                      (RuntimeError('fixture phase failure'), SystemExit(143))):
            with self.subTest(primary=primary, publication=publication):
                with patch.object(module, 'save_live_report', side_effect=publication), \
                        self.assertRaises(type(publication)) as raised:
                    module.publish_final_live_report(self.evidence, report, active_failure=primary)
                self.assertIs(publication, raised.exception)

    def test_live_cli_prints_the_original_failure_then_a_sanitized_publication_note(self):
        module = self.ci_module()
        canary = 'fixture-publication-note-secret-token'
        primary = RuntimeError('fixture phase failure')
        publication = PermissionError(f'synthetic report failure with {canary}')
        stderr = io.StringIO()
        with patch.dict(os.environ, {**self.env, 'MCPCLI_LIVE_TOKEN': canary}, clear=True), \
                patch.object(sys, 'argv', [str(module.__file__), 'run']), \
                patch.object(module.signal, 'signal'), \
                patch.object(module, 'evidence_directory', return_value=self.evidence), \
                patch.object(module, 'load_prepared_context', side_effect=primary), \
                patch.object(module, 'save_live_report', side_effect=[None, publication]), \
                contextlib.redirect_stderr(stderr):
            self.assertEqual(1, module.main())
        self.assertEqual([
            'Live CI failed: RuntimeError: fixture phase failure',
            'Unable to publish final live report: PermissionError: synthetic report failure with [REDACTED]',
        ], stderr.getvalue().splitlines())
        self.assertNotIn(canary, stderr.getvalue())

    def test_final_report_publication_preserves_primary_when_note_cannot_be_rendered(self):
        module = self.ci_module()
        report = {'result': 'failed', 'fullLiveAccepted': False}

        class UnrenderablePublicationFailure(PermissionError):
            def __str__(self):
                raise ValueError('synthetic exception formatting failure')

        for publication, redaction_error in ((UnrenderablePublicationFailure(), None),
                                             (PermissionError('synthetic publication error'), ValueError('redaction'))):
            with self.subTest(publication_type=type(publication).__name__):
                primary = RuntimeError('fixture phase failure')
                with patch.object(module, 'save_live_report', side_effect=publication), \
                        patch.object(module, 'sanitized', side_effect=redaction_error):
                    module.publish_final_live_report(self.evidence, report, active_failure=primary)
                self.assertEqual(['Unable to publish final live report: [Details unavailable]'], primary.__notes__)

        control = SystemExit(143)
        with patch.object(module, 'save_live_report', side_effect=PermissionError('synthetic publication error')), \
                patch.object(module, 'sanitized', side_effect=control), \
                self.assertRaises(SystemExit) as raised:
            module.publish_final_live_report(self.evidence, report, active_failure=RuntimeError('fixture phase failure'))
        self.assertIs(control, raised.exception)

    def test_live_cli_redacts_an_unterminated_primary_and_publication_note_separately(self):
        module = self.ci_module()
        primary = RuntimeError('fixture phase failure {"PrivateKey": "unterminated-fixture-value')
        publication = PermissionError('synthetic report write failure')
        stderr = io.StringIO()
        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(sys, 'argv', [str(module.__file__), 'run']), \
                patch.object(module.signal, 'signal'), \
                patch.object(module, 'evidence_directory', return_value=self.evidence), \
                patch.object(module, 'load_prepared_context', side_effect=primary), \
                patch.object(module, 'save_live_report', side_effect=[None, publication]), \
                contextlib.redirect_stderr(stderr):
            self.assertEqual(1, module.main())
        self.assertEqual([
            'Live CI failed: RuntimeError: fixture phase failure {"PrivateKey": "[REDACTED]"',
            'Unable to publish final live report: PermissionError: synthetic report write failure',
        ], stderr.getvalue().splitlines())

    def test_live_cli_reports_sanitized_publication_note_for_numeric_control_exit(self):
        module = self.ci_module()
        canary = 'fixture-control-exit-note-secret-token'
        publication = PermissionError(f'synthetic report failure with {canary}')
        for interruption in (SystemExit(143), KeyboardInterrupt()):
            with self.subTest(interruption=type(interruption).__name__):
                stderr = io.StringIO()
                with patch.dict(os.environ, {**self.env, 'MCPCLI_LIVE_TOKEN': canary}, clear=True), \
                        patch.object(sys, 'argv', [str(module.__file__), 'run']), \
                        patch.object(module.signal, 'signal'), \
                        patch.object(module, 'evidence_directory', return_value=self.evidence), \
                        patch.object(module, 'load_prepared_context', side_effect=interruption), \
                        patch.object(module, 'save_live_report', side_effect=[None, publication]), \
                        contextlib.redirect_stderr(stderr), \
                        self.assertRaises(type(interruption)) as raised:
                    module.main()
                self.assertIs(interruption, raised.exception)
                note = 'Unable to publish final live report: PermissionError: synthetic report failure with [REDACTED]'
                self.assertEqual([note], interruption.__notes__)
                if isinstance(interruption, SystemExit):
                    self.assertEqual(143, raised.exception.code)
                    self.assertEqual(note + '\n', stderr.getvalue())
                else:
                    # The normal Python traceback retains the sanitized note for KeyboardInterrupt.
                    self.assertEqual('', stderr.getvalue())

    def test_live_cli_preserves_control_when_failed_report_staging_cleanup_also_fails(self):
        module = self.ci_module()
        self.evidence.mkdir()
        primary = RuntimeError('fixture phase failure')
        interruption = SystemExit(143)
        cleanup = PermissionError('synthetic deletion failure')
        report_path = self.evidence / 'ci-live.json'
        replace, unlink = Path.replace, Path.unlink
        interrupted_stage = None
        stderr = io.StringIO()

        def interrupt_during_final_replace(path, target):
            nonlocal interrupted_stage
            if target == report_path and json.loads(path.read_bytes())['result'] == 'failed':
                interrupted_stage = path
                raise interruption
            return replace(path, target)

        def refuse_interrupted_stage_cleanup(path, *args, **kwargs):
            if path == interrupted_stage:
                raise cleanup
            return unlink(path, *args, **kwargs)

        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(sys, 'argv', [str(module.__file__), 'run']), \
                patch.object(module.signal, 'signal'), \
                patch.object(module, 'evidence_directory', return_value=self.evidence), \
                patch.object(module, 'load_prepared_context', side_effect=primary), \
                patch.object(Path, 'replace', interrupt_during_final_replace), \
                patch.object(Path, 'unlink', refuse_interrupted_stage_cleanup), \
                contextlib.redirect_stderr(stderr), \
                self.assertRaises(SystemExit) as raised:
            module.main()
        self.assertIs(interruption, raised.exception)
        self.assertEqual(143, raised.exception.code)
        self.assertEqual('Unable to remove staged live report: PermissionError: synthetic deletion failure\n',
                         stderr.getvalue())
        report = json.loads(report_path.read_bytes())
        self.assertEqual('running', report['result'])
        self.assertIs(False, report['fullLiveAccepted'])

    def test_run_boundary_writes_boundary_receipt_without_following_midrun_symlink(self):
        self.prepare()
        module = self.ci_module()
        bounded = module.bounded
        receipt_path = self.evidence / 'boundary-receipt.json'
        target = self.root / 'boundary-symlink-target'
        target.write_bytes(b'owner data\n')

        def swap_receipt_link(command, *args, **kwargs):
            result = bounded(command, *args, **kwargs)
            if 'Hexalith.McpCli.Integration.Tests.SharedHeadBoundaryTests' in command:
                receipt_path.symlink_to(target)
            return result

        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(module, 'bounded', side_effect=swap_receipt_link):
            with self.assertRaisesRegex(ValueError, 'without an existing boundary receipt'):
                module.run_boundary(self.evidence)
        self.assertEqual(b'owner data\n', target.read_bytes())
        self.assertTrue(receipt_path.is_symlink())
        self.assertEqual(target, receipt_path.readlink())
        report = json.loads((self.evidence / 'ci-live.json').read_bytes())
        self.assertEqual('failed', report['result'])
        self.assertIs(False, report['fullLiveAccepted'])

        # Clean run writes a single-link regular boundary-receipt.json and hashes the written bytes directly.
        self.fresh_evidence()
        self.prepare()
        module = self.ci_module()
        receipt_path = self.evidence / 'boundary-receipt.json'
        real_save = module.save

        def forbid_receipt_save(path: Path, *args, **kwargs):
            if Path(path).name == module.BOUNDARY_RECEIPT_FILE:
                raise AssertionError('run_boundary must not use symlink-following save for boundary-receipt.json')
            return real_save(path, *args, **kwargs)

        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(module, 'save', side_effect=forbid_receipt_save):
            module.run_boundary(self.evidence)
        self.assertFalse(receipt_path.is_symlink())
        self.assertEqual(1, receipt_path.lstat().st_nlink)
        report = json.loads((self.evidence / 'ci-live.json').read_bytes())
        self.assertEqual('boundary-passed', report['result'])
        self.assertEqual(hashlib.sha256(receipt_path.read_bytes()).hexdigest(), report['boundaryReceipt']['sha256'])

    def test_verify_boundary_receipt_reads_artifacts_once_and_catches_recursion_error(self):
        prepared = self.prepare()
        boundary = self.invoke_ci('run-boundary')
        self.assertEqual(0, boundary.returncode, boundary.stderr)
        module = self.ci_module()
        report_path = self.evidence / 'ci-live.json'
        receipt_path = self.evidence / 'boundary-receipt.json'
        prior_report = json.loads(report_path.read_bytes())
        original_receipt_bytes = receipt_path.read_bytes()
        receipt_doc = json.loads(original_receipt_bytes)
        prep_sha = receipt_doc['preparationSha256']
        runtime = Path(prepared['runtime'])
        ownership_id = prepared['ownershipId']

        # 1. Deeply nested JSON in boundary-receipt.json raises ValueError, not RecursionError.
        nested_bytes = b'{"nested": true}'
        receipt_path.write_bytes(nested_bytes)
        nested_report = {**prior_report, 'boundaryReceipt': {
            'path': str(receipt_path.resolve()), 'sha256': hashlib.sha256(nested_bytes).hexdigest()}}
        real_loads = module.json.loads

        def recursive_loads(raw, *args, **kwargs):
            if raw == '{"nested": true}':
                raise RecursionError('maximum recursion depth exceeded')
            return real_loads(raw, *args, **kwargs)

        try:
            with patch.object(module.json, 'loads', side_effect=recursive_loads), \
                    self.assertRaisesRegex(ValueError, r'^The boundary-receipt\.json file is malformed\.$'):
                module.verify_boundary_receipt(self.evidence, prepared, prep_sha, runtime, ownership_id, nested_report)
        finally:
            receipt_path.write_bytes(original_receipt_bytes)

        # 2. result.json, outside.json, and tests.xml are each read once via read_receipt_bytes with no second read.
        case = receipt_doc['cases']['boundary']
        case_receipt = Path(case['receipt'])
        outside = case_receipt.parent / 'outside.json'
        tests_xml = Path(case['testsXml'])
        originals = {p.resolve(): p.read_bytes() for p in (case_receipt, outside, tests_xml)}
        read_counts = {p.resolve(): 0 for p in (case_receipt, outside, tests_xml)}
        real_read = module.read_receipt_bytes

        def counting_mutating_read(path: Path) -> bytes:
            data = real_read(path)
            resolved = path.resolve()
            if resolved in read_counts:
                read_counts[resolved] += 1
                # Mutate immediately after the single read; any second read would fail hash or parse checks.
                path.write_bytes(b'mutated-after-single-read')
            return data

        try:
            with patch.object(module, 'read_receipt_bytes', side_effect=counting_mutating_read):
                module.verify_boundary_receipt(self.evidence, prepared, prep_sha, runtime, ownership_id, prior_report)
            self.assertEqual({p: 1 for p in originals}, read_counts)
        finally:
            for p, content in originals.items():
                p.write_bytes(content)

    def test_save_live_report_protects_run_entry_and_finally_writes_for_all_modes(self):
        self.prepare()
        report_path = self.evidence / 'ci-live.json'
        prior_report = report_path.read_bytes()
        target = self.root / 'run-report-target'
        # 1. Standalone run-ci.sh entry refuses existing-target and dangling symlinks before launching children.
        for content in (b'owner data\n', None):
            with self.subTest(stage='run-entry', existing_target=content is not None):
                if content is not None:
                    target.write_bytes(content)
                report_path.unlink()
                report_path.symlink_to(target)
                try:
                    before = len(self.calls())
                    result = self.invoke('run-ci.sh')
                    self.assertEqual(1, result.returncode)
                    self.assertIn('ci-live.json report must not be a symbolic link', result.stderr)
                    self.assertEqual(target, report_path.readlink())
                    self.assertEqual(before + 1, len(self.calls()))
                    if content is None:
                        self.assertFalse(target.exists())
                    else:
                        self.assertEqual(content, target.read_bytes())
                finally:
                    report_path.unlink()
                    report_path.write_bytes(prior_report)
                    target.unlink(missing_ok=True)

        # 2. Mid-run symlink swap before finally write is refused without clobbering target across all three modes.
        for phase in ('run', 'run-boundary', 'run-remaining'):
            with self.subTest(stage='finally-swap', phase=phase):
                self.fresh_evidence()
                self.prepare()
                if phase == 'run-remaining':
                    boundary = self.invoke_ci('run-boundary')
                    self.assertEqual(0, boundary.returncode, boundary.stderr)
                module = self.ci_module()
                redact = module.redact_generation
                current_report = self.evidence / 'ci-live.json'
                target.write_bytes(b'owner data\n')

                def swap_before_finally_save(generation: Path, **identity) -> None:
                    redact(generation, **identity)
                    current_report.unlink()
                    current_report.symlink_to(target)

                entry = {'run': module.run, 'run-boundary': module.run_boundary,
                         'run-remaining': module.run_remaining}[phase]
                try:
                    with patch.dict(os.environ, self.env, clear=True), \
                            patch.object(module, 'redact_generation', side_effect=swap_before_finally_save):
                        with self.assertRaisesRegex(ValueError, r'ci-live\.json report must not be a symbolic link'):
                            entry(self.evidence)
                    self.assertEqual(b'owner data\n', target.read_bytes())
                    self.assertTrue(current_report.is_symlink())
                    self.assertEqual(target, current_report.readlink())
                    if phase == 'run-boundary':
                        self.assertFalse((self.evidence / 'boundary-receipt.json').exists())
                finally:
                    if current_report.is_symlink():
                        current_report.unlink()
                    target.unlink(missing_ok=True)

    def test_run_boundary_seals_each_artifact_once_revalidates_and_refuses_symlinks(self):
        # 1. Sealing reads result.json, outside.json, and tests.xml once and validates those exact bytes.
        self.prepare()
        module = self.ci_module()
        real_read = module.read_receipt_bytes
        real_redact = module.redact_generation
        sealing = False
        sealing_counts: dict[str, int] = {'result.json': 0, 'outside.json': 0, 'tests.xml': 0}
        sealing_digests: dict[str, str] = {}

        def mark_sealing(generation: Path, **identity) -> None:
            nonlocal sealing
            real_redact(generation, **identity)
            sealing = True

        def counting_mutating_read(path: Path) -> bytes:
            data = real_read(path)
            if sealing and path.name in sealing_counts:
                sealing_counts[path.name] += 1
                sealing_digests[path.name] = hashlib.sha256(data).hexdigest()
                # Mutate immediately after the single sealing read; any second read would fail parse or change the hash.
                path.write_bytes(b'mutated-after-sealing-read')
            return data

        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(module, 'redact_generation', side_effect=mark_sealing), \
                patch.object(module, 'read_receipt_bytes', side_effect=counting_mutating_read):
            module.run_boundary(self.evidence)
        self.assertEqual({'result.json': 1, 'outside.json': 1, 'tests.xml': 1}, sealing_counts)
        receipt = json.loads((self.evidence / 'boundary-receipt.json').read_bytes())
        case = receipt['cases']['boundary']
        self.assertEqual(sealing_digests['result.json'], case['receiptSha256'])
        self.assertEqual(sealing_digests['outside.json'], case['outsideSha256'])
        self.assertEqual(sealing_digests['tests.xml'], case['testsXmlSha256'])

        # 2. Tampering result.json before sealing fails require_owned during sealing and writes no boundary receipt.
        self.fresh_evidence()
        self.prepare()
        module = self.ci_module()
        real_redact = module.redact_generation

        def tamper_before_sealing(generation: Path, **identity) -> None:
            real_redact(generation, **identity)
            runs = list((Path(json.loads((self.evidence / 'preparation.json').read_bytes())['runtime']) / 'runs').iterdir())
            result_file = runs[0] / 'result.json'
            owned = json.loads(result_file.read_bytes())
            owned['prerequisitesReady'] = False
            result_file.write_text(json.dumps(owned))

        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(module, 'redact_generation', side_effect=tamper_before_sealing):
            with self.assertRaisesRegex(ValueError, 'Private runtime did not prove prerequisites'):
                module.run_boundary(self.evidence)
        self.assertFalse((self.evidence / 'boundary-receipt.json').exists())

        # 3. Swapping result.json, outside.json, or tests.xml to a symlink before sealing is refused via O_NOFOLLOW.
        for artifact in ('result.json', 'outside.json', 'tests.xml'):
            with self.subTest(artifact=artifact):
                self.fresh_evidence()
                self.prepare()
                module = self.ci_module()
                real_redact = module.redact_generation

                def swap_to_symlink(generation: Path, *, target_name: str = artifact, **identity) -> None:
                    real_redact(generation, **identity)
                    if target_name == 'tests.xml':
                        path = generation / 'boundary' / 'tests.xml'
                        backing = path.with_name('backing-' + target_name)
                    else:
                        runs = list((Path(json.loads((self.evidence / 'preparation.json').read_bytes())['runtime']) / 'runs').iterdir())
                        path = runs[0] / target_name
                        backing = path.with_name('backing-' + target_name)
                        if target_name == 'result.json':
                            other_run = runs[0].parent / 'backing-run'
                            other_run.mkdir()
                            backing = other_run / 'result.json'
                    path.rename(backing)
                    path.symlink_to(backing)

                with patch.dict(os.environ, self.env, clear=True), \
                        patch.object(module, 'redact_generation', side_effect=swap_to_symlink):
                    with self.assertRaises(OSError) as err:
                        module.run_boundary(self.evidence)
                self.assertEqual(errno.ELOOP, err.exception.errno)
                self.assertFalse((self.evidence / 'boundary-receipt.json').exists())

    def test_prepare_failure_writes_receipt_before_removing_private_scratch_without_masking_primary(self):
        module = self.ci_module()
        # 1. Failed prepare writes its failure receipt to evidence first, then deletes privateDirectory.
        with patch.dict(os.environ, {**self.env, 'FIXTURE_MODE': 'catalog-capture-failure'}, clear=True):
            module.evidence_directory(preparing=True)
            events: list[tuple[str, str | None]] = []
            real_save = module.save
            real_cleanup = module.cleanup_private_directory

            def track_save(path: Path, value, **kwargs):
                real_save(path, value, **kwargs)
                if Path(path) == self.evidence / 'preparation.json':
                    events.append(('save', value.get('result')))

            def track_cleanup(private, evidence, **kwargs):
                receipt_on_disk = json.loads((evidence / 'preparation.json').read_text())
                events.append(('cleanup', receipt_on_disk.get('result')))
                self.assertIsNotNone(private)
                self.assertTrue(private.is_dir())
                return real_cleanup(private, evidence, **kwargs)

            with patch.object(module, 'save', side_effect=track_save), \
                    patch.object(module, 'cleanup_private_directory', side_effect=track_cleanup):
                with self.assertRaisesRegex(RuntimeError, r'capture_heads\.py .* exited 21'):
                    module.prepare(self.evidence)
        self.assertEqual([('save', 'preparing'), ('save', 'preparing'), ('save', 'failed'), ('cleanup', 'failed')], events)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertIn('exited 21', receipt['error'])
        private = Path(receipt['privateDirectory'])
        self.assertFalse(private.exists())
        self.assertFalse(private.is_symlink())

        # 2. Cleanup failure during failed prepare preserves the primary error and redacts secondary notes.
        self.fresh_evidence()
        canary = 'prepare-cleanup-secret-canary'
        with patch.dict(os.environ, {**self.env, 'FIXTURE_MODE': 'catalog-capture-failure', 'MCPCLI_LIVE_TOKEN': canary}, clear=True):
            module.evidence_directory(preparing=True)
            with patch.object(module, 'remove_private_directory', side_effect=PermissionError(f'denied {canary}')):
                with self.assertRaisesRegex(RuntimeError, r'capture_heads\.py .* exited 21') as raised:
                    module.prepare(self.evidence)
        notes = '\n'.join(getattr(raised.exception, '__notes__', ()))
        self.assertIn(f'{module.PRIVATE_SCRATCH_CLEANUP_NOTE}: PermissionError: denied [REDACTED]', notes)
        self.assertNotIn(canary, notes)
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        self.assertTrue(Path(receipt['privateDirectory']).is_dir())
        shutil.rmtree(receipt['privateDirectory'])

        # 3. SIGTERM (SystemExit 143) during prepare with cleanup failure keeps exit 143 and emits sanitized note.
        self.fresh_evidence()
        real_bounded = module.bounded
        interruption = SystemExit(143)

        def cancel_capture(command, *args, **kwargs):
            if any(str(part).endswith('capture_heads.py') for part in command):
                raise interruption
            return real_bounded(command, *args, **kwargs)

        stderr = io.StringIO()
        with patch.dict(os.environ, {**self.env, 'MCPCLI_LIVE_TOKEN': canary}, clear=True), \
                patch.object(sys, 'argv', ['tools/live-topology/ci.py', 'prepare']), \
                patch.object(module, 'bounded', side_effect=cancel_capture), \
                patch.object(module, 'remove_private_directory', side_effect=PermissionError(f'denied {canary}')), \
                contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised_exit:
                module.main()
        self.assertIs(interruption, raised_exit.exception)
        self.assertEqual(143, raised_exit.exception.code)
        self.assertEqual(f'{module.PRIVATE_SCRATCH_CLEANUP_NOTE}: PermissionError: denied [REDACTED]\n', stderr.getvalue())
        self.assertNotIn(canary, stderr.getvalue())
        receipt = json.loads((self.evidence / 'preparation.json').read_text())
        self.assertEqual('failed', receipt['result'])
        shutil.rmtree(receipt['privateDirectory'])

        # 4. Successful prepare retains privateDirectory for subsequent run / run-boundary.
        self.fresh_evidence()
        prepared = self.prepare()
        self.assertTrue(Path(prepared['privateDirectory']).is_dir())

    def test_standalone_run_cleans_private_scratch_after_diagnostics_on_success_and_failure(self):
        module = self.ci_module()
        # 1. Success and failure both call collect_live_diagnostics before deleting privateDirectory, preserving evidence.
        for mode, expect_pass in (('', True), ('failed-vectors', False)):
            with self.subTest(mode=mode or 'success'):
                self.fresh_evidence()
                prepared = self.prepare()
                private = Path(prepared['privateDirectory'])
                self.assertTrue(private.is_dir())
                order: list[str] = []
                real_collect = module.collect_live_diagnostics
                real_cleanup = module.cleanup_private_directory

                def track_collect(runtime, generation, **kwargs):
                    self.assertTrue(private.is_dir())
                    order.append('collect')
                    return real_collect(runtime, generation, **kwargs)

                def track_cleanup(target, evidence, **kwargs):
                    order.append('cleanup')
                    return real_cleanup(target, evidence, **kwargs)

                with patch.dict(os.environ, {**self.env, 'FIXTURE_MODE': mode}, clear=True), \
                        patch.object(module, 'collect_live_diagnostics', side_effect=track_collect), \
                        patch.object(module, 'cleanup_private_directory', side_effect=track_cleanup):
                    if expect_pass:
                        module.run(self.evidence)
                    else:
                        with self.assertRaisesRegex(RuntimeError, 'sample.operation-00'):
                            module.run(self.evidence)
                self.assertEqual(['collect', 'cleanup'], order)
                self.assertFalse(private.exists())
                self.assertFalse(private.is_symlink())
                report = json.loads((self.evidence / 'ci-live.json').read_text())
                self.assertEqual('passed' if expect_pass else 'failed', report['result'])
                self.assertIs(expect_pass, report['fullLiveAccepted'])
                self.assertTrue((self.evidence / 'preparation.json').is_file())
                diagnostics = list((Path(report['output']) / 'runtime-diagnostics').glob('*/result.json'))
                self.assertGreater(len(diagnostics), 0)
                if expect_pass:
                    self.assertEqual(24, len(diagnostics))

        # 2. Failed run with secondary cleanup error does not mask the primary failure.
        self.fresh_evidence()
        prepared = self.prepare()
        private = Path(prepared['privateDirectory'])
        with patch.dict(os.environ, {**self.env, 'FIXTURE_MODE': 'failed-vectors'}, clear=True), \
                patch.object(module, 'remove_private_directory', side_effect=PermissionError('synthetic scratch rmtree denied')):
            with self.assertRaisesRegex(RuntimeError, 'sample.operation-00') as raised:
                module.run(self.evidence)
        notes = '\n'.join(getattr(raised.exception, '__notes__', ()))
        self.assertIn(f'{module.PRIVATE_SCRATCH_CLEANUP_NOTE}: PermissionError: synthetic scratch rmtree denied', notes)
        report = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('failed', report['result'])
        self.assertIs(False, report['fullLiveAccepted'])
        self.assertTrue((Path(report['output']) / 'runtime-diagnostics').is_dir())
        shutil.rmtree(private)

        # 3. Passing run with cleanup error surfaces the cleanup error and does not claim passed acceptance.
        self.fresh_evidence()
        prepared = self.prepare()
        private = Path(prepared['privateDirectory'])
        with patch.dict(os.environ, self.env, clear=True), \
                patch.object(module, 'remove_private_directory', side_effect=PermissionError('synthetic scratch rmtree denied')):
            with self.assertRaisesRegex(PermissionError, 'synthetic scratch rmtree denied'):
                module.run(self.evidence)
        report = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('failed', report['result'])
        self.assertIs(False, report['fullLiveAccepted'])
        self.assertIn('synthetic scratch rmtree denied', report['error'])
        self.assertEqual(24, len(list((Path(report['output']) / 'runtime-diagnostics').glob('*/result.json'))))
        shutil.rmtree(private)

    def test_split_run_boundary_retains_private_scratch_and_run_remaining_cleans_it(self):
        # 1. Passing run-boundary retains privateDirectory for run-remaining; run-remaining cleans it on success.
        prepared = self.prepare()
        private = Path(prepared['privateDirectory'])
        self.assertTrue(private.is_dir())
        boundary = self.invoke_ci('run-boundary')
        self.assertEqual(0, boundary.returncode, boundary.stdout + boundary.stderr)
        self.assertTrue(private.is_dir())
        self.assertTrue((self.evidence / 'boundary-receipt.json').is_file())

        remaining = self.invoke_ci('run-remaining')
        self.assertEqual(0, remaining.returncode, remaining.stdout + remaining.stderr)
        self.assertFalse(private.exists())
        self.assertFalse(private.is_symlink())
        report = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('passed', report['result'])
        self.assertIs(True, report['fullLiveAccepted'])
        self.assertTrue((self.evidence / 'boundary-receipt.json').is_file())
        self.assertTrue((self.evidence / 'preparation.json').is_file())
        self.assertEqual(24, len(list((Path(report['output']) / 'runtime-diagnostics').glob('*/result.json'))))

        # 2. Failed run-boundary still retains privateDirectory.
        self.fresh_evidence()
        prepared_fail_boundary = self.prepare()
        private_fail_boundary = Path(prepared_fail_boundary['privateDirectory'])
        failed_boundary = self.invoke_ci('run-boundary', 'skipped-boundary')
        self.assertNotEqual(0, failed_boundary.returncode)
        self.assertTrue(private_fail_boundary.is_dir())
        shutil.rmtree(private_fail_boundary)

        # 3. Failed run-remaining cleans privateDirectory after collecting diagnostics without masking failure.
        self.fresh_evidence()
        prepared_fail_remaining = self.prepare()
        private_fail_remaining = Path(prepared_fail_remaining['privateDirectory'])
        boundary_ok = self.invoke_ci('run-boundary')
        self.assertEqual(0, boundary_ok.returncode, boundary_ok.stdout + boundary_ok.stderr)
        self.assertTrue(private_fail_remaining.is_dir())
        failed_remaining = self.invoke_ci('run-remaining', 'failed-vectors')
        self.assertNotEqual(0, failed_remaining.returncode)
        self.assertIn('sample.operation-00', failed_remaining.stderr)
        self.assertFalse(private_fail_remaining.exists())
        report = json.loads((self.evidence / 'ci-live.json').read_text())
        self.assertEqual('failed', report['result'])
        self.assertIs(False, report['fullLiveAccepted'])
        self.assertGreater(len(list((Path(report['output']) / 'runtime-diagnostics').glob('*/result.json'))), 0)

    def test_run_refuses_to_delete_evidence_when_private_directory_aliases_evidence(self):
        module = self.ci_module()
        evidence = self.root / 'live-aliased-evidence'
        evidence.mkdir()
        sentinel = evidence / 'evidence-sentinel.txt'
        sentinel.write_text('preserve evidence\n')
        runtime = self.root / 'runtime-for-alias-test'
        runtime.mkdir()
        prepared = {'runId': 'prepared', 'source_sha': 'source', 'privateDirectory': str(evidence)}
        with patch.object(module, 'load_prepared_context',
                          return_value=(prepared, runtime, Path(sys.executable), {}, 'owner', 'preparation-hash')), \
                patch.object(module, 'execute_independent_cases'), \
                patch.object(module, 'execute_vectors_and_post_cases'), \
                patch.object(module, 'require_prepared_provenance'), \
                patch.object(module, 'require_preparation_digest'), \
                patch.object(module, 'require_prepared_source'):
            with self.assertRaisesRegex(ValueError, 'must not alias or overlap the evidence directory'):
                module.run(evidence)
        self.assertTrue(evidence.is_dir())
        self.assertEqual('preserve evidence\n', sentinel.read_text())
        report = json.loads((evidence / 'ci-live.json').read_text())
        self.assertEqual('failed', report['result'])
        self.assertIs(False, report['fullLiveAccepted'])


class IndependentCaseTests(unittest.TestCase):
    def test_bundle_verification_refuses_incomplete_or_invalid_file_inventories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'bundle'
            asset = bundle / 'tenants/owner.dll'
            manifest = bundle / 'manifest.json'
            hashes = {}
            for entry in ('tenants/owner.dll', 'tenants/other.dll', 'projects/owner.dll', 'parties/owner.dll', 'evidence.json'):
                path = bundle / entry
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'bytes')
                hashes[entry] = hashlib.sha256(b'bytes').hexdigest()

            def seal(files):
                manifest.write_text(json.dumps({'schemaVersion': 1, 'files': files}))

            seal(hashes)
            self.assertEqual(str(bundle), ci.native_catalog_bundle_receipt(bundle)['path'])
            for relative, error in [
                ('tenants/owner.dll', 'must use existing unlinked directories'),
                ('duplicate', 'duplicate keys'),
                ('wrong-schema', 'manifest schema is invalid'),
                ('missing-owner', 'missing required owners or evidence'),
                ('null', 'invalid file SHA-256'),
                ('empty', 'file is empty or non-regular'),
                ('missing-file', 'missing files from its manifest'),
                ('empty-directory', 'unsealed empty directory'),
                ('special-file', 'linked or non-regular entry'),
            ]:
                with self.subTest(relative=relative):
                    target = bundle
                    if relative == 'tenants/owner.dll':
                        target = Path(directory) / 'linked'
                        target.symlink_to(bundle, target_is_directory=True)
                    if relative == 'duplicate':
                        manifest.write_text('{"schemaVersion":1,"schemaVersion":1,"files":{}}')
                    if relative == 'wrong-schema':
                        manifest.write_text('{"schemaVersion":true,"files":{}}')
                    if relative == 'missing-owner':
                        seal({name: digest for name, digest in hashes.items() if not name.startswith('tenants/')})
                    if relative == 'null':
                        seal({**hashes, 'tenants/owner.dll': None})
                    if relative == 'empty':
                        asset.write_bytes(b'')
                        seal({**hashes, 'tenants/owner.dll': hashlib.sha256(b'').hexdigest()})
                    if relative == 'missing-file':
                        asset.unlink()
                    if relative == 'empty-directory':
                        (bundle / 'empty').mkdir()
                    if relative == 'special-file':
                        os.mkfifo(bundle / 'fifo')
                    with self.assertRaisesRegex(ValueError, error):
                        ci.native_catalog_bundle_receipt(target)
                    (bundle / 'fifo').unlink(missing_ok=True)
                    if (bundle / 'empty').is_dir():
                        (bundle / 'empty').rmdir()
                    asset.write_bytes(b'bytes')
                    seal(hashes)

            original_open = os.open
            observed = []
            def safe_open(path, flags, *args, **kwargs):
                if Path(path) == asset:
                    observed.append(flags & (os.O_NOFOLLOW | os.O_NONBLOCK))
                return original_open(path, flags, *args, **kwargs)

            with patch.object(ci.os, 'open', side_effect=safe_open):
                ci.native_catalog_bundle_receipt(bundle)
            self.assertEqual([os.O_NOFOLLOW | os.O_NONBLOCK], observed)
    def run_bounded_fifo(self, action, description: str):
        outcome: list[object] = []

        def run():
            try:
                outcome.append(('return', action()))
            except BaseException as exc:
                outcome.append(('raise', exc))

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive(), f'{description} blocked on a FIFO without O_NONBLOCK')
        self.assertEqual(1, len(outcome))
        return outcome[0]

    def test_boundary_publication_refuses_existing_destinations_and_rolls_back_an_interrupted_link(self):
        # 1. Bypass the pre-check to exercise os.link FileExistsError refusal against file, symlink, and dangling link.
        for mode in ('existing-file', 'existing-symlink', 'dangling-symlink'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                evidence = Path(directory) / 'evidence'
                evidence.mkdir()
                receipt_path = evidence / ci.BOUNDARY_RECEIPT_FILE
                backing = Path(directory) / 'target.json'
                if mode == 'existing-file':
                    receipt_path.write_bytes(b'existing receipt\n')
                elif mode == 'existing-symlink':
                    backing.write_bytes(b'owner data\n')
                    receipt_path.symlink_to(backing)
                else:
                    receipt_path.symlink_to(backing)

                with patch.object(Path, 'is_symlink', return_value=False), \
                        patch.object(Path, 'exists', return_value=False), \
                        self.assertRaisesRegex(ValueError, 'without an existing boundary receipt'), \
                        ci.publish_boundary_receipt(evidence, {'result': 'passed'}):
                    self.fail('publication must refuse an existing destination before yielding')

                self.assertEqual([ci.BOUNDARY_RECEIPT_FILE], sorted(p.name for p in evidence.iterdir()))
                if mode == 'existing-file':
                    self.assertEqual(b'existing receipt\n', receipt_path.read_bytes())
                else:
                    self.assertTrue(receipt_path.is_symlink())
                    self.assertEqual(backing, receipt_path.readlink())
                    if mode == 'existing-symlink':
                        self.assertEqual(b'owner data\n', backing.read_bytes())
                    else:
                        self.assertFalse(backing.exists())

        # 2. Cancel at the link return before the caller can register publication.
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory) / 'evidence'
            evidence.mkdir()
            link = os.link

            def interrupt_after_link(source, destination):
                link(source, destination)
                self.assertTrue(destination.exists())
                raise SystemExit(143)

            with patch.object(os, 'link', side_effect=interrupt_after_link), \
                    self.assertRaises(SystemExit) as err, \
                    ci.publish_boundary_receipt(evidence, {'result': 'passed'}):
                self.fail('an interrupted link must not enter the publication body')
            self.assertEqual(143, err.exception.code)
            self.assertEqual([], list(evidence.iterdir()))

    def test_boundary_publication_preserves_control_when_cleanup_also_fails(self):
        for cleanup_phase, expected_note in (
                ('stage', 'Unable to remove staged boundary receipt'),
                ('rollback', 'Unable to roll back boundary receipt')):
            with self.subTest(cleanup_phase=cleanup_phase), tempfile.TemporaryDirectory() as directory:
                evidence = Path(directory)
                receipt = evidence / ci.BOUNDARY_RECEIPT_FILE
                control = SystemExit(143)
                link, unlink = os.link, Path.unlink
                staged = None

                def link_receipt(source, destination):
                    nonlocal staged
                    staged = source
                    link(source, destination)
                    if cleanup_phase == 'stage':
                        raise control

                def refuse_one_unlink(path, *args, **kwargs):
                    refused = staged if cleanup_phase == 'stage' else receipt
                    if path == refused:
                        raise PermissionError('synthetic deletion failure')
                    return unlink(path, *args, **kwargs)

                with patch.object(os, 'link', side_effect=link_receipt), \
                        patch.object(Path, 'unlink', refuse_one_unlink), \
                        self.assertRaises(SystemExit) as raised, \
                        ci.publish_boundary_receipt(evidence, {'result': 'passed'}):
                    self.assertEqual('rollback', cleanup_phase)
                    raise control
                self.assertIs(control, raised.exception)
                self.assertEqual([f'{expected_note}: PermissionError: synthetic deletion failure'], control.__notes__)
                if cleanup_phase == 'stage':
                    self.assertFalse(receipt.exists())
                    self.assertTrue(staged.is_file())
                else:
                    self.assertTrue(receipt.is_file())
                    self.assertFalse(staged.exists())

    def test_require_owned_enforces_unresolved_symlinks_bounded_reads_and_json_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / 'runtime'
            run_dir = runtime / 'runs/case-1'
            run_dir.mkdir(parents=True)
            valid_owned = {
                'commandExitCode': 0, 'supervisorPid': 1, 'prerequisitesReady': True,
                'ownedInfrastructureStopped': {name: 0 for name in ci.SERVICES},
                'namespaces': {name: f'{name}:[200{i}]' for i, name in enumerate(sorted(ci.NAMESPACES), start=1)},
            }
            valid_outside = {
                'namespaces': {name: f'{name}:[100{i}]' for i, name in enumerate(sorted(ci.NAMESPACES), start=1)},
            }
            result_path = run_dir / 'result.json'
            outside_path = run_dir / 'outside.json'

            def reset():
                for path in (result_path, outside_path):
                    if path.is_symlink() or path.exists():
                        path.unlink()
                for extra in list(run_dir.iterdir()):
                    extra.unlink()
                result_path.write_text(json.dumps(valid_owned))
                outside_path.write_text(json.dumps(valid_outside))

            reset()
            self.assertEqual(valid_owned, ci.require_owned(result_path, runtime))

            # Symlinked result.json pointing to a valid result.json in another run dir (so .resolve() passes containment).
            other_run = runtime / 'runs/case-2'
            other_run.mkdir()
            backing_result = other_run / 'result.json'
            result_path.rename(backing_result)
            result_path.symlink_to(backing_result)
            with self.assertRaises(OSError) as err:
                ci.require_owned(result_path, runtime)
            self.assertEqual(errno.ELOOP, err.exception.errno)
            shutil.rmtree(other_run)
            reset()

            # Symlinked outside.json.
            backing_outside = run_dir / 'real-outside.json'
            outside_path.rename(backing_outside)
            outside_path.symlink_to(backing_outside)
            with self.assertRaises(OSError) as err:
                ci.require_owned(result_path, runtime)
            self.assertEqual(errno.ELOOP, err.exception.errno)
            reset()

            # FIFO result.json and outside.json retain read_receipt_bytes regular-file ValueError (not masked as malformed).
            for target_name in ('result.json', 'outside.json'):
                with self.subTest(fifo=target_name):
                    reset()
                    target = run_dir / target_name
                    target.unlink()
                    os.mkfifo(target)
                    kind, exc = self.run_bounded_fifo(lambda: ci.require_owned(result_path, runtime), f'require_owned FIFO {target_name}')
                    self.assertEqual('raise', kind)
                    self.assertIsInstance(exc, ValueError)
                    self.assertIn(f'The {target_name} receipt must be a regular file.', str(exc))

            # Oversized result.json and outside.json retain read_receipt_bytes size-limit ValueError.
            for target_name in ('result.json', 'outside.json'):
                with self.subTest(oversized=target_name):
                    reset()
                    (run_dir / target_name).write_bytes(b'{"pad":"' + b'x' * 520 + b'"}')
                    with patch.object(ci, 'COMMAND_CHANNEL_LIMIT', 512), \
                            self.assertRaisesRegex(ValueError, f'The {target_name} receipt exceeds the evidence capture limit'):
                        ci.require_owned(result_path, runtime)

            # Invalid UTF-8, malformed JSON, RecursionError, non-object JSON arrays, and missing namespaces.
            for label, target_name, payload, pattern in (
                    ('invalid-utf8', 'result.json', b'\xff\xfe', 'receipt or namespace proof is malformed'),
                    ('malformed-json', 'outside.json', b'{broken', 'receipt or namespace proof is malformed'),
                    ('array-result', 'result.json', b'[]', 'did not prove prerequisites'),
                    ('array-outside', 'outside.json', b'[]', 'did not prove prerequisites'),
                    ('missing-namespaces', 'outside.json', b'{}', 'did not prove prerequisites')):
                with self.subTest(case=label):
                    reset()
                    (run_dir / target_name).write_bytes(payload)
                    with self.assertRaisesRegex(ValueError, pattern):
                        ci.require_owned(result_path, runtime)

            reset()
            result_path.write_text('{"nested": true}')
            real_loads = ci.json.loads

            def recursive_loads(raw, *args, **kwargs):
                if raw == '{"nested": true}':
                    raise RecursionError('maximum recursion depth exceeded')
                return real_loads(raw, *args, **kwargs)

            with patch.object(ci.json, 'loads', side_effect=recursive_loads), \
                    self.assertRaisesRegex(ValueError, 'receipt or namespace proof is malformed'):
                ci.require_owned(result_path, runtime)

    def test_require_independent_case_enforces_xml_and_bounded_regular_reads(self):
        _, class_name, method = ci.INDEPENDENT_CASES[0]
        valid_xml = (f'<assemblies><assembly total="1" passed="1" failed="0" skipped="0" errors="0">'
                     f'<collection><test result="Pass" type="{class_name}" method="{method}" /></collection>'
                     f'</assembly></assemblies>')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            xml_path = root / 'tests.xml'

            xml_path.write_text('<assemblies><broken')
            with self.assertRaisesRegex(ValueError, 'must contain valid XML'):
                ci.require_independent_case(xml_path, class_name, method)

            xml_path.write_text('<?xml version="1.0" encoding="unknown-encoding"?><assemblies/>')
            with self.assertRaisesRegex(ValueError, 'must contain valid XML'):
                ci.require_independent_case(xml_path, class_name, method)

            backing = root / 'backing.xml'
            backing.write_text(valid_xml)
            xml_path.unlink()
            xml_path.symlink_to(backing)
            with self.assertRaises(OSError) as err:
                ci.require_independent_case(xml_path, class_name, method)
            self.assertEqual(errno.ELOOP, err.exception.errno)

            xml_path.unlink()
            os.mkfifo(xml_path)
            kind, exc = self.run_bounded_fifo(
                lambda: ci.require_independent_case(xml_path, class_name, method), 'require_independent_case FIFO')
            self.assertEqual('raise', kind)
            self.assertIsInstance(exc, ValueError)
            self.assertIn('The tests.xml receipt must be a regular file.', str(exc))

            xml_path.unlink()
            xml_path.write_text('<!-- ' + 'x' * 128 + ' -->' + valid_xml)
            with patch.object(ci, 'COMMAND_CHANNEL_LIMIT', 64), \
                    self.assertRaisesRegex(ValueError, 'The tests.xml receipt exceeds the evidence capture limit'):
                ci.require_independent_case(xml_path, class_name, method)

    def test_read_receipt_bytes_refuses_symlinks_fifos_and_oversized_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            regular = root / 'receipt.json'
            regular.write_bytes(b'{"ok":true}\n')
            self.assertEqual(b'{"ok":true}\n', ci.read_receipt_bytes(regular))

            link = root / 'link.json'
            link.symlink_to(regular)
            with self.assertRaises(OSError) as err:
                ci.read_receipt_bytes(link)
            self.assertEqual(errno.ELOOP, err.exception.errno)

            dangling = root / 'dangling.json'
            dangling.symlink_to(root / 'missing.json')
            with self.assertRaises(OSError) as err:
                ci.read_receipt_bytes(dangling)
            self.assertEqual(errno.ELOOP, err.exception.errno)

            fifo = root / 'receipt.fifo'
            os.mkfifo(fifo)
            outcome: list[object] = []

            def read_fifo():
                try:
                    outcome.append(ci.read_receipt_bytes(fifo))
                except BaseException as exc:
                    outcome.append(exc)

            worker = threading.Thread(target=read_fifo, daemon=True)
            worker.start()
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive(), 'read_receipt_bytes blocked on a FIFO without O_NONBLOCK')
            self.assertEqual(1, len(outcome))
            self.assertIsInstance(outcome[0], ValueError)
            self.assertIn('must be a regular file', str(outcome[0]))

            oversized = root / 'oversized.json'
            oversized.write_bytes(b'x' * 65)
            with patch.object(ci, 'COMMAND_CHANNEL_LIMIT', 64), \
                    self.assertRaisesRegex(ValueError, 'exceeds the evidence capture limit'):
                ci.read_receipt_bytes(oversized)

    def test_passing_lane_counts_and_exit_code_require_json_integers(self):
        operation = 'fixture.operation'
        for field, invalid in (('passed', True), ('failed', False), ('exitCode', False)):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                modules = root / 'tools/conformance-vectors/v1/current/modules'
                plans = root / 'tools/live-topology/plans-current'
                modules.mkdir(parents=True)
                plans.mkdir(parents=True)
                (modules / 'operation.vector.json').write_text(json.dumps({'operation': operation}))
                (plans / f'{operation}.json').touch()
                outcome = {'operation': operation, 'result': 'passed', 'exitCode': 0,
                           'isolatedReceipt': str(root / 'runs/fixture/result.json')}
                lane = {'coverage': [operation], 'result': 'passed', 'fullLiveAccepted': True,
                        'passed': 1, 'failed': 0, 'vectors': [outcome]}
                (outcome if field == 'exitCode' else lane)[field] = invalid
                report = {}

                def write_lane(command, *args, **kwargs):
                    output = Path(command[-1])
                    output.mkdir()
                    (output / 'live-lane.json').write_text(json.dumps(lane))

                with patch.object(ci, 'ROOT', root), patch.object(ci, 'require_prepared_provenance'), \
                        patch.object(ci, 'bounded', side_effect=write_lane), patch.object(ci, 'require_owned') as require_owned, \
                        patch.object(ci, 'execute_independent_cases') as execute_smoke, \
                        contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()) as stderr, \
                        self.assertRaises(RuntimeError) as error:
                    ci.execute_vectors_and_post_cases(evidence=root, generation=root, output=root, prepared={}, python=Path(sys.executable),
                                                     runtime=root, environment={}, report=report,
                                                     independent_receipts=[], independent_errors=[])

                lane_path = root / 'vectors/live-lane.json'
                detail = ('Complete current passing evidence for every approved live vector is required; '
                          'partial/preflight/skipped evidence is refused.'
                          f'; lane receipt: {lane_path}; runner stdout: {root / "vectors-process.stdout.txt"}')
                self.assertEqual(detail, str(error.exception))
                self.assertEqual({'result': 'failed', 'error': detail, 'failures': [], 'interrupted': [],
                                  'skippedFailFast': [], 'failFastReason': None, 'laneError': None,
                                  'receipt': str(lane_path)}, report['vectors'])
                self.assertEqual('', stdout.getvalue())
                self.assertEqual('', stderr.getvalue())
                require_owned.assert_not_called()
                execute_smoke.assert_called_once()

    def test_vector_interruption_retains_pending_and_sealed_worker_identities(self):
        for worker in ({'operation': 'fixture.interrupted', 'result': 'running'},
                       {'operation': 'fixture.interrupted', 'result': 'failed', 'exitCode': 143, 'error': 'worker canceled'}):
            with self.subTest(worker=worker), tempfile.TemporaryDirectory() as directory:
                generation = Path(directory)
                report = {}

                def interrupt(command, *args, **kwargs):
                    output = Path(command[-1])
                    output.mkdir()
                    (output / 'live-lane.json').write_text(json.dumps({'vectors': [
                        {'operation': 'fixture.failed', 'result': 'failed', 'exitCode': 1, 'error': 'semantic failure'}, worker,
                    ]}))
                    raise SystemExit(143)

                with patch.object(ci, 'require_prepared_provenance'), patch.object(ci, 'bounded', side_effect=interrupt), \
                        contextlib.redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as error:
                    ci.execute_vectors_and_post_cases(evidence=generation, generation=generation, output=generation,
                                                     prepared={}, python=Path(sys.executable),
                                                     runtime=generation, environment={}, report=report,
                                                     independent_receipts=[], independent_errors=[])
                self.assertEqual(143, error.exception.code)
                details = report['vectors']
                self.assertEqual([{'operation': 'fixture.interrupted', 'result': worker['result'], 'error': worker.get('error')}],
                                 details['interrupted'])
                self.assertEqual([{'operation': 'fixture.failed', 'result': 'failed', 'error': 'semantic failure'}], details['failures'])
                self.assertIn('interrupted Operations: fixture.interrupted;', stderr.getvalue())

    def test_case_identity_counts_skips_errors_and_budgets_are_enforced(self):
        import importlib.util
        import ci as module
        budget = module.RUN_TIMEOUT_SECONDS - len(module.INDEPENDENT_CASES) * module.INDEPENDENT_CASE_TIMEOUT - module.CLEANUP_HEADROOM_SECONDS
        remaining_budget = module.RUN_REMAINING_TIMEOUT_SECONDS - len(module.POST_VECTOR_CASES) * module.INDEPENDENT_CASE_TIMEOUT - module.CLEANUP_HEADROOM_SECONDS
        self.assertGreater(budget, 0)
        self.assertEqual(budget, remaining_budget)
        self.assertEqual(module.RUN_TIMEOUT_SECONDS, budget + len(module.INDEPENDENT_CASES) * module.INDEPENDENT_CASE_TIMEOUT + module.CLEANUP_HEADROOM_SECONDS)
        self.assertEqual(module.RUN_REMAINING_TIMEOUT_SECONDS, remaining_budget + len(module.POST_VECTOR_CASES) * module.INDEPENDENT_CASE_TIMEOUT + module.CLEANUP_HEADROOM_SECONDS)

        def load_script(name: str):
            spec = importlib.util.spec_from_file_location(name.replace('-', '_'), HERE / f'{name}.py')
            loaded = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(loaded)
            return loaded

        isolated = load_script('run-isolated')
        lane = load_script('run-vectors')
        self.assertLess(isolated.STOP_GRACE_SECONDS + isolated.KILL_GRACE_SECONDS, lane.STOP_GROUP_GRACE_SECONDS)
        self.assertLess(lane.STOP_GROUP_GRACE_SECONDS + lane.KILL_GROUP_GRACE_SECONDS, module.BOUNDED_CLEANUP_GRACE_SECONDS)
        self.assertLess(module.BOUNDED_CLEANUP_GRACE_SECONDS + module.BOUNDED_KILL_REAP_SECONDS, module.BOUNDED_KILL_AFTER_SECONDS)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'tests.xml'
            for _, class_name, method in module.INDEPENDENT_CASES:
                xml = f'<assemblies><assembly total="1" passed="1" failed="0" skipped="0" errors="0"><collection><test result="Pass" type="{class_name}" method="{method}" /></collection></assembly></assemblies>'
                path.write_text(xml)
                module.require_independent_case(path, class_name, method)
                for invalid in [xml.replace('result="Pass"', 'result="Skip"'), xml.replace('errors="0"', 'errors="1"'),
                                xml.replace(method, 'OtherTest'), xml.replace(class_name, 'OtherTests'),
                                xml.replace('total="1"', 'total="2"'), '<assemblies />']:
                    path.write_text(invalid)
                    with self.assertRaisesRegex(ValueError, 'exactly one passing, unskipped'):
                        module.require_independent_case(path, class_name, method)

    def test_remove_private_directory_path_safety_guards_protect_evidence_and_root(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            fake_root = base / 'live-repo-root'
            fake_root.mkdir()
            root_sentinel = fake_root / 'root-file.txt'
            root_sentinel.write_text('keep root\n')
            evidence = fake_root / 'evidence'
            evidence.mkdir()
            evidence_sentinel = evidence / 'evidence-file.txt'
            evidence_sentinel.write_text('keep evidence\n')
            scratch_parent = base / 'scratch'
            scratch_parent.mkdir()

            with patch.object(ci, 'ROOT', fake_root):
                # 1. Missing directory is a clean no-op.
                ci.remove_private_directory(scratch_parent / 'live-missing', evidence)

                # 2. Relative, non-Path, traversal, and root paths are refused.
                for bad in (str(scratch_parent / 'live-string'), Path('live-relative'), scratch_parent / 'live-a' / '..' / 'live-b', Path('/')):
                    with self.subTest(bad=repr(bad)), self.assertRaisesRegex(ValueError, 'absolute normalized directory path'):
                        ci.remove_private_directory(bad, evidence)

                # 3. Non-live-* directory names and empty 'live-' suffix are refused without deletion.
                for name in ('not-live-dir', 'live-'):
                    with self.subTest(name=name):
                        non_live = scratch_parent / name
                        non_live.mkdir()
                        marker = non_live / 'keep.txt'
                        marker.write_text('keep\n')
                        with self.assertRaisesRegex(ValueError, r'live-\* scratch directory'):
                            ci.remove_private_directory(non_live, evidence)
                        self.assertEqual('keep\n', marker.read_text())

                # 4. Regular file named live-* is refused without deletion.
                regular_file = scratch_parent / 'live-regular-file'
                regular_file.write_text('keep file\n')
                with self.assertRaisesRegex(ValueError, 'must be an unlinked directory'):
                    ci.remove_private_directory(regular_file, evidence)
                self.assertEqual('keep file\n', regular_file.read_text())

                # 5. Symlink named live-* pointing to evidence (or another dir) is refused without touching target or link.
                link_to_evidence = scratch_parent / 'live-link-to-evidence'
                link_to_evidence.symlink_to(evidence, target_is_directory=True)
                with self.assertRaisesRegex(ValueError, 'must be an unlinked directory'):
                    ci.remove_private_directory(link_to_evidence, evidence)
                self.assertTrue(link_to_evidence.is_symlink())
                self.assertEqual('keep evidence\n', evidence_sentinel.read_text())

                # 6. Path traversing a symlinked parent is refused without touching target.
                linked_parent = base / 'linked-scratch'
                linked_parent.symlink_to(scratch_parent, target_is_directory=True)
                real_child = scratch_parent / 'live-under-linked-parent'
                real_child.mkdir()
                (real_child / 'keep.txt').write_text('keep\n')
                with self.assertRaisesRegex(ValueError, 'must not traverse symbolic links'):
                    ci.remove_private_directory(linked_parent / 'live-under-linked-parent', evidence)
                self.assertEqual('keep\n', (real_child / 'keep.txt').read_text())

                # 7. Outside expected_parent is refused without deletion.
                other_parent = base / 'other-scratch'
                other_parent.mkdir()
                outside_dir = other_parent / 'live-outside'
                outside_dir.mkdir()
                (outside_dir / 'keep.txt').write_text('keep\n')
                with self.assertRaisesRegex(ValueError, 'outside the expected temporary root'):
                    ci.remove_private_directory(outside_dir, evidence, expected_parent=scratch_parent)
                self.assertEqual('keep\n', (outside_dir / 'keep.txt').read_text())

                # 7b. Symlinked expected_parent and symlinked ancestor of expected_parent are refused without deletion.
                nested_scratch_parent = scratch_parent / 'nested'
                nested_scratch_parent.mkdir()
                nested_private = nested_scratch_parent / 'live-under-nested'
                nested_private.mkdir()
                (nested_private / 'keep.txt').write_text('keep nested\n')
                with self.assertRaisesRegex(ValueError, 'Expected private scratch parent must not traverse symbolic links'):
                    ci.remove_private_directory(real_child, evidence, expected_parent=linked_parent)
                self.assertEqual('keep\n', (real_child / 'keep.txt').read_text())
                with self.assertRaisesRegex(ValueError, 'Expected private scratch parent must not traverse symbolic links'):
                    ci.remove_private_directory(nested_private, evidence, expected_parent=linked_parent / 'nested')
                self.assertEqual('keep nested\n', (nested_private / 'keep.txt').read_text())

                # 8. Aliasing evidence directly (evidence named live-*) is refused without deletion.
                live_evidence = base / 'live-evidence-alias'
                live_evidence.mkdir()
                (live_evidence / 'keep.txt').write_text('keep evidence alias\n')
                with self.assertRaisesRegex(ValueError, 'must not alias or overlap the evidence directory'):
                    ci.remove_private_directory(live_evidence, live_evidence)
                self.assertEqual('keep evidence alias\n', (live_evidence / 'keep.txt').read_text())

                # 9. Private directory being an ancestor of evidence is refused without deletion.
                ancestor_private = base / 'live-ancestor'
                nested_evidence = ancestor_private / 'nested/evidence'
                nested_evidence.mkdir(parents=True)
                (nested_evidence / 'keep.txt').write_text('keep nested evidence\n')
                with self.assertRaisesRegex(ValueError, 'must not alias or overlap the evidence directory'):
                    ci.remove_private_directory(ancestor_private, nested_evidence)
                self.assertEqual('keep nested evidence\n', (nested_evidence / 'keep.txt').read_text())

                # 10. Private directory nested inside evidence is refused without deletion.
                inside_evidence = evidence / 'live-inside-evidence'
                inside_evidence.mkdir()
                (inside_evidence / 'keep.txt').write_text('keep inside\n')
                with self.assertRaisesRegex(ValueError, 'must not alias or overlap the evidence directory'):
                    ci.remove_private_directory(inside_evidence, evidence)
                self.assertEqual('keep inside\n', (inside_evidence / 'keep.txt').read_text())

                # 11. Private directory aliasing or containing ROOT is refused without deletion.
                with self.assertRaisesRegex(ValueError, 'must not alias or contain the repository root'):
                    ci.remove_private_directory(fake_root, base / 'separate-evidence')
                self.assertEqual('keep root\n', root_sentinel.read_text())
                ancestor_root = base / 'live-root-parent'
                child_repo = ancestor_root / 'repo'
                child_repo.mkdir(parents=True)
                (child_repo / 'keep.txt').write_text('keep repo\n')
                with patch.object(ci, 'ROOT', child_repo):
                    with self.assertRaisesRegex(ValueError, 'must not alias or contain the repository root'):
                        ci.remove_private_directory(ancestor_root, base / 'separate-evidence')
                self.assertEqual('keep repo\n', (child_repo / 'keep.txt').read_text())

                # 12. Swapped directory inode is refused when expected_identity does not match.
                swapped = scratch_parent / 'live-swapped'
                swapped.mkdir()
                original_identity = swapped.lstat()
                swapped.rename(swapped.with_suffix('.original'))
                swapped.mkdir()
                (swapped / 'replacement.txt').write_text('keep replacement\n')
                with self.assertRaisesRegex(ValueError, 'identity changed before cleanup'):
                    ci.remove_private_directory(swapped, evidence, expected_identity=original_identity)
                self.assertEqual('keep replacement\n', (swapped / 'replacement.txt').read_text())

                # 13. Valid unlinked canonical live-* scratch directory is removed cleanly while preserving evidence and ROOT.
                valid = scratch_parent / 'live-valid123'
                (valid / 'runtime/runs/case').mkdir(parents=True)
                (valid / 'runtime/runs/case/result.json').write_text('{}')
                valid_identity = valid.lstat()
                ci.remove_private_directory(valid, evidence, expected_identity=valid_identity, expected_parent=scratch_parent)
                self.assertFalse(valid.exists())
                self.assertEqual('keep evidence\n', evidence_sentinel.read_text())
                self.assertEqual('keep root\n', root_sentinel.read_text())


if __name__ == '__main__':
    unittest.main()
