#!/usr/bin/env python3
"""Historical bootstrap recovery script (unwired legacy workflow; superseded by central Hexalith.Builds release)."""

import argparse
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import ZipFile


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
# Shared with the paired publisher; historical verification always passes pushed=False.
PUBLIC_DOWNLOAD_ATTEMPTS = 91
PUBLIC_DOWNLOAD_DELAY_SECONDS = 10


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), SCRIPT_DIRECTORY / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def content(path):
    # NuGet adds a repository signature; core properties record the packing NuGet version.
    # All consumer content, including nuspec, compile DLL, analyzer and README, must match.
    with ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()
                if name != '.signature.p7s' and not name.startswith('package/services/metadata/core-properties/')}


def verify_source(phase, version):
    subprocess.run(['python3', str(SCRIPT_DIRECTORY / 'verify-release-source.py'),
                    '--tagged-recovery', version, '--',
                    os.environ.get('DISPATCH_SHA', ''), os.environ.get('DISPATCH_REF', ''), phase], check=True)


def verify_public_signature(package):
    """Require NuGet signature verification on the complete public archive."""
    try:
        subprocess.run(['dotnet', 'nuget', 'verify', '--all', str(package.resolve())],
                       check=True, capture_output=True, timeout=120)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as error:
        raise ValueError(f'Public NuGet signature verification failed for {package.name}: {type(error).__name__}.') from None


def download_public_package(url, downloaded, pushed):
    # Newly pushed packages can return 404 while NuGet processes them. Existing
    # packages and every other uncertain response still fail immediately.
    attempts = PUBLIC_DOWNLOAD_ATTEMPTS if pushed else 1
    for attempt in range(attempts):
        try:
            with urlopen(url, timeout=30) as response:
                if response.status != 200:
                    raise HTTPError(url, response.status, 'unexpected package download status', None, None)
                package_bytes = response.read()
        except HTTPError as error:
            error.close()
            if error.code == 404 and attempt + 1 < attempts:
                print(f'Waiting for the pushed package to become public ({attempt + 1}/{attempts}).', flush=True)
                time.sleep(PUBLIC_DOWNLOAD_DELAY_SECONDS)
                continue
            failure = f'HTTP {error.code}'
        except Exception as error:
            failure = type(error).__name__
        else:
            downloaded.write_bytes(package_bytes)
            verify_public_signature(downloaded)
            return
        raise ValueError(f'Could not verify the public package: uncertain registry response ({failure})') from None


def recover(version, phase):
    request = load_script('release-request')
    request.validate_request(version, phase)
    if phase != 'bootstrap':
        raise ValueError('Bootstrap recovery refuses paired publication; evidence-based paired recovery is manual.')
    verify_source(phase, version)
    staging = Path('nupkgs/bootstrap')
    subprocess.run(['python3', str(SCRIPT_DIRECTORY / 'validate-release-packages.py'), '--', str(staging), version, phase], check=True)
    package_name = f'Hexalith.McpCli.Abstractions.{version}.nupkg'
    prepared = staging / package_name
    load_script('release-receipt').verify_receipt('nupkgs/bootstrap.sha256', prepared,
                                                 os.environ.get('DISPATCH_SHA', ''))
    if not request.version_is_published(version):
        raise ValueError(f'Historical bootstrap recovery requires already-public Hexalith.McpCli.Abstractions {version}; publication is forbidden.')
    print(f'Hexalith.McpCli.Abstractions {version} is already published; verification only, without a second push.')

    with tempfile.TemporaryDirectory() as temporary:
        public = Path(temporary) / 'public'
        public.mkdir()
        downloaded = public / package_name
        url = (f'https://api.nuget.org/v3-flatcontainer/hexalith.mcpcli.abstractions/{version.lower()}/'
               f'hexalith.mcpcli.abstractions.{version.lower()}.nupkg')
        download_public_package(url, downloaded, pushed=False)
        subprocess.run(['python3', str(SCRIPT_DIRECTORY / 'validate-release-packages.py'), '--', str(public), version, phase], check=True)
        if content(prepared) != content(downloaded):
            raise ValueError('The published package content does not match the tagged bootstrap package.')
        subprocess.run(['bash', str(SCRIPT_DIRECTORY / 'smoke-bootstrap-consumer.sh'), version, str(public),
                        str(Path(temporary) / 'consumer')], check=True)
        verify_source(phase, version)
        print(f'Verified public package {url} SHA-256 {hashlib.sha256(downloaded.read_bytes()).hexdigest()}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    parser.add_argument('phase')
    args = parser.parse_args()
    try:
        recover(args.version, args.phase)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Bootstrap recovery failed: {error}\n')


if __name__ == '__main__':
    main()
