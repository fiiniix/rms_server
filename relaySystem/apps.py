from django.apps import AppConfig


class RelaySystemConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'relaySystem'
    verbose_name = 'Relay Monitor System'

    def ready(self):
        # Import signal handlers (notifications, MQTT bridge, etc.)
        try:
            from . import signals  # noqa: F401
        except ImportError:
            pass

        self._maybe_start_redis()

    def _maybe_start_redis(self):
        """Start a local Redis server for dev-time realtime updates when needed."""
        try:
            from django.conf import settings
            import os
            import re
            import shutil
            import socket
            import subprocess

            if not getattr(settings, 'DEBUG', False):
                return
            if os.environ.get('AUTO_START_REDIS', '1') != '1':
                return
            if os.environ.get('RUN_MAIN') != 'true':
                return

            host = os.environ.get('REDIS_HOST', '127.0.0.1')
            port = int(os.environ.get('REDIS_PORT', 6379))

            sock = socket.socket()
            sock.settimeout(0.5)
            try:
                if sock.connect_ex((host, port)) == 0:
                    return
            finally:
                sock.close()

            redis_server = shutil.which('redis-server')
            if not redis_server:
                return

            version_probe = subprocess.run(
                [redis_server, '--version'],
                capture_output=True,
                text=True,
                check=False,
            )
            version_text = (version_probe.stdout or version_probe.stderr or '').strip()
            match = re.search(r'v=(\d+)\.(\d+)\.(\d+)', version_text)
            if match and int(match.group(1)) < 5:
                print(
                    f'[rms] redis-server {version_text} is too old for channels_redis; '
                    f'please use Redis 7 for realtime updates.'
                )
                return

            creationflags = 0
            if os.name == 'nt':
                creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

            subprocess.Popen(
                [redis_server, '--bind', host, '--port', str(port), '--save', '', '--appendonly', 'no'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        except Exception:
            # Keep startup resilient; Redis can still be started manually.
            pass
