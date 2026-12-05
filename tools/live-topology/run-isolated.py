#!/usr/bin/env python3
"""Run topology tests with private PIDs, networking and Dapr state."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time


RUNTIME_DIR = Path(os.environ.get('MCPCLI_ISOLATED_RUNTIME_DIR', Path(__file__).resolve().parent)).resolve()
COMMAND_TIMEOUT_SECONDS = 900
PREREQUISITE_TIMEOUT_SECONDS = 40
STOP_GRACE_SECONDS = 10
KILL_GRACE_SECONDS = 5


def namespaces() -> dict[str, str]:
    return {name: os.readlink('/proc/self/ns/' + name) for name in ('user', 'pid', 'net', 'mnt')}


def signal_owned(process: subprocess.Popen, signum: int) -> None:
    if process.poll() is None:
        try:
            os.killpg(process.pid, signum)
        except ProcessLookupError:
            pass


def wait_owned(process: subprocess.Popen, deadline: float) -> None:
    if process.poll() is None:
        process.wait(timeout=max(0, deadline - time.monotonic()))


def stop_owned(owned: list[tuple[str, subprocess.Popen]], cleanup) -> None:
    """Signal every surviving group before spending either phase's shared wait budget."""
    def wait_for_term(process, deadline):
        try:
            wait_owned(process, deadline)
        except subprocess.TimeoutExpired:
            pass

    term_deadline = time.monotonic() + STOP_GRACE_SECONDS
    for name, process in owned:
        cleanup(name + ':signal', signal_owned, process, signal.SIGTERM)
    for name, process in owned:
        cleanup(name, wait_for_term, process, term_deadline)

    survivors = [(name, process) for name, process in owned if process.poll() is None]
    for name, process in survivors:
        cleanup(name + ':kill', signal_owned, process, signal.SIGKILL)
    kill_deadline = time.monotonic() + KILL_GRACE_SECONDS
    for name, process in survivors:
        cleanup(name, wait_owned, process, kill_deadline)


def backup_empty_redis(run_dir: Path) -> dict:
    """Retain a provider-native genesis backup before any application can write."""
    for command, expected in ((b'*1\r\n$6\r\nDBSIZE\r\n', b':0\r\n'),
                              (b'*1\r\n$4\r\nSAVE\r\n', b'+OK\r\n')):
        with socket.create_connection(('127.0.0.1', 6379), timeout=5) as connection:
            connection.sendall(command)
            reply = b''
            while not reply.endswith(b'\r\n') and len(reply) < 128:
                fragment = connection.recv(128 - len(reply))
                if not fragment:
                    break
                reply += fragment
            if reply != expected:
                raise RuntimeError('Private Redis must be empty and its pre-application backup must succeed.')
    backup = run_dir / 'initial-empty.rdb'
    content = (run_dir / 'dump.rdb').read_bytes()
    if not content.startswith(b'REDIS'):
        raise RuntimeError('Private Redis backup has no RDB header.')
    backup.write_bytes(content)
    backup.chmod(0o400)
    proof = {'databaseSize': 0, 'createdBeforeApplications': True, 'backupFile': str(backup),
             'sha256': hashlib.sha256(content).hexdigest()}
    (run_dir / 'initial-redis-backup.json').write_text(json.dumps(proof, indent=2) + '\n')
    return proof


def inside(run_dir: Path, command: list[str]) -> int:
    outside = json.loads((run_dir / 'outside.json').read_text())
    current = namespaces()
    if os.getpid() != 1:
        raise RuntimeError('The supervisor must own this private PID namespace.')
    if any(current[key] == outside['namespaces'][key] for key in current):
        raise RuntimeError('The supervisor requires private user, PID, network and mount namespaces.')
    terminating = False
    cleaning = False

    def terminate(*_):
        nonlocal terminating
        if not terminating:
            terminating = True
            if not cleaning:
                raise SystemExit(143)

    signal.signal(signal.SIGTERM, terminate)
    # The private veth pair supplies multicast-capable networking for the topology.
    for arguments in (
        ['ip', 'link', 'set', 'lo', 'up'],
        ['ip', 'link', 'add', 'mcpcli0', 'type', 'veth', 'peer', 'name', 'mcpcli1'],
        ['ip', 'addr', 'add', '172.31.251.1/24', 'dev', 'mcpcli0'],
        ['ip', 'link', 'set', 'mcpcli0', 'up'],
        ['ip', 'link', 'set', 'mcpcli1', 'up'],
    ):
        subprocess.run(arguments, check=True, capture_output=True)

    temporary = run_dir / 'tmp'
    temporary.mkdir(mode=0o700)
    environment = os.environ.copy()
    environment.update({
        'TMPDIR': str(temporary),
        'TEMP': str(temporary),
        'TMP': str(temporary),
        # Set only after proving all four namespaces differ from the caller.
        'MCPCLI_ISOLATED_TOPOLOGY': '1',
        'GOMAXPROCS': '2',
        'DOTNET_PROCESSOR_COUNT': '2',
        'DOTNET_CLI_TELEMETRY_OPTOUT': '1',
        'HEXALITH_EVENTSTORE_TEST_REDIS_PORT': '6379',
        'HEXALITH_EVENTSTORE_TEST_PLACEMENT_PORT': '6050',
        'HEXALITH_EVENTSTORE_TEST_SCHEDULER_PORT': '6060',
        'Dapr__PlacementHostAddress': '127.0.0.1:6050',
        'Dapr__SchedulerHostAddress': '127.0.0.1:6060',
        'Dapr__GatewayHttpPort': '3501',
    })
    certificate_dir = run_dir / 'sentry-certificates'
    certificate_dir.mkdir(mode=0o700)
    sentry_config = run_dir / 'sentry-config.json'
    sentry_config.write_text(json.dumps({'apiVersion': 'dapr.io/v1alpha1', 'kind': 'Configuration',
        'metadata': {'name': 'mcpcli-private-sentry', 'namespace': 'default'},
        'spec': {'mtls': {'enabled': True, 'controlPlaneTrustDomain': 'public'}}}) + '\n')
    environment['NAMESPACE'] = 'default'
    environment['DAPR_CONTROLPLANE_TRUST_DOMAIN'] = 'public'
    environment['DAPR_CONTROLPLANE_NAMESPACE'] = 'default'
    commands = {
        'sentry': [str(RUNTIME_DIR / 'bin/sentry'), '--port', '50001', '--listen-address', '127.0.0.1',
                   '--trust-domain', 'public', '--issuer-credentials', str(certificate_dir),
                   '--config', str(sentry_config),
                   '--healthz-port', '18082', '--healthz-listen-address', '127.0.0.1',
                   '--enable-metrics=false', '--log-level', 'warn'],
        'redis': [str(RUNTIME_DIR / 'bin/redis-server'), '--bind', '127.0.0.1', '--port', '6379',
                  '--save', '', '--appendonly', 'no', '--dir', str(run_dir), '--loglevel', 'warning'],
        'placement': [str(RUNTIME_DIR / 'bin/placement'), '--port', '6050', '--listen-address', '0.0.0.0',
                      '--healthz-port', '18080', '--healthz-listen-address', '127.0.0.1',
                      '--enable-metrics=false', '--log-level', 'warn', '--tls-enabled',
                      '--trust-domain', 'public', '--sentry-address', '127.0.0.1:50001',
                      '--trust-anchors-file', str(certificate_dir / 'ca.crt')],
        'scheduler': [str(RUNTIME_DIR / 'bin/scheduler'), '--port', '6060', '--listen-address', '0.0.0.0',
                      '--healthz-port', '18081', '--healthz-listen-address', '127.0.0.1',
                      '--enable-metrics=false', '--log-level', 'warn',
                      '--etcd-data-dir', str(run_dir / 'scheduler-data'),
                      '--override-broadcast-host-port', '127.0.0.1:6060', '--tls-enabled',
                      '--trust-domain', 'public', '--sentry-address', '127.0.0.1:50001',
                      '--trust-anchors-file', str(certificate_dir / 'ca.crt')],
    }
    processes: dict[str, subprocess.Popen] = {}
    child = None
    logs = []
    result = {'namespaces': current, 'supervisorPid': os.getpid(), 'services': {}, 'command': command,
              'commandExitCode': 1,
              'environmentOverrides': {key: environment[key] for key in environment if key in (
                  'MCPCLI_ISOLATED_TOPOLOGY', 'GOMAXPROCS', 'DOTNET_PROCESSOR_COUNT', 'HEXALITH_EVENTSTORE_TEST_REDIS_PORT',
                  'HEXALITH_EVENTSTORE_TEST_PLACEMENT_PORT',
                  'HEXALITH_EVENTSTORE_TEST_SCHEDULER_PORT', 'Dapr__PlacementHostAddress',
                  'Dapr__SchedulerHostAddress', 'Dapr__GatewayHttpPort', 'NAMESPACE',
                  'DAPR_CONTROLPLANE_TRUST_DOMAIN', 'DAPR_CONTROLPLANE_NAMESPACE', 'TMPDIR', 'TEMP', 'TMP')}}
    try:
        for name, arguments in commands.items():
            log = (run_dir / (name + '.log')).open('wb')
            logs.append(log)
            process = subprocess.Popen(arguments, cwd=run_dir, env=environment,
                                       stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            processes[name] = process
            result['services'][name] = {'pid': process.pid, 'arguments': arguments}
            if name == 'sentry':
                deadline = time.monotonic() + PREREQUISITE_TIMEOUT_SECONDS
                certificate_files = ['ca.crt', 'issuer.crt', 'issuer.key']
                while not all((certificate_dir / filename).is_file() for filename in certificate_files):
                    if process.poll() is not None:
                        raise RuntimeError(f'Sentry exited before generating certificates: {process.returncode}')
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Private Sentry certificates were not ready')
                    time.sleep(0.1)
                trust_anchors = (certificate_dir / 'ca.crt').read_text()
                certificate_chain = (certificate_dir / 'issuer.crt').read_text()
                certificate_key = (certificate_dir / 'issuer.key').read_text()
                environment.update({
                    'DAPR_TRUST_ANCHORS': trust_anchors,
                    'DAPR_CERT_CHAIN': certificate_chain,
                    'DAPR_CERT_KEY': certificate_key,
                    'NAMESPACE': 'default',
                })
                result['mtls'] = {'enabled': True, 'trustDomain': 'public', 'namespace': 'default',
                                  'sentryAddress': '127.0.0.1:50001',
                                  'certificateValuesWithheld': True}
        deadline = time.monotonic() + PREREQUISITE_TIMEOUT_SECONDS
        for port in (50001, 6379, 6050, 6060):
            while True:
                for name, process in processes.items():
                    if process.poll() is not None:
                        raise RuntimeError(f'{name} exited before prerequisites were ready: {process.returncode}')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=1) as connection:
                        if port == 6379:
                            connection.sendall(b'*1\r\n$4\r\nPING\r\n')
                            if not connection.recv(128).startswith(b'+PONG'):
                                raise RuntimeError('Private Redis did not respond with PONG.')
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f'Private prerequisite port {port} did not become reachable')
                    time.sleep(0.1)
        probe = subprocess.run(['dapr', 'list', '--output', 'json'], env=environment,
                               text=True, capture_output=True, timeout=10)
        detail = probe.stderr.strip()
        if len(detail) > 512:
            detail = detail[:512] + '...'
        result['daprBeforeCommand'] = {'exitCode': probe.returncode, 'stderr': detail}
        if probe.returncode != 0:
            raise RuntimeError(f'Private Dapr registration probe exited {probe.returncode}. stderr: {detail}')
        result['daprBeforeCommand']['applications'] = json.loads(probe.stdout)
        if result['daprBeforeCommand']['applications'] != []:
            raise RuntimeError('Private Dapr environment contains pre-existing applications.')
        result['initialRedisBackup'] = backup_empty_redis(run_dir)
        environment['MCPCLI_ISOLATED_REDIS_BACKUP_RECEIPT'] = str(run_dir / 'initial-redis-backup.json')
        result['prerequisitesReady'] = True
        print('Private Sentry, Redis, TLS placement and TLS scheduler are ready; Dapr has no pre-existing applications.', flush=True)
        with (run_dir / 'command.stdout.txt').open('wb') as output, (run_dir / 'command.stderr.txt').open('wb') as error:
            child = subprocess.Popen(command, cwd=outside['cwd'], env=environment,
                                     stdout=output, stderr=error, start_new_session=True)
            started = time.monotonic()
            try:
                result['commandExitCode'] = child.wait(timeout=COMMAND_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                result['commandExitCode'] = 124
            result['commandElapsedSeconds'] = round(time.monotonic() - started, 3)
        if result['commandExitCode'] == 0:
            for name, process in processes.items():
                if process.poll() is not None:
                    raise RuntimeError(f'{name} exited while the command ran: {process.returncode}')
        print(f"Command completed: exit {result['commandExitCode']}; logs: {run_dir}", flush=True)
    except Exception as exception:
        result['error'] = {'type': type(exception).__name__, 'message': str(exception)}
        result['commandExitCode'] = 1
        print(f'Private environment failed: {type(exception).__name__}: {exception}', flush=True)
    except SystemExit as interrupted:
        result['commandExitCode'] = interrupted.code
        raise
    finally:
        cleaning = True
        cleanup_errors = {}

        def cleanup(name, action, *args, **kwargs):
            try:
                action(*args, **kwargs)
            except SystemExit as interrupted:
                result['commandExitCode'] = interrupted.code
                cleanup_errors[name] = type(interrupted).__name__
            except Exception as error:
                cleanup_errors[name] = type(error).__name__

        for private_key in certificate_dir.glob('*.key'):
            cleanup(private_key.name, private_key.unlink, missing_ok=True)
        owned = list(reversed(list(processes.items())))
        if child is not None:
            owned.insert(0, ('command', child))
        stop_owned(owned, cleanup)
        for log in logs:
            cleanup(Path(log.name).name, log.close)
        if cleanup_errors:
            result['cleanupErrors'] = cleanup_errors
            if result['commandExitCode'] == 0:
                result['commandExitCode'] = 1
        if terminating:
            result['commandExitCode'] = 143
        result['ownedInfrastructureStopped'] = {name: process.poll() for name, process in processes.items()}
        (run_dir / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    return result['commandExitCode']


if __name__ == '__main__':
    if not os.environ.get('MCPCLI_ISOLATED_RUNTIME_DIR', '').strip():
        sys.exit('MCPCLI_ISOLATED_RUNTIME_DIR must name a prepared private runtime directory.')
    if sys.argv[1:2] == ['--inside']:
        sys.exit(inside(Path(sys.argv[2]), sys.argv[4:]))
    command = sys.argv[1:]
    if command[:1] == ['--']:
        command = command[1:]
    if not command:
        sys.exit('A command to execute is required.')
    runs = RUNTIME_DIR / 'runs'
    runs.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix='case-', dir=runs))
    (run_dir / 'outside.json').write_text(json.dumps({'namespaces': namespaces(), 'cwd': os.getcwd()}, indent=2) + '\n')
    print('Isolated run:', run_dir, flush=True)
    completed = subprocess.run(['unshare', '--user', '--map-root-user', '--net', '--pid', '--mount',
                                '--fork', '--mount-proc', sys.executable, str(Path(__file__).resolve()),
                                '--inside', str(run_dir), '--', *command])
    sys.exit(completed.returncode)
