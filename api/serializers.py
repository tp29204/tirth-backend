import base64
import uuid
import mimetypes
from io import BytesIO
from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from rest_framework import serializers
from .models import (
    User, Post, PostMedia, Comment, Like,
    Follow, Story, StoryView, Notification, ChatMessage, ChatRoom, SavedPost, MessageReaction
)
from .storage import upload_to_minio
from minio import Minio
import logging
from django.db.models import Count




import json
import logging
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from .models import Notification

logger = logging.getLogger(__name__)


# --------------------------
# Utility: Decode base64 safely
# --------------------------
def decode_base64(data: str) -> bytes:
    """Decode base64 string and fix padding if necessary."""
    data = data.strip()
    missing_padding = len(data) % 4
    if missing_padding:
        data += "=" * (4 - missing_padding)
    return base64.b64decode(data)


# --------------------------
# Minio client
# --------------------------
minio_client = Minio(
    settings.MINIO_ENDPOINT,
    access_key=settings.MINIO_ACCESS_KEY,
    secret_key=settings.MINIO_SECRET_KEY,
    secure=settings.MINIO_USE_HTTPS,
)


# --------------------------
# USER SERIALIZER
# --------------------------
class UserSerializer(serializers.ModelSerializer):
    profile_image_file = serializers.ImageField(write_only=True, required=False)
    profile_image_base64 = serializers.CharField(write_only=True, required=False, allow_blank=True)
    profile_image_url = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "uuid", "userName", "email", "mobileNo", "country",
            "gender", "role", "referenceCode",
            "profile_image_file", "profile_image_base64",
            "profile_image_url"
        ]
        extra_kwargs = {"role": {"required": False}}

    def get_profile_image_url(self, obj):
        if not obj.profile_image:
            return None
        try:
            return minio_client.presigned_get_object(
                settings.MINIO_BUCKET,
                obj.profile_image,
                expires=timedelta(hours=1),
            )
        except Exception:
            return None

    def create(self, validated_data):
        profile_file = validated_data.pop("profile_image_file", None)
        profile_base64 = validated_data.pop("profile_image_base64", None)
        user = User.objects.create(**validated_data)

        # File upload
        if profile_file:
            object_name = f"users/{user.uuid}/profile_picture/{profile_file.name}"
            upload_to_minio(
                bucket_name=settings.MINIO_BUCKET,
                object_name=object_name,
                file_obj=profile_file.file,
                content_type=profile_file.content_type
            )
            user.profile_image = object_name
            user.save(update_fields=["profile_image"])

        elif profile_base64:
            file_obj = BytesIO(decode_base64(profile_base64))
            filename = f"{uuid.uuid4()}.png"
            object_name = f"users/{user.uuid}/profile_picture/{filename}"
            upload_to_minio(
                bucket_name=settings.MINIO_BUCKET,
                object_name=object_name,
                file_obj=file_obj,
                content_type="image/png"
            )
            user.profile_image = object_name
            user.save(update_fields=["profile_image"])

        return user

    def update(self, instance, validated_data):
        profile_file = validated_data.pop("profile_image_file", None)
        profile_base64 = validated_data.pop("profile_image_base64", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if profile_file:
            object_name = f"users/{instance.uuid}/profile_picture/{profile_file.name}"
            upload_to_minio(
                bucket_name=settings.MINIO_BUCKET,
                object_name=object_name,
                file_obj=profile_file.file,
                content_type=profile_file.content_type
            )
            instance.profile_image = object_name

        elif profile_base64:
            file_obj = BytesIO(decode_base64(profile_base64))
            filename = f"{uuid.uuid4()}.png"
            object_name = f"users/{instance.uuid}/profile_picture/{filename}"
            upload_to_minio(
                bucket_name=settings.MINIO_BUCKET,
                object_name=object_name,
                file_obj=file_obj,
                content_type="image/png"
            )
            instance.profile_image = object_name

        instance.save()
        return instance


# --------------------------
# POST MEDIA SERIALIZER
# --------------------------
class PostMediaSerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True, required=False)
    presigned_url = serializers.SerializerMethodField()

    class Meta:
        model = PostMedia
        fields = ["uuid", "media_type", "file", "file_path", "presigned_url", "created_at"]
        read_only_fields = ["uuid", "created_at", "file_path", "presigned_url"]

    def get_presigned_url(self, obj):
        if not obj.file_path:
            return None
        try:
            return minio_client.presigned_get_object(
                settings.MINIO_BUCKET,
                obj.file_path,
                expires=timedelta(hours=1),
            )
        except Exception:
            return None

    def create(self, validated_data):
        file = validated_data.pop("file", None)
        post_media = PostMedia.objects.create(**validated_data)

        if file:
            user_uuid = post_media.post.user.uuid
            ext = file.name.split(".")[-1].lower()
            media_type = "video" if ext in ["mp4", "mov", "avi", "mkv"] else "photo"
            post_media.media_type = media_type

            object_name = f"media/users/{user_uuid}/posts/{post_media.uuid}.{ext}"
            upload_to_minio(
                bucket_name=settings.MINIO_BUCKET,
                object_name=object_name,
                file_obj=file,
                content_type=file.content_type or mimetypes.guess_type(file.name)[0]
            )
            post_media.file_path = object_name
            post_media.save(update_fields=["file_path", "media_type"])

        return post_media


# --------------------------
# POST SERIALIZER
# --------------------------
class PostSerializer(serializers.ModelSerializer):
    media = PostMediaSerializer(many=True, read_only=True)

    class Meta:
        model = Post
        fields = ["uuid", "user", "caption", "media", "created_at"]
        read_only_fields = ["uuid", "created_at", "user"]


# --------------------------
# COMMENT SERIALIZER
# --------------------------
class CommentSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ["uuid", "post", "user", "content", "created_at"]
        read_only_fields = ["uuid", "created_at", "user"]

    def get_user(self, obj):
        profile_url = None
        if obj.user.profile_image:
            try:
                profile_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    obj.user.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                pass
        return {
            "uuid": str(obj.user.uuid),
            "userName": obj.user.userName,
            "profile_image": profile_url,
        }


# --------------------------
# LIKE SERIALIZER
# --------------------------
class LikeSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()

    class Meta:
        model = Like
        fields = ["uuid", "post", "user", "created_at"]
        read_only_fields = ["uuid", "created_at", "user"]

    def get_user(self, obj):
        profile_url = None
        if obj.user.profile_image:
            try:
                profile_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    obj.user.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                pass
        return {
            "uuid": str(obj.user.uuid),
            "userName": obj.user.userName,
            "profile_image": profile_url,
        }

class LikeUserSerializer(serializers.ModelSerializer):
    uuid = serializers.UUIDField(source="user.uuid", read_only=True)
    userName = serializers.CharField(source="user.userName", read_only=True)
    profile_image = serializers.SerializerMethodField()
    is_following = serializers.SerializerMethodField()

    class Meta:
        model = Like
        fields = ["uuid", "userName", "profile_image", "is_following"]

    def get_profile_image(self, obj):
        """Generate presigned URL for liker’s profile image"""
        if not obj.user.profile_image:
            return None
        try:
            return minio_client.presigned_get_object(
                settings.MINIO_BUCKET,
                obj.user.profile_image,
                expires=getattr(settings, "MINIO_PRESIGNED_EXPIRY", timedelta(hours=1)),
            )
        except Exception as e:
            logger.warning(f"Failed to get profile presigned URL: {e}")
            return None

    def get_is_following(self, obj):
        """Check if request.user follows this liker"""
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        if obj.user == request.user:  # 👈 don’t allow self-follow
            return False
        return Follow.objects.filter(
            follower=request.user,
            following=obj.user
        ).exists()
    
    
# --------------------------
# FOLLOW SERIALIZER
# --------------------------
class FollowSerializer(serializers.ModelSerializer):
    follower = serializers.SerializerMethodField()
    following = serializers.SerializerMethodField()

    class Meta:
        model = Follow
        fields = ["uuid", "follower", "following", "created_at"]
        read_only_fields = ["uuid", "created_at", "follower"]

    def get_follower(self, obj):
        profile_url = None
        if obj.follower.profile_image:
            try:
                profile_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    obj.follower.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                pass
        return {
            "uuid": str(obj.follower.uuid),
            "userName": obj.follower.userName,
            "profile_image": profile_url,
        }

    def get_following(self, obj):
        profile_url = None
        if obj.following.profile_image:
            try:
                profile_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    obj.following.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                pass
        return {
            "uuid": str(obj.following.uuid),
            "userName": obj.following.userName,
            "profile_image": profile_url,
        }


# class FollowSerializer(serializers.ModelSerializer):
#     sender = serializers.SerializerMethodField()
#     receiver = serializers.SerializerMethodField()

#     class Meta:
#         model = Follow
#         fields = ["uuid", "sender", "receiver", "status", "created_at"]
#         read_only_fields = ["uuid", "created_at", "sender"]

#     def get_sender(self, obj):
#         return {
#             "uuid": str(obj.sender.uuid),
#             "userName": obj.sender.userName,
#         }

#     def get_receiver(self, obj):
#         return {
#             "uuid": str(obj.receiver.uuid),
#             "userName": obj.receiver.userName,
#         }



# --------------------------
# STORY SERIALIZER
# --------------------------
class StorySerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True, required=False)
    file_path = serializers.CharField(read_only=True)
    presigned_url = serializers.SerializerMethodField()
    user = serializers.SerializerMethodField()
    is_viewed = serializers.SerializerMethodField()

    class Meta:
        model = Story
        fields = [
            "uuid", "user", "media_type", "file", "file_path", "presigned_url",
            "caption", "created_at", "expires_at", "is_active", "is_viewed"
        ]
        read_only_fields = ["uuid", "created_at", "expires_at", "is_active", "file_path", "presigned_url", "is_viewed"]

    def get_user(self, obj):
        profile_url = None
        if obj.user.profile_image:
            try:
                profile_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    obj.user.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                pass
        return {
            "uuid": str(obj.user.uuid),
            "userName": obj.user.userName,
            "profile_image": profile_url,
        }

    def get_is_viewed(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            return StoryView.objects.filter(story=obj, viewer=request.user).exists()
        return False

    def get_presigned_url(self, obj):
        if not obj.file_path:
            return None
        try:
            return minio_client.presigned_get_object(
                settings.MINIO_BUCKET,
                obj.file_path,
                expires=timedelta(hours=1),
            )
        except Exception:
            return None

    def create(self, validated_data):
        file = validated_data.pop("file", None)
        user = self.context["request"].user
        validated_data["expires_at"] = timezone.now() + timezone.timedelta(hours=24)
        story = Story.objects.create(user=user, **validated_data)

        if file:
            ext = file.name.split(".")[-1].lower()
            media_type = "video" if ext in ["mp4", "mov", "avi", "mkv"] else "photo"
            story.media_type = media_type

            object_name = f"users/{user.uuid}/stories/{story.uuid}.{ext}"
            upload_to_minio(
                bucket_name=settings.MINIO_BUCKET,
                object_name=object_name,
                file_obj=file,
                content_type=file.content_type or mimetypes.guess_type(file.name)[0],
            )
            story.file_path = object_name
            story.save(update_fields=["file_path", "media_type"])

        return story


# --------------------------
# STORY VIEW SERIALIZER
# --------------------------
class StoryViewSerializer(serializers.ModelSerializer):
    viewer = serializers.UUIDField(write_only=True)
    story = serializers.UUIDField(write_only=True)

    class Meta:
        model = StoryView
        fields = ["uuid", "story", "viewer", "viewed_at"]
        read_only_fields = ["uuid", "viewed_at"]

    def create(self, validated_data):
        story_uuid = validated_data.pop("story")
        viewer_uuid = validated_data.pop("viewer")
        story = Story.objects.get(uuid=story_uuid)
        viewer = User.objects.get(uuid=viewer_uuid)
        view, _ = StoryView.objects.get_or_create(story=story, viewer=viewer)
        return view


# --------------------------
# NOTIFICATION SERIALIZER
# --------------------------
class NotificationSerializer(serializers.ModelSerializer):
    actor_uuid = serializers.SerializerMethodField()
    actor_username = serializers.CharField(source="actor.userName", read_only=True)
    actor_profile_image = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = [
            "uuid",
            "verb",
            "notification_type",
            "is_read",
            "created_at",
            "actor_uuid",
            "actor_username",
            "actor_profile_image",
            "target_uuid",
        ]

    def get_actor_uuid(self, obj):
        if obj.actor:
            return str(obj.actor.uuid)
        return None

    def get_actor_profile_image(self, obj):
        if not obj.actor or not obj.actor.profile_image:
            return None
        try:
            return minio_client.presigned_get_object(
                settings.MINIO_BUCKET,
                obj.actor.profile_image,
                expires=timedelta(hours=1),
            )
        except Exception:
            return None


# --------------------------
# FEED SERIALIZERS
# --------------------------
class FeedCommentSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ["uuid", "content", "user", "created_at"]

    def get_user(self, obj):
        profile_url = None
        if obj.user.profile_image:
            try:
                profile_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    obj.user.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                pass
        return {
            "uuid": str(obj.user.uuid),
            "userName": obj.user.userName,
            "profile_image": profile_url,
        }


# class FeedPostSerializer(serializers.ModelSerializer):
#     user = serializers.SerializerMethodField()
#     media = PostMediaSerializer(many=True, read_only=True)
#     likes_count = serializers.SerializerMethodField()
#     is_liked = serializers.SerializerMethodField()
#     comments = serializers.SerializerMethodField()

#     class Meta:
#         model = Post
#         fields = [
#             "uuid",
#             "caption",
#             "user",
#             "media",
#             "likes_count",
#             "is_liked",
#             "comments",
#             "created_at",
#         ]

#     def get_user(self, obj):
#         profile_url = None
#         if obj.user.profile_image:
#             try:
#                 profile_url = minio_client.presigned_get_object(
#                     settings.MINIO_BUCKET,
#                     obj.user.profile_image,
#                     expires=timedelta(hours=1),
#                 )
#             except Exception:
#                 pass
#         return {
#             "uuid": str(obj.user.uuid),
#             "userName": obj.user.userName,
#             "profile_image": profile_url,
#         }

#     def get_likes_count(self, obj):
#         return obj.likes.count()

#     def get_is_liked(self, obj):
#         request = self.context.get("request")
#         if request and request.user.is_authenticated:
#             return obj.likes.filter(user=request.user).exists()
#         return False

#     def get_comments(self, obj):
#         comments = obj.comments.all().order_by("-created_at")[:2]
#         return FeedCommentSerializer(comments, many=True).data

class FeedPostSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    media = PostMediaSerializer(many=True, read_only=True)
    likes_count = serializers.SerializerMethodField()
    is_liked = serializers.SerializerMethodField()
    is_saved_by_me = serializers.SerializerMethodField()  
    comments = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            "uuid",
            "caption",
            "user",
            "media",
            "likes_count",
            "is_liked",
            "is_saved_by_me",  
            "comments",
            "created_at",
        ]

    def get_user(self, obj):
        profile_url = None
        if obj.user.profile_image:
            try:
                profile_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    obj.user.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                pass
        return {
            "uuid": str(obj.user.uuid),
            "userName": obj.user.userName,
            "profile_image": profile_url,
        }

    def get_likes_count(self, obj):
        return obj.likes.count()

    def get_is_liked(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            return obj.likes.filter(user=request.user).exists()
        return False

    def get_is_saved_by_me(self, obj):
        """Check if the post is saved by the current user"""
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            return SavedPost.objects.filter(
                post=obj, 
                user=request.user
            ).exists()
        return False

    def get_comments(self, obj):
        comments = obj.comments.all().order_by("-created_at")[:2]
        return FeedCommentSerializer(comments, many=True).data




# class UserProfileSerializer(serializers.ModelSerializer):
#     followers_count = serializers.SerializerMethodField()
#     following_count = serializers.SerializerMethodField()
#     posts_count = serializers.SerializerMethodField()
#     posts = FeedPostSerializer(many=True, read_only=True)  # reuse feed post serializer
#     active_stories = serializers.SerializerMethodField()
#     profile_image_url = serializers.SerializerMethodField()

#     class Meta:
#         model = User
#         fields = [
#             "uuid",
#             "userName",
#             "email",
#             "mobileNo",
#             "country",
#             "gender",
#             "role",
#             "referenceCode",
#             "profile_image_url",
#             "followers_count",
#             "following_count",
#             "posts_count",
#             "posts",
#             "active_stories",
#         ]

#     def get_profile_image_url(self, obj):
#         if not obj.profile_image:
#             return None
#         try:
#             return minio_client.presigned_get_object(
#                 settings.MINIO_BUCKET,
#                 obj.profile_image,
#                 expires=timedelta(hours=1),
#             )
#         except Exception:
#             return None

#     def get_followers_count(self, obj):
#         return obj.followers.filter(status="accepted").count()

#     def get_following_count(self, obj):
#         return obj.following.filter(status="accepted").count()

#     def get_posts_count(self, obj):
#         return obj.posts.count()

#     def get_active_stories(self, obj):
#         active_stories = obj.stories.filter(is_active=True).order_by("-created_at")
#         return StorySerializer(active_stories, many=True, context=self.context).data
    
class UserProfileSerializer(serializers.ModelSerializer):
    followers_count = serializers.SerializerMethodField()
    following_count = serializers.SerializerMethodField()
    posts_count = serializers.SerializerMethodField()
    active_stories = serializers.SerializerMethodField()
    profile_image_url = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "uuid",
            "userName",
            "email",
            "mobileNo",
            "country",
            "gender",
            "role",
            "bio",
            "referenceCode",
            "profile_image_url",
            "followers_count",
            "following_count",
            "posts_count",
            "active_stories",
        ]

    def get_profile_image_url(self, obj):
        """This method was missing - that's why you got the error"""
        if not obj.profile_image:
            return None
        try:
            return minio_client.presigned_get_object(
                settings.MINIO_BUCKET,
                obj.profile_image,
                expires=timedelta(hours=1),
            )
        except Exception:
            return None

    def get_followers_count(self, obj):
        return obj.followers.filter(status="accepted").count()

    def get_following_count(self, obj):
        return obj.following.filter(status="accepted").count()

    def get_posts_count(self, obj):
        return obj.posts.count()

    def get_active_stories(self, obj):
        active_stories = obj.stories.filter(is_active=True).order_by("-created_at")
        return StorySerializer(active_stories, many=True, context=self.context).data


class UserProfileUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating user profile - only allow certain fields"""
    
    class Meta:
        model = User
        fields = [
            "userName",
            "mobileNo", 
            "country",
            "gender",
            "bio",
            "profile_image",
        ]
        
    def validate_userName(self, value):
        """Ensure username is unique"""
        user = self.instance
        if User.objects.exclude(uuid=user.uuid).filter(userName=value).exists():
            raise serializers.ValidationError("Username already exists.")
        return value
        
    def validate_mobileNo(self, value):
        """Ensure mobile number is unique"""
        user = self.instance
        if User.objects.exclude(uuid=user.uuid).filter(mobileNo=value).exists():
            raise serializers.ValidationError("Mobile number already exists.")
        return value


# --------------------------
# MESSAGE REACTION SERIALIZER
# --------------------------
class MessageReactionSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()

    class Meta:
        model = MessageReaction
        fields = ["uuid", "user", "reaction", "created_at"]

    def get_user(self, obj):
        return {
            "uuid": str(obj.user.uuid),
            "userName": obj.user.userName,
        }


# --------------------------
# UPDATED CHAT MESSAGE SERIALIZER WITH MINIO
# --------------------------
class ChatMessageSerializer(serializers.ModelSerializer):
    sender = serializers.SerializerMethodField()
    presigned_file_url = serializers.SerializerMethodField()
    reactions = MessageReactionSerializer(many=True, read_only=True)
    reaction_counts = serializers.SerializerMethodField()
    reply_to_message = serializers.SerializerMethodField()
    read_by_users = serializers.SerializerMethodField()

    class Meta:
        model = ChatMessage
        fields = [
            "uuid",
            "sender",
            "content",
            "message_type",
            "presigned_file_url",
            "file_name",
            "file_size",
            "created_at",
            "status",
            "delivered_at",
            "read_at",
            "reactions",
            "reaction_counts",
            "reply_to_message",
            "read_by_users",
        ]
        read_only_fields = ["uuid", "created_at", "sender", "presigned_file_url", "room"]

    def get_sender(self, obj):
        profile_url = None
        if obj.sender.profile_image:
            try:
                profile_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    obj.sender.profile_image,
                    expires=getattr(settings, "MINIO_PRESIGNED_EXPIRY", timedelta(hours=1)),
                )
            except Exception as e:
                logger.warning(f"Failed to get sender profile presigned URL: {e}")
        return {
            "uuid": str(obj.sender.uuid),
            "userName": obj.sender.userName,
            "profile_image": profile_url,
        }

    def get_presigned_file_url(self, obj):
        """Generate presigned URL for chat file access"""
        if not obj.file_path:
            return None
        try:
            return minio_client.presigned_get_object(
                settings.MINIO_BUCKET,
                obj.file_path,  # This is just the object name, not full URL
                expires=getattr(settings, "MINIO_PRESIGNED_EXPIRY", timedelta(hours=1)),
            )
        except Exception as e:
            logger.warning(f"Failed to get file presigned URL: {e}")
            return None

    def get_reaction_counts(self, obj):
        """Get count of each reaction type"""
        reactions = obj.reactions.values('reaction').annotate(count=Count('reaction'))
        return {r['reaction']: r['count'] for r in reactions}

    def get_reply_to_message(self, obj):
        if obj.reply_to:
            reply_file_url = None
            if obj.reply_to.file_path:
                try:
                    reply_file_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        obj.reply_to.file_path,
                        expires=timedelta(minutes=30),
                    )
                except Exception:
                    pass
            
            return {
                "uuid": str(obj.reply_to.uuid),
                "content": obj.reply_to.content,
                "sender": obj.reply_to.sender.userName,
                "message_type": obj.reply_to.message_type,
                "file_url": reply_file_url,
                "file_name": obj.reply_to.file_name,
            }
        return None

    def get_read_by_users(self, obj):
        """Get list of users who have read this message"""
        return [
            {
                "uuid": str(user.uuid),
                "userName": user.userName,
            }
            for user in obj.read_by.all()
        ]
        



class ChatRoomSerializer(serializers.ModelSerializer):
    participants = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()

    class Meta:
        model = ChatRoom
        fields = ["uuid", "participants", "created_at", "last_message"]

    def get_participants(self, obj):
        request_user = self.context["request"].user
        users = []
        for u in obj.participants.exclude(uuid=request_user.uuid):
            profile_url = None
            if u.profile_image:
                try:
                    profile_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        u.profile_image,
                        expires=getattr(settings, "MINIO_PRESIGNED_EXPIRY", timedelta(hours=1)),
                    )
                except Exception as e:
                    logger.warning(f"Failed to get participant profile URL: {e}")
            users.append({
                "uuid": str(u.uuid),
                "userName": u.userName,
                "profile_image": profile_url,
            })
        return users

    def get_last_message(self, obj):
        last_msg = obj.messages.order_by("-created_at").first()
        return ChatMessageSerializer(last_msg, context=self.context).data if last_msg else None



# --------------------------
# SAVED POST SERIALIZER
# --------------------------
class SavedPostSerializer(serializers.ModelSerializer):
    post = PostSerializer(read_only=True)
    
    class Meta:
        model = SavedPost
        fields = ["uuid", "user", "post", "created_at"]
        read_only_fields = ["uuid", "created_at", "user"]