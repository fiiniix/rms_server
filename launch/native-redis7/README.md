# Native Redis 7 Launch

Use this path when you want the simplest non-Docker setup.

## Required pieces

- Python virtualenv
- Django app
- Redis 7.x installed on the machine
- MQTT broker (Mosquitto / EMQX / HiveMQ / etc.)

## Environment

Set these variables if needed:

- `REDIS_HOST=127.0.0.1`
- `REDIS_PORT=6379`
- `REDIS_DB=0`
- `REDIS_REQUIRED_MAJOR=7`
- `AUTO_START_REDIS=0` if you want to start Redis yourself

## Start order

1. Start Redis 7.
2. Run `python manage.py runmqtt`.
3. Run `python manage.py runserver`.

If Redis is older than 5, Channels will fail. Redis 7 is the recommended target for this project.
