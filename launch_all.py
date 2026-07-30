#!/usr/bin/env python3
"""Start the RMS stack in one command."""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / 'logs'


def port_open(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.5)
    try:
        return sock.connect_ex((host, port)) == 0
    finally:
        sock.close()


def redis_version(host: str, port: int) -> str | None:
    redis_cli = shutil.which('redis-cli')
    if not redis_cli:
        return None
    try:
        result = subprocess.run(
            [redis_cli, '-h', host, '-p', str(port), 'INFO', 'server'],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    output = (result.stdout or '') + '\n' + (result.stderr or '')
    match = re.search(r'redis_version:(\d+)\.(\d+)\.(\d+)', output)
    if not match:
        return None
    return match.group(0).split(':', 1)[1]


def major_version(version: str | None) -> int | None:
    if not version:
        return None
    match = re.match(r'^(\d+)\.(\d+)\.(\d+)', version)
    if not match:
        return None
    return int(match.group(1))


def spawn(cmd, *, cwd=None, env=None, title=None, log_name=None):
    creationflags = 0
    startupinfo = None
    stdout = subprocess.PIPE if log_name else None
    stderr = subprocess.STDOUT if log_name else None
    log_file = None
    if log_name:
        LOG_DIR.mkdir(exist_ok=True)
        log_path = LOG_DIR / log_name
        log_file = open(log_path, 'w', encoding='utf-8', buffering=1)
        log_file.write(f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] starting {log_name}\n')
    if os.name == 'nt':
        creationflags = getattr(subprocess, 'CREATE_NEW_CONSOLE', 0)
    if title and os.name == 'nt':
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=stdout,
        stderr=stderr,
        text=True,
        bufsize=1,
        creationflags=creationflags,
        startupinfo=startupinfo,
    )
    if log_file is not None and proc.stdout is not None:
        def _pump():
            for line in proc.stdout:
                sys.stdout.write(f'[{log_name}] {line}')
                sys.stdout.flush()
                log_file.write(line)
            log_file.close()
        threading.Thread(target=_pump, daemon=True).start()
    return proc


def start_native_redis(host: str, port: int):
    redis_server = shutil.which('redis-server')
    if not redis_server:
        raise SystemExit('redis-server not found on PATH. Install Redis 7 or use --docker-redis.')
    if port_open(host, port):
        version = redis_version(host, port)
        if major_version(version) is not None and major_version(version) < 5:
            raise SystemExit(
                f'Redis {version} is already running on {host}:{port}, but Channels needs Redis 5+. '
                'Stop the old Redis service and start Redis 7 instead.'
            )
        print(f'[launcher] Redis already listening on {host}:{port}' + (f' (v{version})' if version else ''))
        return None
    print(f'[launcher] starting Redis on {host}:{port}')
    return spawn([
        redis_server,
        '--bind', host,
        '--port', str(port),
        '--save', '',
        '--appendonly', 'no',
    ], cwd=ROOT, log_name='redis.log')


def start_docker_redis(port: int):
    compose = ROOT / 'launch' / 'docker' / 'docker-compose.yml'
    if not compose.exists():
        raise SystemExit(f'Docker compose file not found: {compose}')
    if shutil.which('docker') is None:
        raise SystemExit('docker not found on PATH. Install Docker Desktop / Docker Engine first.')
    print('[launcher] starting Redis via Docker Compose')
    return spawn(['docker', 'compose', '-f', str(compose), 'up', '-d'], cwd=compose.parent, log_name='docker-redis.log')


def wait_for_port(host: str, port: int, label: str, timeout: int = 30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open(host, port):
            print(f'[launcher] {label} ready on {host}:{port}')
            return
        time.sleep(0.5)
    raise SystemExit(f'{label} did not become ready on {host}:{port}')


def main():
    parser = argparse.ArgumentParser(description='Start Redis, MQTT bridge, and Django server.')
    parser.add_argument('--mode', choices=['native', 'docker'], default=os.environ.get('RMS_LAUNCH_MODE', 'native'))
    parser.add_argument('--host', default=os.environ.get('REDIS_HOST', '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.environ.get('REDIS_PORT', 6379)))
    parser.add_argument('--server', choices=['daphne', 'runserver'], default=os.environ.get('RMS_SERVER_CMD', 'daphne'))
    parser.add_argument('--no-mqtt', action='store_true')
    args = parser.parse_args()

    env = os.environ.copy()
    env.setdefault('DJANGO_SETTINGS_MODULE', 'rms.settings')
    env.setdefault('REDIS_HOST', args.host)
    env.setdefault('REDIS_PORT', str(args.port))
    env.setdefault('REDIS_DB', '0')
    env.setdefault('REDIS_REQUIRED_MAJOR', '7')
    env.setdefault('REDIS_URL', f'redis://{args.host}:{args.port}/0')
    env.setdefault('AUTO_START_REDIS', '0')

    if args.mode == 'docker':
        start_docker_redis(args.port)
    else:
        start_native_redis(args.host, args.port)

    wait_for_port(args.host, args.port, 'Redis')

    procs = []
    if not args.no_mqtt:
        print('[launcher] starting MQTT bridge')
        procs.append(spawn([sys.executable, 'manage.py', 'runmqtt'], cwd=ROOT, env=env, log_name='mqtt.log'))

    print(f'[launcher] starting web server via {args.server}')
    if args.server == 'daphne':
        procs.append(spawn([sys.executable, '-m', 'daphne', '-b', '0.0.0.0', '-p', '8008', 'rms.asgi:application'], cwd=ROOT, env=env, log_name='web.log'))
    else:
        procs.append(spawn([sys.executable, 'manage.py', 'runserver', '0.0.0.0:8008'], cwd=ROOT, env=env, log_name='web.log'))


    print('[launcher] stack started. Press Ctrl+C in the terminal that launched this script to stop it.')
    try:
        for proc in procs:
            proc.wait()
    except KeyboardInterrupt:
        print('\n[launcher] shutting down...')
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
        for proc in procs:
            if proc.poll() is None:
                proc.kill()


if __name__ == '__main__':
    main()
