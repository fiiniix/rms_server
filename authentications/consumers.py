import json
from asgiref.sync import async_to_sync
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.generic.websocket import WebsocketConsumer
import logging
from channels.db import database_sync_to_async
from relaySystem.models import Station, Data
from .models import Notification

'''
logger = logging.getLogger(__name__)

class NotificationConsumer(AsyncWebsocketConsumer):
	async def connect(self):
		self.user = self.scope["user"]
		self.group_name = f"user_{self.user.id}"

		# Add this user to a group to receive notifications
		await self.channel_layer.group_add(
			self.group_name,
			self.channel_name
		)
		logger.info(f"User {self.user.id} connected to group {self.group_name}")
		await self.accept()

	async def disconnect(self, close_code):
		await self.channel_layer.group_discard(
			self.group_name,
			self.channel_name
		)
	
	async def send_notification(self, event):
		message = event['message']
		station_code = event['station_code']
		timestamp = event['timestamp']

		await self.send(text_data=json.dumps({
			'message': message,
				'station_code': station_code,
				'timestamp': timestamp,	
		}))
	





class NotificationConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.user = self.scope["user"]
        self.group_name = f"user_{self.user.id}"

        # Add this user to a group to receive notifications
        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name
        )

    async def receive(self, text_data):
        # When a message is received, we can broadcast it to the group
        text_data_json = json.loads(text_data)
        message = text_data_json['message']

        await self.channel_layer.group_send(
            self.group_name,
            {
                'type': 'send_notification',
                'message': message
            }
        )

    async def send_notification(self, event):
        message = event['message']

        await self.send(text_data=json.dumps({
            'message': message
        }))
'''

