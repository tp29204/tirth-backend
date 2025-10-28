import json
import logging
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from .models import Notification

logger = logging.getLogger(__name__)


class ChatNotificationService:
    """
    Handle chat notifications using existing Notification model
    """
    
    @staticmethod
    def send_message_notification(message, room):
        """
        Send message notification via WebSocket to users not in chat room
        """
        sender = message.sender
        
        # Get other participants (excluding sender)
        other_participants = room.participants.exclude(uuid=sender.uuid)
        
        for participant in other_participants:
            # Prepare rich notification data
            notification_data = ChatNotificationService._prepare_message_notification_data(
                message, room, sender
            )
            
            # Send WebSocket notification
            ChatNotificationService._send_websocket_notification(
                participant, room, notification_data
            )
            
            # Store notification in your existing database structure
            ChatNotificationService._store_chat_notification(
                participant, sender, message, room
            )

    @staticmethod
    def _prepare_message_notification_data(message, room, sender):
        """
        Prepare rich notification data with profile image
        """
        # Get sender profile image URL
        profile_image_url = None
        if sender.profile_image:
            try:
                from api.storage import minio_client
                profile_image_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    sender.profile_image,
                    expires=timedelta(hours=2),
                )
            except Exception as e:
                logger.warning(f"Failed to get profile image URL: {e}")
        
        # Prepare message preview
        if message.content:
            message_preview = message.content[:50] + "..." if len(message.content) > 50 else message.content
        else:
            message_preview = f"Sent a {message.message_type}"
        
        # Get room name (other participant's name for 1-to-1 chat)
        room_name = ChatNotificationService._get_room_name(room, sender)
        
        return {
            'type': 'new_message',
            'room_uuid': str(room.uuid),
            'message_uuid': str(message.uuid),
            'sender': {
                'uuid': str(sender.uuid),
                'username': sender.userName,
                'profile_image': profile_image_url
            },
            'message_preview': message_preview,
            'message_type': message.message_type,
            'created_at': message.created_at.isoformat(),
            'title': f"New message from {sender.userName}",
            'body': message_preview,
            'room_name': room_name
        }

    @staticmethod
    def _get_room_name(room, exclude_user):
        """Get room display name (other participant's name for 1-to-1 chat)"""
        other_participants = room.participants.exclude(uuid=exclude_user.uuid)
        if other_participants.exists():
            return other_participants.first().userName
        return "Chat Room"

    @staticmethod
    def _send_websocket_notification(participant, room, notification_data):
        """
        Send notification via WebSocket to user's personal channel
        """
        channel_layer = get_channel_layer()
        
        try:
            # Send to user's personal channel (for notifications when not in chat)
            user_group = f"user_{participant.uuid}"
            async_to_sync(channel_layer.group_send)(
                user_group,
                {
                    "type": "message_notification",
                    "data": notification_data
                }
            )
            
            logger.info(f"WebSocket notification sent to user {participant.userName}")
            
        except Exception as e:
            logger.error(f"WebSocket notification failed: {e}")

    @staticmethod
    def _store_chat_notification(recipient, sender, message, room):
        """
        Store chat notification using your existing Notification model
        """
        try:
            # Create message preview
            if message.content:
                message_preview = message.content[:50] + "..." if len(message.content) > 50 else message.content
            else:
                message_preview = f"sent a {message.message_type}"
            
            # Create notification using your existing structure
            Notification.objects.create(
                recipient=recipient,
                actor=sender,  # Using 'actor' instead of 'sender'
                verb=message_preview,
                notification_type="new_message",
                target_uuid=message.uuid,  # Reference to the message
                is_read=False
            )
            
            logger.info(f"Chat notification stored for user {recipient.userName}")
            
        except Exception as e:
            logger.error(f"Failed to store chat notification: {e}")

    @staticmethod
    def send_reaction_notification(message, reactor, reaction, action):
        """
        Send reaction notification using your existing model
        """
        if message.sender.uuid == reactor.uuid:
            return  # Don't notify if user reacts to their own message
        
        # Prepare WebSocket notification data
        channel_layer = get_channel_layer()
        
        # Get reactor profile image
        profile_image_url = None
        if reactor.profile_image:
            try:
                from api.storage import minio_client
                profile_image_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    reactor.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                pass
        
        notification_data = {
            'type': 'message_reaction',
            'room_uuid': str(message.room.uuid),
            'message_uuid': str(message.uuid),
            'reactor': {
                'uuid': str(reactor.uuid),
                'username': reactor.userName,
                'profile_image': profile_image_url
            },
            'reaction': reaction,
            'action': action,
            'title': f"{reactor.userName} reacted to your message",
            'body': f"Reacted with {reaction}",
            'created_at': timezone.now().isoformat()
        }
        
        # Send WebSocket notification
        try:
            async_to_sync(channel_layer.group_send)(
                f"user_{message.sender.uuid}",
                {
                    "type": "reaction_notification",
                    "data": notification_data
                }
            )
        except Exception as e:
            logger.error(f"Reaction notification failed: {e}")
        
        # Store in database using your existing model
        try:
            if action == "added":
                Notification.objects.create(
                    recipient=message.sender,
                    actor=reactor,
                    verb=f"reacted {reaction} to your message",
                    notification_type="message_reaction",
                    target_uuid=message.uuid,
                    is_read=False
                )
        except Exception as e:
            logger.error(f"Failed to store reaction notification: {e}")

    @staticmethod
    def send_room_created_notification(room, creator):
        """
        Send room creation notification
        """
        other_participants = room.participants.exclude(uuid=creator.uuid)
        
        for participant in other_participants:
            try:
                # WebSocket notification
                channel_layer = get_channel_layer()
                async_to_sync(channel_layer.group_send)(
                    f"user_{participant.uuid}",
                    {
                        "type": "room_notification",
                        "data": {
                            'type': 'room_created',
                            'room_uuid': str(room.uuid),
                            'creator': {
                                'uuid': str(creator.uuid),
                                'username': creator.userName
                            },
                            'title': f"New chat with {creator.userName}",
                            'body': f"{creator.userName} started a conversation with you"
                        }
                    }
                )
                
                # Store in database
                Notification.objects.create(
                    recipient=participant,
                    actor=creator,
                    verb="started a conversation with you",
                    notification_type="room_created",
                    target_uuid=room.uuid,
                    is_read=False
                )
                
            except Exception as e:
                logger.error(f"Room creation notification failed: {e}")