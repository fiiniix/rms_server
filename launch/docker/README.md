# Docker Launch

This path keeps Redis in a container and is the cleanest way to avoid local Redis version drift.

## What this folder does

- Starts Redis 7 in Docker
- Exposes the broker on `6379` by default
- Gives Django a stable host name for Channels

## Typical usage

1. Copy `.env.example` to `.env`.
2. Start the stack with Docker Compose.
3. Run Django locally or containerize it as well if you prefer.

For a small VPS, Docker is fine if you keep the image count low and prune old images periodically. It does use disk space, but it is usually manageable.
