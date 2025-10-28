import json
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.utils import timezone
from asgiref.sync import sync_to_async

#     async def connect(self):
#         self.room_uuid = self.scope["url_route"]["kwargs"]["room_uuid"]
#         self.room_group_name = f"chat_{self.room_uuid}"
#         self.user = self.scope["user"]

#         # Join room group
#         await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        
#         # Also join user's personal group for notifications
#         if self.user.is_authenticated:
#             self.user_group_name = f"user_{self.user.uuid}"
#             await self.channel_layer.group_add(self.user_group_name, self.channel_name)

#         await self.accept()

#         # Send connection confirmation
#         await self.send(text_data=json.dumps({
#             'type': 'connection_established',
#             'room_uuid': self.room_uuid,
#             'user': str(self.user.uuid) if self.user.is_authenticated else None
#         }))

#     async def disconnect(self, close_code):
#         # Leave room group
#         await self.channel_layer.group_discard(self.room_group_name, self.channel_name)
        
#         # Leave user group
#         if hasattr(self, 'user_group_name'):
#             await self.channel_layer.group_discard(self.user_group_name, self.channel_name)

#     async def receive(self, text_data):
#         try:
#             data = json.loads(text_data)
#             message_type = data.get("type", "message")
            
#             if message_type == "message":
#                 await self.handle_message(data)
#             elif message_type == "typing":
#                 await self.handle_typing_indicator(data)
#             elif message_type == "read_receipt":
#                 await self.handle_read_receipt(data)
#         except json.JSONDecodeError:
#             await self.send(text_data=json.dumps({
#                 'type': 'error',
#                 'message': 'Invalid JSON format'
#             }))

#     async def handle_message(self, data):
#         message = data.get("message")
#         sender_uuid = data.get("sender_uuid")
#         file_path = data.get("file_path")

#         if not sender_uuid or not self.user.is_authenticated:
#             return

#         # Save message to database
#         chat_message = await self.save_message(
#             room_uuid=self.room_uuid,
#             sender_uuid=sender_uuid,
#             message=message,
#             file_path=file_path,
#         )

#         # Serialize message
#         from api.serializers import ChatMessageSerializer
#         serialized_msg = await sync_to_async(
#             lambda: ChatMessageSerializer(chat_message).data
#         )()

#         # Send to room group
#         await self.channel_layer.group_send(
#             self.room_group_name,
#             {
#                 "type": "chat_message",
#                 "data": serialized_msg,
#             }
#         )

#     async def handle_typing_indicator(self, data):
#         """Handle typing indicator"""
#         is_typing = data.get("is_typing", False)
        
#         await self.channel_layer.group_send(
#             self.room_group_name,
#             {
#                 "type": "typing_indicator",
#                 "data": {
#                     "user_uuid": str(self.user.uuid),
#                     "username": self.user.userName,
#                     "is_typing": is_typing
#                 }
#             }
#         )

#     async def handle_read_receipt(self, data):
#         """Handle message read receipts"""
#         message_uuid = data.get("message_uuid")
        
#         if message_uuid:
#             await self.update_message_status(message_uuid, "read")
            
#             await self.channel_layer.group_send(
#                 self.room_group_name,
#                 {
#                     "type": "read_receipt",
#                     "data": {
#                         "message_uuid": message_uuid,
#                         "read_by": str(self.user.uuid),
#                         "read_at": timezone.now().isoformat()
#                     }
#                 }
#             )

#     # WebSocket event handlers
#     async def chat_message(self, event):
#         """Send chat message to WebSocket"""
#         await self.send(text_data=json.dumps({
#             'type': 'chat_message',
#             'data': event["data"]
#         }))

#     async def message_notification(self, event):
#         """Send message notification to WebSocket"""
#         await self.send(text_data=json.dumps({
#             'type': 'message_notification',
#             'data': event["data"]
#         }))

#     async def room_notification(self, event):
#         """Send room notification to WebSocket"""
#         await self.send(text_data=json.dumps({
#             'type': 'room_notification', 
#             'data': event["data"]
#         }))

#     async def typing_indicator(self, event):
#         """Send typing indicator to WebSocket"""
#         # Don't send typing indicator to the user who is typing
#         if event["data"]["user_uuid"] != str(self.user.uuid):
#             await self.send(text_data=json.dumps({
#                 'type': 'typing_indicator',
#                 'data': event["data"]
#             }))

#     async def read_receipt(self, event):
#         """Send read receipt to WebSocket"""
#         await self.send(text_data=json.dumps({
#             'type': 'read_receipt',
#             'data': event["data"]
#         }))

#     # Database operations
#     @database_sync_to_async
#     def save_message(self, room_uuid, sender_uuid, message, file_path=None):
#         from api.models import ChatRoom, ChatMessage, User  

#         room = ChatRoom.objects.get(uuid=room_uuid)
#         sender = User.objects.get(uuid=sender_uuid)
#         msg = ChatMessage.objects.create(
#             room=room,
#             sender=sender,
#             content=message,
#             file_path=file_path,
#             created_at=timezone.now(),
#         )
#         return msg

#     @database_sync_to_async
#     def update_message_status(self, message_uuid, status):
#         from api.models import ChatMessage
        
#         try:
#             message = ChatMessage.objects.get(uuid=message_uuid)
#             message.status = status
#             if status == "read":
#                 message.read_at = timezone.now()
#             elif status == "delivered":
#                 message.delivered_at = timezone.now()
#             message.save()
#         except ChatMessage.DoesNotExist:
#             pass    

# ======================
# WebSocket Consumers
# ======================

class PostConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.post_uuid = self.scope["url_route"]["kwargs"]["post_uuid"]
        self.room_group_name = f"post_{self.post_uuid}"

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def post_event(self, event):
        await self.send(text_data=json.dumps(event["data"]))

    # ✅ Add this to prevent "No handler" errors
    async def message_notification(self, event):
        await self.send(text_data=json.dumps({
            "type": "message_notification",
            "data": event["data"]
        }))


class UserConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.user_uuid = self.scope["url_route"]["kwargs"]["user_uuid"]
        self.room_group_name = f"user_{self.user_uuid}"

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def user_event(self, event):
        await self.send(text_data=json.dumps(event["data"]))

    # ✅ Added message_notification handler
    async def message_notification(self, event):
        await self.send(text_data=json.dumps({
            "type": "message_notification",
            "data": event["data"]
        }))



class ChatConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.room_uuid = self.scope["url_route"]["kwargs"]["room_uuid"]
        self.room_group_name = f"chat_{self.room_uuid}"
        self.user = self.scope["user"]

        # Join room group
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        
        # Also join user's personal group for notifications
        if self.user.is_authenticated:
            self.user_group_name = f"user_{self.user.uuid}"
            await self.channel_layer.group_add(self.user_group_name, self.channel_name)

        await self.accept()

        # Send connection confirmation
        await self.send(text_data=json.dumps({
            'type': 'connection_established',
            'room_uuid': self.room_uuid,
            'user': str(self.user.uuid) if self.user.is_authenticated else None
        }))

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)
        if hasattr(self, 'user_group_name'):
            await self.channel_layer.group_discard(self.user_group_name, self.channel_name)

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
            message_type = data.get("type", "message")
            
            if message_type == "text_message":
                await self.handle_text_message(data)
            elif message_type == "typing":
                await self.handle_typing_indicator(data)
            elif message_type == "read_receipt":
                await self.handle_read_receipt(data)
            elif message_type == "reaction":
                await self.handle_reaction(data)
        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Invalid JSON format'
            }))

    # ======================
    # Message Handling
    # ======================
    async def handle_text_message(self, data):
        """Handle text-only messages through WebSocket"""
        message_content = data.get("message")
        reply_to_uuid = data.get("reply_to")

        if not message_content or not self.user.is_authenticated:
            return

        # Save text message
        chat_message = await self.save_text_message(
            room_uuid=self.room_uuid,
            sender=self.user,
            message=message_content,
            reply_to_uuid=reply_to_uuid,
        )

        # Serialize message
        from api.serializers import ChatMessageSerializer
        serialized_msg = await sync_to_async(
            lambda: ChatMessageSerializer(chat_message).data
        )()

        # Send to room group
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "chat_message",
                "data": serialized_msg,
            }
        )

        # Send notifications using the notification service
        await self.send_message_notification(chat_message)

    async def handle_typing_indicator(self, data):
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "typing_indicator",
                "data": {
                    "user_uuid": str(self.user.uuid),
                    "username": self.user.userName,
                    "is_typing": data.get("is_typing", False)
                }
            }
        )

    async def handle_read_receipt(self, data):
        message_uuids = data.get("message_uuids", [])
        if message_uuids:
            await self.mark_messages_read(message_uuids)

    async def handle_reaction(self, data):
        message_uuid = data.get("message_uuid")
        reaction_emoji = data.get("reaction")
        
        if message_uuid and reaction_emoji:
            action = await self.add_reaction(message_uuid, reaction_emoji)
            
            # Send reaction notification
            if action:
                await self.send_reaction_notification(message_uuid, reaction_emoji, action)

    # ======================
    # Event Handlers
    # ======================
    async def chat_message(self, event):
        await self.send(text_data=json.dumps({
            'type': 'chat_message',
            'data': event["data"]
        }))

    async def message_notification(self, event):
        """Handle message notifications when user is online but not in chat room"""
        await self.send(text_data=json.dumps({
            'type': 'message_notification',
            'data': event["data"]
        }))

    async def reaction_notification(self, event):
        """Handle reaction notifications"""
        await self.send(text_data=json.dumps({
            'type': 'reaction_notification',
            'data': event["data"]
        }))

    async def room_notification(self, event):
        await self.send(text_data=json.dumps({
            'type': 'room_notification',
            'data': event["data"]
        }))

    async def typing_indicator(self, event):
        if event["data"]["user_uuid"] != str(self.user.uuid):
            await self.send(text_data=json.dumps({
                'type': 'typing_indicator',
                'data': event["data"]
            }))

    async def read_receipt(self, event):
        await self.send(text_data=json.dumps({
            'type': 'read_receipt',
            'data': event["data"]
        }))

    async def reaction_update(self, event):
        await self.send(text_data=json.dumps({
            'type': 'reaction_update',
            'data': event["data"]
        }))

    # ======================
    # Notification Integration
    # ======================
    @database_sync_to_async
    def send_message_notification(self, message):
        """Send message notification using the notification service"""
        try:
            from api.notifications import ChatNotificationService
            from api.models import ChatRoom
            
            room = ChatRoom.objects.get(uuid=self.room_uuid)
            ChatNotificationService.send_message_notification(message, room)
        except Exception as e:
            print(f"Notification error: {e}")

    @database_sync_to_async  
    def send_reaction_notification(self, message_uuid, reaction_emoji, action):
        """Send reaction notification using the notification service"""
        try:
            from api.notifications import ChatNotificationService
            from api.models import ChatMessage
            
            message = ChatMessage.objects.get(uuid=message_uuid)
            ChatNotificationService.send_reaction_notification(
                message, self.user, reaction_emoji, action
            )
        except Exception as e:
            print(f"Reaction notification error: {e}")

    # ======================
    # Database Operations
    # ======================
    @database_sync_to_async
    def save_text_message(self, room_uuid, sender, message, reply_to_uuid=None):
        from api.models import ChatRoom, ChatMessage
        
        room = ChatRoom.objects.get(uuid=room_uuid)
        
        reply_to_message = None
        if reply_to_uuid:
            try:
                reply_to_message = ChatMessage.objects.get(uuid=reply_to_uuid)
            except ChatMessage.DoesNotExist:
                pass
        
        msg = ChatMessage.objects.create(
            room=room,
            sender=sender,
            content=message,
            message_type='text',
            reply_to=reply_to_message,
            created_at=timezone.now(),
        )
        return msg

    @database_sync_to_async
    def mark_messages_read(self, message_uuids):
        from api.models import ChatMessage
        
        messages = ChatMessage.objects.filter(uuid__in=message_uuids)
        updated_messages = []
        
        for message in messages:
            if self.user in message.room.participants.all():
                if not message.read_by.filter(uuid=self.user.uuid).exists():
                    message.read_by.add(self.user)
                    if not message.read_at:
                        message.read_at = timezone.now()
                        message.status = 'read'
                        message.save(update_fields=['read_at', 'status'])
                    updated_messages.append(message)
        
        # Send read receipts for updated messages
        for message in updated_messages:
            self.send_read_receipt_to_room(message)

    @database_sync_to_async
    def send_read_receipt_to_room(self, message):
        """Send read receipt to room"""
        from channels.layers import get_channel_layer
        from asgiref.sync import async_to_sync
        
        channel_layer = get_channel_layer()
        async_to_sync(channel_layer.group_send)(
            f"chat_{message.room.uuid}",
            {
                "type": "read_receipt",
                "data": {
                    "message_uuid": str(message.uuid),
                    "read_by": str(self.user.uuid),
                    "username": self.user.userName,
                    "read_at": timezone.now().isoformat()
                }
            }
        )

    @database_sync_to_async
    def add_reaction(self, message_uuid, reaction_emoji):
        from api.models import ChatMessage, MessageReaction
        
        try:
            message = ChatMessage.objects.get(uuid=message_uuid)
            if self.user in message.room.participants.all():
                reaction, created = MessageReaction.objects.get_or_create(
                    message=message,
                    user=self.user,
                    defaults={'reaction': reaction_emoji}
                )
                
                if not created:
                    if reaction.reaction == reaction_emoji:
                        reaction.delete()
                        action = "removed"
                    else:
                        reaction.reaction = reaction_emoji
                        reaction.save()
                        action = "updated"
                else:
                    action = "added"
                
                # Send real-time reaction update to room
                self.send_reaction_update_to_room(message, reaction_emoji, action)
                return action
                
        except ChatMessage.DoesNotExist:
            pass
        return None

    @database_sync_to_async
    def send_reaction_update_to_room(self, message, reaction_emoji, action):
        """Send reaction update to room in real-time"""
        from channels.layers import get_channel_layer
        from asgiref.sync import async_to_sync
        
        channel_layer = get_channel_layer()
        async_to_sync(channel_layer.group_send)(
            f"chat_{message.room.uuid}",
            {
                "type": "reaction_update",
                "data": {
                    "message_uuid": str(message.uuid),
                    "user_uuid": str(self.user.uuid),
                    "username": self.user.userName,
                    "reaction": reaction_emoji,
                    "action": action,
                    "timestamp": timezone.now().isoformat()
                }
            }
        )