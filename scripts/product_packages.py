"""Product-only package byte checks and isolated-consumer primitives."""

import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

from evidence_redaction import sanitized
from retained_output import OUTPUT_LIMIT, read_capped

ROOT = Path(__file__).resolve().parents[1]
PAIR = ["Hexalith.McpCli.Abstractions", "Hexalith.McpCli"]

if os.name == 'nt':
    import ctypes
    from ctypes import wintypes
    import msvcrt

    _windows_files = ctypes.WinDLL('kernel32', use_last_error=True)
    _windows_files.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
        wintypes.DWORD, wintypes.HANDLE,
    ]
    _windows_files.CreateFileW.restype = wintypes.HANDLE
    _windows_files.GetFileType.argtypes = [wintypes.HANDLE]
    _windows_files.GetFileType.restype = wintypes.DWORD
    _windows_files.GetFileInformationByHandleEx.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    ]
    _windows_files.GetFileInformationByHandleEx.restype = wintypes.BOOL
    _windows_files.CloseHandle.argtypes = [wintypes.HANDLE]
    _windows_files.CloseHandle.restype = wintypes.BOOL

    _INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    _GENERIC_READ = 0x80000000
    _FILE_SHARE_READ_WRITE_DELETE = 0x00000007
    _OPEN_EXISTING = 3
    _FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    _FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
    _FILE_TYPE_DISK = 1
    _FILE_ATTRIBUTE_TAG_INFO_CLASS = 9  # FileAttributeTagInfo

    class _FileAttributeTagInfo(ctypes.Structure):
        _fields_ = [('FileAttributes', wintypes.DWORD), ('ReparseTag', wintypes.DWORD)]

    def _open_windows_regular(name, flags):
        # Open the leaf itself, then check those attributes without reopening its name.
        handle = _windows_files.CreateFileW(
            name, _GENERIC_READ, _FILE_SHARE_READ_WRITE_DELETE, None, _OPEN_EXISTING,
            _FILE_FLAG_OPEN_REPARSE_POINT | _FILE_FLAG_BACKUP_SEMANTICS, None,
        )
        if handle == _INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        descriptor = None
        try:
            if _windows_files.GetFileType(handle) != _FILE_TYPE_DISK:
                raise ValueError('Evidence must be a regular file.')
            info = _FileAttributeTagInfo()
            if not _windows_files.GetFileInformationByHandleEx(
                    handle, _FILE_ATTRIBUTE_TAG_INFO_CLASS, ctypes.byref(info), ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.FileAttributes & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_DIRECTORY):
                raise ValueError('Evidence must be a regular file.')
            descriptor = msvcrt.open_osfhandle(handle, flags | os.O_BINARY | os.O_NOINHERIT)
            return descriptor
        finally:
            # The CRT owns the handle only after open_osfhandle succeeds.
            if descriptor is None:
                _windows_files.CloseHandle(handle)


def git(*args, cwd=None):
    """Read Git metadata from the original objects, even with local replacement refs."""
    return subprocess.run(
        ['git', '--no-replace-objects', *args], cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


def source_sha(*, cwd=None):
    return git('rev-parse', 'HEAD', cwd=cwd)


def source_changes(*, cwd=None):
    # Qualified submodule worktrees can differ from the root gitlinks. Staged gitlink edits still change the root.
    return (git('status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=all', cwd=cwd)
            or git('diff', '--cached', '--name-only', '--ignore-submodules=none', '--', cwd=cwd))


def digest_stream(stream):
    hasher = hashlib.sha256()
    while chunk := stream.read(1024 * 1024):
        hasher.update(chunk)
    return hasher.hexdigest()


def digest(path):
    with Path(path).open('rb') as stream:
        return digest_stream(stream)


def canonical_digest(payload: dict) -> str:
    """Hash a deterministic JSON representation without its outer digest key."""
    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(canonical).hexdigest()


def read_json_with_digest(path, *, max_bytes=None):
    path = Path(path)
    limit = OUTPUT_LIMIT if max_bytes is None else max_bytes
    if os.name != 'nt' and path.is_symlink():
        raise ValueError('Evidence must be a regular file.')

    def open_regular(name, flags):
        if os.name == 'nt':
            return _open_windows_regular(name, flags)
        return os.open(name, flags | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))

    try:
        with open(path, 'rb', opener=open_regular) as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError('Evidence must be a regular file.')
            content, size = read_capped(stream, limit)
    except OSError as error:
        if (error.errno in (errno.ELOOP, errno.EISDIR, errno.ENOENT, errno.ENOTDIR,
                            errno.ENXIO, getattr(errno, 'EOPNOTSUPP', -1))
                or (os.name != 'nt' and error.errno == errno.EACCES and path.is_dir())):
            raise ValueError('Evidence must be a regular file.') from error
        raise
    if content is None:
        raise ValueError(f'Evidence exceeds the size limit ({size} bytes).')
    try:
        document = json.loads(content.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        raise ValueError('Evidence must contain valid JSON.') from error
    if not isinstance(document, dict):
        raise ValueError('Evidence must contain a JSON object.')
    return document, hashlib.sha256(content).hexdigest()


def read_json(path):
    return read_json_with_digest(path)[0]


def write_new(path, value):
    path = Path(path)
    with path.open('x', encoding='utf-8', newline='\n') as output:
        json.dump(value, output, indent=2, sort_keys=True)
        output.write('\n')


def packages(staging, version, *, max_archive_bytes=None):
    validate_version(version)
    staging = Path(staging)
    expected = {f'{package}.{version}.nupkg' for package in PAIR}
    if staging.is_symlink() or not staging.is_dir() or {p.name for p in staging.iterdir()} != expected:
        raise ValueError('Staging must contain exactly the manifest pair and no other files.')
    for path in staging.iterdir():
        if path.is_symlink() or not path.is_file():
            raise ValueError('Staged packages must be regular files.')
        if max_archive_bytes is not None and path.stat().st_size > max_archive_bytes:
            raise ValueError(f'Package archive exceeds size limit: {path}')
    return {name: digest(staging / name) for name in sorted(expected)}


def check_prepared(staging, receipt):
    return check_prepared_with_digest(staging, receipt)[0]


def check_prepared_with_digest(staging, receipt, *, expected_sha256=None):
    """Validate the package binding and return the digest of the same receipt snapshot."""
    receipt, receipt_sha256 = read_json_with_digest(receipt)
    if expected_sha256 is not None and receipt_sha256 != expected_sha256:
        raise ValueError('The immutable preparation receipt changed.')
    if (receipt.get('schema') not in ('mcpcli-product-packages/v1', 'mcpcli-paired-preparation/v1')
            or not isinstance(receipt.get('source_sha'), str)
            or re.fullmatch('[0-9a-f]{40}', receipt['source_sha']) is None
            or not isinstance(receipt.get('version'), str)
            or receipt.get('packages') != packages(staging, receipt['version'])):
        raise ValueError('Preparation receipt does not bind these package bytes and source.')
    return receipt, receipt_sha256


def require_unchanged_preparation(receipt, expected_sha256, message='The immutable preparation receipt changed.'):
    """Recheck an accepted receipt at the point where a consumer seals its evidence."""
    try:
        _, observed_sha256 = read_json_with_digest(receipt)
    except (OSError, ValueError) as error:
        raise ValueError(message) from error
    if observed_sha256 != expected_sha256:
        raise ValueError(message)


def validate_version(version: str) -> None:
    # NuGet drops build metadata from package identity; semantic-release emits none.
    numeric = r"(?:0|[1-9][0-9]*)"
    identifier = rf"(?:{numeric}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    if re.fullmatch(rf"{numeric}\.{numeric}\.{numeric}(?:-{identifier}(?:\.{identifier})*)?", version) is None:
        raise ValueError(f"Invalid release version: {version}")
    if any(len(component) > 10 or int(component) > 2_147_483_647
           for component in version.split('-', 1)[0].split('.')):
        raise ValueError(f"Invalid release version: {version}; numeric components exceed the NuGet limit")


def bootstrap_target_framework(version):
    """Bind bootstrap package and consumer checks to the checked-out source."""
    project = 'src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj'
    result = subprocess.run(['dotnet', 'msbuild', project, '-nologo', '-tl:off', '-p:Configuration=Release',
                             f'-p:Version={version}', '-getProperty:TargetFramework,TargetFrameworks'],
                            check=True, capture_output=True, text=True)
    properties = json.loads(result.stdout)['Properties']
    framework = properties['TargetFramework']
    if framework not in ('net10.0', 'net11.0') or properties['TargetFrameworks']:
        raise ValueError('Bootstrap source must target only net10.0 or net11.0.')
    return framework


def failure_detail(error):
    detail = str(error)
    if isinstance(error, subprocess.CalledProcessError) and error.stderr:
        stderr = error.stderr.decode('utf-8', errors='replace') if isinstance(error.stderr, bytes) else error.stderr
        detail += f"\n{stderr.strip()}"
    detail = sanitized(detail)
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", detail)
