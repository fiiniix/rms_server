from django.core.management.base import BaseCommand

from relaySystem.mqtt_consumer import run


class Command(BaseCommand):
    help = 'Run the RMS MQTT bridge that ingests hardware data and command acknowledgements.'

    def handle(self, *args, **options):
        from django.conf import settings
        cfg = settings.MQTT_BROKER
        self.stdout.write(self.style.SUCCESS('Starting RMS MQTT bridge...'))
        self.stdout.write(self.style.WARNING('=' * 72))
        self.stdout.write(self.style.WARNING('RMS MQTT BRIDGE'))
        self.stdout.write(self.style.WARNING(f"  broker     : {cfg['HOST']}:{cfg['PORT']}"))
        self.stdout.write(self.style.WARNING(f"  keepalive  : {cfg['KEEPALIVE']}s"))
        self.stdout.write(self.style.WARNING(f"  client id  : {cfg['CLIENT_ID']}"))
        self.stdout.write(self.style.WARNING(f"  topic root : {settings.MQTT_TOPIC_ROOT}"))
        self.stdout.write(self.style.WARNING('=' * 72))
        run()
