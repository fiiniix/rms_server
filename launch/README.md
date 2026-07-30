# Launch Options

This project supports two clean startup paths for realtime WebSocket updates.

1. `native-redis7/` - run Django locally and connect to a local Redis 7 server.
2. `docker/` - run Redis inside Docker, while Django can run either locally or in its own container.

Choose one path and keep the Redis host/port aligned with `rms/settings.py`.
