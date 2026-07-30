@echo off
setlocal
set REDIS_HOST=127.0.0.1
set REDIS_PORT=6379
set REDIS_DB=0
set REDIS_REQUIRED_MAJOR=7
set AUTO_START_REDIS=0
echo Start Redis 7 manually, then run:
echo   python manage.py runmqtt
echo   python manage.py runserver
