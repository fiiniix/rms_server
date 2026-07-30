# Generated for ADAQAC desktop activity sync

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('relaySystem', '0008_companytheme'),
    ]

    operations = [
        migrations.CreateModel(
            name='DesktopActivity',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('action', models.CharField(choices=[('login', 'Login'), ('logout', 'Logout'), ('connect', 'Connect Hardware'), ('disconnect', 'Disconnect Hardware'), ('read_now', 'Read Now'), ('sync_now', 'Sync Server'), ('breaker_open', 'Open Breaker'), ('breaker_close', 'Close Breaker'), ('hardware_message', 'Hardware Message'), ('settings_change', 'Settings Change'), ('other', 'Other')], max_length=32)),
                ('device_id', models.CharField(blank=True, max_length=64)),
                ('workstation', models.CharField(blank=True, max_length=120)),
                ('serial_port', models.CharField(blank=True, max_length=64)),
                ('message', models.TextField(blank=True)),
                ('payload', models.JSONField(blank=True, default=dict)),
                ('client_timestamp', models.DateTimeField(blank=True, null=True)),
                ('received_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('operator', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='desktop_activities', to=settings.AUTH_USER_MODEL)),
                ('relay', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='desktop_activities', to='relaySystem.relay')),
            ],
            options={
                'ordering': ['-received_at'],
                'indexes': [models.Index(fields=['operator', '-received_at'], name='relaySystem_operato_0744f5_idx'), models.Index(fields=['action', '-received_at'], name='relaySystem_action_91d7f2_idx'), models.Index(fields=['device_id', '-received_at'], name='relaySystem_device__be4d90_idx')],
            },
        ),
    ]

