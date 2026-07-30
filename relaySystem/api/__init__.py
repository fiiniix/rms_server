# relaySystem/api/__init__.py
"""
REST API endpoints for the Relay Monitor System.

Exposed under /api/v1/ from the main URL configuration. The endpoints
provide:
  * HTTPS ingestion of relay data (fallback for devices that cannot
    use MQTT, e.g. Arduino Nano behind a NAT).
  * Querying of latest / historical relay data.
  * Issue and inspect control commands.
"""

default_app_config = 'relaySystem.api.apps.RelayApiConfig'
