#!/usr/bin/env sh
export REDIS_HOST=127.0.0.1
export REDIS_PORT=6379
export REDIS_DB=0
export REDIS_REQUIRED_MAJOR=7
export AUTO_START_REDIS=0
echo 'Start Redis 7 manually, then run:'
echo '  python manage.py runmqtt'
echo '  python manage.py runserver'
