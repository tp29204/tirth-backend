import re
import uuid
from datetime import timedelta, datetime

import requests
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, permissions, generics
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from minio import Minio
import mimetypes
from minio.error import S3Error



from .models import User, Post, PostMedia, Story, Follow,Comment, Like, Follow, User, Notification,ChatMessage, ChatRoom, SavedPost, MessageReaction
from .serializers import (
    PostSerializer,
    UserSerializer,
    StorySerializer,
    CommentSerializer,
    NotificationSerializer,
    FeedPostSerializer,
    ChatMessageSerializer,
    ChatRoomSerializer,
    LikeUserSerializer,
    UserProfileSerializer,
    UserProfileUpdateSerializer
)
from .otp_utils import generate_otp, verify_otp
from api.storage import upload_to_minio
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from rest_framework.pagination import PageNumberPagination
from django.db.models import Q
import random
from math import ceil
from django.db.models import Exists, OuterRef

from django.http import HttpResponse
from django.db.models import Count
from .notifications import ChatNotificationService


def test(request):
    return HttpResponse("Hello World") 

# ---------------------------
# JWT TOKEN UTIL
# ---------------------------
def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    refresh.set_exp(lifetime=timedelta(days=10))
    access = refresh.access_token
    access.set_exp(lifetime=timedelta(days=10))
    return {
        "refresh": str(refresh),
        "access": str(access),
    }

# ---------------------------
# REGISTER BASE VIEW
# ---------------------------
class RegisterBaseView(generics.CreateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.AllowAny]
    role = "user"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = serializer.save(role=self.role)  # Save user
        refresh = RefreshToken.for_user(user)

        return Response({
            "user": UserSerializer(user).data,
            "refresh": str(refresh),
            "access": str(refresh.access_token),
        }, status=status.HTTP_201_CREATED)

class RegisterUserView(RegisterBaseView):
    role = "user"

class RegisterCreatorView(RegisterBaseView):
    role = "creator"

# ---------------------------
# OTP (SEND + VERIFY)
# ---------------------------
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_EMAIL = "ddi.meetb@gmail.com"
SMTP_PASSWORD = "ywdi jvhc hyvk pizj"


def send_email_otp(recipient: str, otp: str) -> bool:
    msg = MIMEMultipart()
    msg["From"] = SMTP_EMAIL
    msg["To"] = recipient
    msg["Subject"] = "Your OTP Code"
    msg.attach(
        MIMEText(f"Your OTP code is {otp}. It will expire in 5 minutes.", "plain")
    )

    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.sendmail(SMTP_EMAIL, recipient, msg.as_string())
        return True
    except Exception as e:
        print(f"[Failed to send email to {recipient}]: {e}")
        return False

class SendOtpAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        mobileno = request.data.get("mobileno")
        email = request.data.get("email")

        if not mobileno and not email:
            return Response(
                {"error": "Mobile number or email is required"}, status=400
            )

        key = mobileno if mobileno else email
        user_exists = (
            User.objects.filter(mobileNo=mobileno).exists()
            if mobileno
            else User.objects.filter(email=email).exists()
        )
        register_user = user_exists

        otp = generate_otp(key)

        if mobileno:
            payload = {
                "token": "XwvBQznsm4sHzmMvFvPi1yslO4XacmN6jPonrS4Lfece2ce7",
                "phone": mobileno,
                "template_name": "plusauth",
                "template_language": "en_US",
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": otp}],
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [{"type": "text", "text": otp}],
                    },
                ],
            }
            try:
                response = requests.post(
                    "https://web.pluserp.co/api/wpbox/sendtemplatemessage",
                    json=payload,
                )
                if response.status_code == 200:
                    return Response(
                        {"message": "OTP sent successfully", "register_user": register_user}
                    )
                return Response(
                    {
                        "error": "Failed to send OTP",
                        "details": response.json(),
                        "register_user": register_user,
                    },
                    status=500,
                )
            except Exception as e:
                return Response(
                    {"error": str(e), "register_user": register_user}, status=500
                )
        else:
            sent = send_email_otp(email, otp)
            if sent:
                return Response(
                    {"message": "OTP sent successfully via email", "register_user": register_user}
                )
            return Response(
                {"error": "Failed to send OTP via email", "register_user": register_user},
                status=500,
            )

def normalize_number(number: str) -> str:
    if not number:
        return None
    number = re.sub(r"\D", "", str(number).strip())
    if number.startswith("91") and len(number) > 10:
        number = number[-10:]
    return number

class VerifyOtpAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        mobileno = request.data.get("mobileno")
        email = request.data.get("email")
        input_otp = request.data.get("otp")

        if not input_otp or (not mobileno and not email):
            return Response(
                {"error": "OTP and mobile/email are required"}, status=400
            )

        key = mobileno if mobileno else email
        success, message = verify_otp(key, input_otp)

        user = None
        if mobileno:
            normalized = normalize_number(mobileno)
            user = User.objects.filter(mobileNo__icontains=normalized).first()
            if not user:
                user = User.objects.filter(mobileNo__endswith=normalized).first()
        else:
            user = User.objects.filter(email=email).first()

        if not user:
            return Response(
                {
                    "success": True,
                    "register_user": True,
                    "message": "User not registered",
                    "tokens": None,
                    "user_data": None,
                    "posts": [],
                },
                status=200,
            )

        tokens = get_tokens_for_user(user) if success else None
        user_data = UserSerializer(user, context={"request": request}).data
        user_data["uuid"] = str(user.uuid)

        # ✅ Add presigned profile image
        if user.profile_image:
            try:
                user_data["profile_image"] = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    user.profile_image,
                    expires=timedelta(hours=1),
                )
            except Exception:
                user_data["profile_image"] = None

        return Response(
            {
                "success": success,
                "register_user": True,
                "message": message,
                "tokens": tokens,
                "user_data": user_data,
                "posts": [],
            },
            status=200 if success else 400,
        )

# ---------------------------
# USER DETAIL
# ---------------------------
class UserDetailView(generics.RetrieveUpdateAPIView):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]
    lookup_field = "uuid"

# ---------------------------
# POST VIEW (MULTIPLE MEDIA)
# ---------------------------
class UserPostView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, user_uuid):
        user = get_object_or_404(User, uuid=user_uuid)
        posts = Post.objects.filter(user=user).order_by("-created_at")

        data = []
        for post in posts:
            media_list = []
            for media in post.media.all():
                try:
                    presigned_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        media.file_path,
                        expires=timedelta(hours=1)
                    )
                except Exception:
                    presigned_url = f"{settings.MINIO_URL}/{settings.MINIO_BUCKET}/{media.file_path}"

                media_list.append({
                    "uuid": str(media.uuid),
                    "media_type": media.media_type,
                    "file_url": presigned_url,
                    "created_at": media.created_at,
                })

            # 🔹 Likes info
            likes_count = post.likes.count()
            user_liked = post.likes.filter(user=request.user).exists()

            data.append({
                "uuid": str(post.uuid),
                "caption": post.caption,
                "created_at": post.created_at,
                "media": media_list,
                "likes": {
                    "count": likes_count,
                    "liked_by_me": user_liked
                }
            })

        return Response(data, status=200)
    def post(self, request, user_uuid):
        """
        Create a post with caption and upload files (images/videos).
        """
        user = get_object_or_404(User, uuid=user_uuid)

        post = Post.objects.create(
            user=user,
            caption=request.data.get("caption", "")
        )

        files = request.FILES.getlist("files")
        for file_obj in files:
            ext = file_obj.name.split(".")[-1].lower()
            media_type = "video" if ext in ["mp4", "mov", "avi", "mkv"] else "photo"

            object_name = f"users/{user.uuid}/posts/{post.uuid}/{uuid.uuid4()}.{ext}"

            upload_to_minio(
                settings.MINIO_BUCKET,
                object_name,
                file_obj,
                content_type=file_obj.content_type,
            )

            PostMedia.objects.create(
                post=post,
                media_type=media_type,
                file_path=object_name
            )

            if not getattr(post, "thumbnail", None) and media_type == "photo":
                post.thumbnail = f"{settings.MINIO_URL}/{settings.MINIO_BUCKET}/{object_name}"
                post.save(update_fields=["thumbnail"])

        serializer = PostSerializer(post, context={"request": request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def delete(self, request, user_uuid, post_uuid=None):
        """
        Delete a post (and all its media from MinIO).
        """
        user = get_object_or_404(User, uuid=user_uuid)
        post = get_object_or_404(Post, uuid=post_uuid, user=user)

        # Delete all related media from MinIO
        for media in post.media.all():
            try:
                minio_client.remove_object(settings.MINIO_BUCKET, media.file_path)
            except Exception as e:
                print(f"⚠️ Failed to delete {media.file_path} from MinIO: {e}")

        # Delete post + media from DB
        post.delete()

        return Response({"message": "Post deleted successfully"}, status=status.HTTP_204_NO_CONTENT)
    
# ---------------------------
# STORY VIEW
# ---------------------------
class UserStoryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        user_uuid = kwargs.get("user_uuid", None)

        if user_uuid:
            user = get_object_or_404(User, uuid=user_uuid)
            stories = Story.objects.filter(
                user=user, expires_at__gt=timezone.now()
            ).order_by("-created_at")

            serializer = StorySerializer(stories, many=True, context={"request": request})
            return Response({
                "user": {
                    "uuid": str(user.uuid),
                    "username": user.userName,
                    "stories": serializer.data
                }
            })

        # else → feed logic
        following_users = Follow.objects.filter(
            follower=request.user, status="accepted"
        ).values_list("following", flat=True)

        stories = Story.objects.filter(
            Q(user=request.user) | Q(user__in=following_users),
            expires_at__gt=timezone.now()
        ).select_related("user").order_by("-created_at")

        serializer = StorySerializer(stories, many=True, context={"request": request})
        return Response(serializer.data)



    # def get(self, request, user_uuid=None):
    #     if user_uuid:
    #         # Get stories for a specific user
    #         user = get_object_or_404(User, uuid=user_uuid)
    #         stories = Story.objects.filter(
    #             user=user, expires_at__gt=timezone.now()
    #         ).order_by("-created_at")

    #         serializer = StorySerializer(stories, many=True, context={"request": request})
    #         return Response({
    #             "user": {
    #                 "uuid": str(user.uuid),
    #                 "username": user.userName,
    #                 "stories": serializer.data
    #             }
    #         })

    #     # ✅ Get all followings
    #     following_users = Follow.objects.filter(
    #         follower=request.user
    #     ).values_list("following_id", flat=True)

    #     # ✅ Include self also (optional: if you want to show own stories first)
    #     user_ids = list(following_users) + [request.user.id]

    #     # ✅ Get active stories of all followings
    #     stories = Story.objects.filter(
    #         user_id__in=user_ids, expires_at__gt=timezone.now()
    #     ).select_related("user").order_by("user", "-created_at")

    #     # ✅ Group stories by user
    #     grouped = {}
    #     for story in stories:
    #         if story.user.uuid not in grouped:
    #             grouped[story.user.uuid] = {
    #                 "user": {
    #                     "uuid": str(story.user.uuid),
    #                     "username": story.user.userName,
    #                 },
    #                 "stories": []
    #             }
    #         grouped[story.user.uuid]["stories"].append(
    #             StorySerializer(story, context={"request": request}).data
    #         )

    #     return Response(list(grouped.values()))

    def post(self, request, user_uuid):
        user = get_object_or_404(User, uuid=user_uuid)
        if request.user != user:
            return Response(
                {"error": "You cannot upload story for another user."}, status=403
            )

        files = request.FILES.getlist("files")
        if not files:
            return Response({"error": "No files uploaded."}, status=400)

        story_objs = []
        for file_obj in files:
            ext = file_obj.name.split(".")[-1].lower()
            media_type = "video" if ext in ["mp4", "mov", "avi", "mkv"] else "photo"

            object_name = f"users/{user.uuid}/stories/{uuid.uuid4()}.{ext}"
            upload_to_minio(
                settings.MINIO_BUCKET,
                object_name,
                file_obj,
                content_type=file_obj.content_type,
            )

            story = Story.objects.create(
                user=user,
                media_type=media_type,
                file_path=object_name,  # store object_name, not URL
                expires_at=timezone.now() + timedelta(hours=24),
            )
            story_objs.append(story)

        serializer = StorySerializer(story_objs, many=True, context={"request": request})
        return Response(serializer.data, status=201)

    def delete(self, request, user_uuid, story_uuid=None):
        """
        Delete a specific story (and its media from MinIO).
        """
        user = get_object_or_404(User, uuid=user_uuid)
        story = get_object_or_404(Story, uuid=story_uuid, user=user)

        # Ensure user owns the story
        if request.user != user:
            return Response(
                {"error": "You cannot delete another user's story."}, status=403
            )

        # Delete media from MinIO
        try:
            minio_client.remove_object(settings.MINIO_BUCKET, story.file_path)
        except Exception as e:
            print(f"⚠️ Failed to delete {story.file_path} from MinIO: {e}")

        story.delete()
        return Response({"message": "Story deleted successfully"}, status=204)

class FollowersStoryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        # ✅ Get IDs of all users I follow (with accepted status)
        following_users = Follow.objects.filter(
            follower=request.user, status="accepted"
        ).values_list("following", flat=True)

        # ✅ Fetch only their active stories
        stories = Story.objects.filter(
            user__in=following_users,
            expires_at__gt=timezone.now()
        ).select_related("user").order_by("-created_at")

        # ✅ Serialize & group stories by user (like Instagram)
        grouped = {}
        for story in stories:
            if story.user.uuid not in grouped:
                grouped[story.user.uuid] = {
                    "user": {
                        "uuid": str(story.user.uuid),
                        "username": story.user.userName,
                    },
                    "stories": []
                }
            grouped[story.user.uuid]["stories"].append(
                StorySerializer(story, context={"request": request}).data
            )

        return Response(list(grouped.values()))

# ---------------------------
# COIN APIs
# ---------------------------
class CoinPackagesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        packages = [
            {
                "coins": 100,
                "price": 52.99,
                "bonus": "100% More",
                "isPopular": False,
                "originalCoins": 50,
            },
            {
                "coins": 250,
                "price": 109.99,
                "bonus": "150% More",
                "isPopular": True,
                "originalCoins": 100,
                "tag": "Best Value",
            },
            {
                "coins": 450,
                "price": 214.99,
                "bonus": "225% More",
                "isPopular": False,
                "originalCoins": 200,
            },
            {
                "coins": 1125,
                "price": 539.99,
                "bonus": "125% More",
                "isPopular": False,
                "originalCoins": 500,
            },
            {
                "coins": 2500,
                "price": 1069.99,
                "bonus": "150% More",
                "isPopular": True,
                "originalCoins": 1000,
                "tag": "Popular",
            },
            {
                "coins": 3000,
                "price": 1599.99,
                "bonus": "100% More",
                "isPopular": False,
                "originalCoins": 1500,
            },
        ]
        return Response({"packages": packages}, status=200)

class CurrentBalanceView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        current_balance = 1200
        return Response({"balance": current_balance}, status=200)

class CoinHistoryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        history = [
            {
                "id": "TXN001",
                "coins": 100,
                "amount": 52.99,
                "status": "Completed",
                "paymentMethod": "Google Play",
                "date": (datetime.now() - timedelta(days=1)).isoformat(),
                "orderId": "GPA.1756878287634.892",
                "transactionId": "COIN_PURCHASE_1756878285626_206",
            },
            {
                "id": "TXN002",
                "coins": 250,
                "amount": 109.99,
                "status": "Completed",
                "paymentMethod": "Visa Card",
                "date": (datetime.now() - timedelta(days=3)).isoformat(),
                "orderId": "RZP_1756878287634.893",
                "transactionId": "COIN_PURCHASE_1756878285626_207",
            },
            {
                "id": "TXN003",
                "coins": 450,
                "amount": 214.99,
                "status": "Failed",
                "paymentMethod": "Google Play",
                "date": (datetime.now() - timedelta(days=5)).isoformat(),
                "orderId": "GPA.1756878287634.894",
                "transactionId": "COIN_PURCHASE_1756878285626_208",
            },
            {
                "id": "TXN004",
                "coins": 3000,
                "amount": 1599.99,
                "status": "Completed",
                "paymentMethod": "Google Play",
                "date": (datetime.now() - timedelta(days=7)).isoformat(),
                "orderId": "GPA.1756878287634.895",
                "transactionId": "COIN_PURCHASE_1756878285626_209",
            },
        ]
        return Response(history, status=200)
    
minio_client = Minio(
    settings.MINIO_ENDPOINT,
    access_key=settings.MINIO_ACCESS_KEY,
    secret_key=settings.MINIO_SECRET_KEY,
    secure=False,  # set True if using https
)

class PresignedUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        content_type = request.data.get("content_type")

        if not content_type:
            return Response({"error": "content_type required"}, status=400)

        # Always overwrite old profile picture
        object_name = f"users/{request.user.uuid}/profile_image.jpg"

        # Generate presigned PUT URL (valid for 10 minutes)
        upload_url = minio_client.presigned_put_object(
            settings.MINIO_BUCKET,
            object_name,
            expires=timedelta(minutes=10)
        )

        # ✅ Save only the object name in DB
        request.user.profile_image = object_name
        request.user.save()

        return Response({
            "upload_url": upload_url,
            "object_name": object_name  # client can later use GET endpoint
        }, status=200)

class UpdateProfilePictureView(APIView):
    
    """
    Update user's profile_image after upload
    """
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, uuid):
        object_name = request.data.get("profile_image")

        if not object_name:
            return Response({"error": "profile_image required"}, status=400)

        try:
            user = User.objects.get(uuid=uuid)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        # Save MinIO path in DB
        user.profile_image = object_name
        user.save(update_fields=["profile_image"])

        return Response({
            "success": True,
            "message": "Profile picture updated",
            "profile_image": object_name
        }, status=200)

class PresignedProfileImageView(APIView):
    """
    Get presigned URL for user's profile image
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, uuid):
        try:
            user = User.objects.get(uuid=uuid)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=status.HTTP_404_NOT_FOUND)

        if not user.profile_image:
            return Response({"error": "No profile image"}, status=status.HTTP_404_NOT_FOUND)

        # Generate presigned GET URL (valid 10 minutes)
        url = minio_client.presigned_get_object(
            settings.MINIO_BUCKET,
            user.profile_image,
            expires=timedelta(minutes=10)
        )

        return Response({
            "uuid": str(user.uuid),
            "profile_image": url
        }, status=200)
    
class PresignedPostMediaUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, post_uuid):
        content_type = request.data.get("content_type")
        if not content_type:
            return Response({"error": "content_type required"}, status=400)

        # 🔹 Auto-detect extension from content_type
        ext = mimetypes.guess_extension(content_type)  # e.g. ".jpg", ".mp4"
        if not ext:
            return Response({"error": "Unsupported content_type"}, status=400)

        ext = ext.lstrip(".")  # remove dot → "jpg" instead of ".jpg"

        # find post
        post = get_object_or_404(Post, uuid=post_uuid, user=request.user)

        # create placeholder PostMedia
        post_media = PostMedia.objects.create(post=post, media_type="photo")

        # generate object name
        object_name = f"users/{request.user.uuid}/posts/{post.uuid}/{post_media.uuid}.{ext}"

        # generate presigned upload URL
        upload_url = minio_client.presigned_put_object(
            settings.MINIO_BUCKET,
            object_name,
            expires=timedelta(hours=1),
        )

        # store only object_name in DB
        if content_type.startswith("video"):
            post_media.media_type = "video"
        else:
            post_media.media_type = "photo"

        post_media.file_path = object_name   # ✅ store object key only
        post_media.save(update_fields=["file_path", "media_type"])

        # return both presigned upload_url and public file_url for preview
        return Response({
            "upload_url": upload_url,
            "file_url": f"{settings.MINIO_URL}/{settings.MINIO_BUCKET}/{object_name}",  # ✅ return URL but don’t store
            "media_uuid": post_media.uuid,
            "media_type": post_media.media_type
        }, status=200)

class PresignedStoryUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        content_type = request.data.get("content_type")
        caption = request.data.get("caption", "")

        if not content_type:
            return Response({"error": "content_type required"}, status=400)

        # 🔹 Auto-detect extension from content_type
        ext = mimetypes.guess_extension(content_type)  # e.g. ".jpg", ".mp4"
        if not ext:
            return Response({"error": "Unsupported content_type"}, status=400)

        ext = ext.lstrip(".")

        # determine media_type
        media_type = "video" if content_type.startswith("video") else "photo"

        # create placeholder Story
        story = Story.objects.create(
            user=request.user,
            media_type=media_type,
            caption=caption,
            expires_at=timezone.now() + timezone.timedelta(hours=24),
            is_active=True,
        )

        # generate object name
        object_name = f"users/{request.user.uuid}/stories/{story.uuid}.{ext}"

        # generate presigned upload URL
        upload_url = minio_client.presigned_put_object(
            settings.MINIO_BUCKET,
            object_name,
            expires=timedelta(minutes=10),
        )

        # store only object_name in DB
        story.file_path = object_name
        story.save(update_fields=["file_path"])

        # return both presigned upload_url and public file_url for preview
        return Response({
            "upload_url": upload_url,
            "file_url": f"{settings.MINIO_URL}/{settings.MINIO_BUCKET}/{object_name}",  # public preview URL
            "story_uuid": story.uuid,
            "media_type": story.media_type,
            "expires_at": story.expires_at,
        }, status=200)
    
# --------------------
# COMMENTS
# --------------------
class CommentListCreateView(generics.ListCreateAPIView):
    serializer_class = CommentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        post_uuid = self.kwargs["post_uuid"]
        return Comment.objects.filter(post__uuid=post_uuid).select_related("user")

    def perform_create(self, serializer):
        post = get_object_or_404(Post, uuid=self.kwargs["post_uuid"])
        serializer.save(post=post, user=self.request.user)

# --------------------
# LIKES
# --------------------
class LikeToggleView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, post_uuid):
        post = get_object_or_404(Post, uuid=post_uuid)
        like, created = Like.objects.get_or_create(post=post, user=request.user)

        notif = None  # store reference to notification

        if not created:
            # 🔹 Unlike
            like.delete()

            # 🔹 Delete old like notification (only if actor ≠ recipient)
            if post.user != request.user:
                Notification.objects.filter(
                    recipient=post.user,
                    actor=request.user,
                    target_uuid=post.uuid,
                    notification_type="post_like"
                ).delete()

            event_data = {
                "event": "unlike",
                "post_uuid": str(post.uuid),
                "user_uuid": str(request.user.uuid),
                "username": request.user.userName,
                "notification_uuid": None,
                "is_read": None
            }
            message = {"message": "Unliked", "liked": False}

        else:
            # 🔹 Like
            if post.user != request.user:   # 👈 Prevent self-like notifications
                notif = Notification.objects.create(
                    recipient=post.user,      # post owner
                    actor=request.user,       # liker
                    verb="liked your post",
                    target_uuid=post.uuid,    # post identifier
                    notification_type="post_like"
                )

                event_data = {
                    "event": "like",
                    "post_uuid": str(post.uuid),
                    "user_uuid": str(request.user.uuid),
                    "username": request.user.userName,
                    "notification_uuid": str(notif.uuid),
                    "is_read": notif.is_read,
                    "created_at": notif.created_at.isoformat()
                }
            else:
                # 👈 Self-like → no notification
                event_data = None

            message = {"message": "Liked", "liked": True}

        # 🔹 Notify post owner only (skip if self-like)
        if event_data:
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f"user_{post.user.uuid}",   # 👈 owner’s WS group
                {"type": "user_event", "data": event_data}
            )

        return Response(message)

class PostLikeListView(generics.ListAPIView):
    serializer_class = LikeUserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        post_uuid = self.kwargs["post_uuid"]
        post = get_object_or_404(Post, uuid=post_uuid)
        return Like.objects.filter(post=post).select_related("user")

    def get_serializer_context(self):
        # 👈 pass request to serializer for follow check
        context = super().get_serializer_context()
        context["request"] = self.request
        return context
# --------------------
# FOLLOW
# --------------------

class FollowToggleView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, user_uuid):
        following = get_object_or_404(User, uuid=user_uuid)

        if following == request.user:
            return Response({"error": "You cannot follow yourself"}, status=400)

        follow = Follow.objects.filter(follower=request.user, following=following).first()

        if not follow:
            # 🔹 New follow request
            follow = Follow.objects.create(
                follower=request.user,
                following=following,
                status="pending"
            )
            event = "follow_request"
            message = "Follow request sent"
            following_state = "pending"

            # 🔹 Remove any stale notifications for this request
            Notification.objects.filter(
                recipient__in=[request.user, following],
                target_uuid=follow.uuid,
                notification_type__in=[
                    "follow_request_sent",
                    "follow_request_received"
                ]
            ).delete()

            # 🔹 Create notifications
            Notification.objects.create(
                recipient=request.user,
                actor=following,
                verb="You sent a follow request",
                target_uuid=follow.uuid,
                notification_type="follow_request_sent"
            )
            Notification.objects.create(
                recipient=following,
                actor=request.user,
                verb="sent you a follow request",
                target_uuid=follow.uuid,
                notification_type="follow_request_received"
            )

        elif follow.status == "pending":
            # Cancel follow request
            Notification.objects.filter(target_uuid=follow.uuid).delete()
            follow.delete()
            event = "cancel_request"
            message = "Follow request cancelled"
            following_state = False
            follow = None

        elif follow.status == "accepted":
            # Unfollow - Remove both directions if mutual
            if follow.is_mutual:
                # Remove the reverse follow relationship
                reverse_follow = Follow.objects.filter(
                    follower=following, 
                    following=request.user, 
                    status="accepted"
                ).first()
                if reverse_follow:
                    Notification.objects.filter(target_uuid=reverse_follow.uuid).delete()
                    reverse_follow.delete()

            Notification.objects.filter(target_uuid=follow.uuid).delete()
            follow.delete()
            event = "unfollow"
            message = "Unfollowed"
            following_state = False
            follow = None

        elif follow.status == "rejected":
            # Resend follow request
            Notification.objects.filter(target_uuid=follow.uuid).delete()
            follow.status = "pending"
            follow.save()
            event = "follow_request"
            message = "Follow request re-sent"
            following_state = "pending"

            # 🔹 Create fresh notifications
            Notification.objects.create(
                recipient=request.user,
                actor=following,
                verb="You sent a follow request again",
                target_uuid=follow.uuid,
                notification_type="follow_request_sent"
            )
            Notification.objects.create(
                recipient=following,
                actor=request.user,
                verb="sent you a follow request again",
                target_uuid=follow.uuid,
                notification_type="follow_request_received"
            )

        # 🔹 WebSocket push
        event_data = {
            "event": event,
            "follower_uuid": str(request.user.uuid),
            "follower_username": request.user.userName,
            "following_uuid": str(following.uuid),
            "following_username": following.userName,
            "status": following_state,
        }

        channel_layer = get_channel_layer()
        async_to_sync(channel_layer.group_send)(
            f"user_{following.uuid}", {"type": "user_event", "data": event_data}
        )
        async_to_sync(channel_layer.group_send)(
            f"user_{request.user.uuid}", {"type": "user_event", "data": event_data}
        )

        return Response({
            "message": message,
            "following": following_state,
            "follow_uuid": str(follow.uuid) if follow else None
        })

class FollowRespondView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, follow_uuid):
        follow = get_object_or_404(Follow, uuid=follow_uuid, following=request.user)
        action = request.data.get("action")

        if action not in ["accept", "reject"]:
            return Response({"error": "Invalid action"}, status=400)

        # 🔹 Delete old notifications for this follow request
        Notification.objects.filter(target_uuid=follow_uuid).delete()

        if action == "accept":
            follow.status = "accepted"
            message = "Follow request accepted - You are now mutually following each other"
            event = "follow_accepted"

            # 🔹 CREATE MUTUAL FOLLOW RELATIONSHIP
            # Create or update the reverse follow relationship automatically
            reverse_follow, created = Follow.objects.get_or_create(
                follower=request.user,
                following=follow.follower,
                defaults={
                    'status': 'accepted',
                    'is_mutual': True
                }
            )
            
            # If it already existed, update it to accepted
            if not created:
                reverse_follow.status = 'accepted'
                reverse_follow.is_mutual = True
                reverse_follow.save()

            # Mark both follows as mutual
            follow.is_mutual = True
            follow.save()

            # Create new notifications for both users about mutual following
            Notification.objects.create(
                recipient=follow.follower,
                actor=request.user,
                verb="accepted your follow request - You are now mutually following",
                target_uuid=follow.uuid,
                notification_type="follow_request_accepted"
            )
            Notification.objects.create(
                recipient=request.user,
                actor=follow.follower,
                verb="You accepted a follow request - You are now mutually following",
                target_uuid=follow.uuid,
                notification_type="follow_request_accepted"
            )

        else:  # reject
            follow.status = "rejected"
            message = "Follow request rejected"
            event = "follow_rejected"

            Notification.objects.create(
                recipient=follow.follower,
                actor=request.user,
                verb="rejected your follow request",
                target_uuid=follow.uuid,
                notification_type="follow_request_rejected"
            )
            Notification.objects.create(
                recipient=request.user,
                actor=follow.follower,
                verb="You rejected a follow request",
                target_uuid=follow.uuid,
                notification_type="follow_request_rejected"
            )

        follow.save()

        # 🔹 WebSocket push to both users
        channel_layer = get_channel_layer()
        
        # Notify the original requester
        async_to_sync(channel_layer.group_send)(
            f"user_{follow.follower.uuid}",
            {"type": "user_event", "data": {
                "event": event,
                "follower_uuid": str(follow.follower.uuid),
                "follower_username": follow.follower.userName,
                "following_uuid": str(follow.following.uuid),
                "following_username": follow.following.userName,
                "status": follow.status,
                "is_mutual": follow.is_mutual if action == "accept" else False,
            }}
        )
        
        # Notify the accepter/rejecter
        async_to_sync(channel_layer.group_send)(
            f"user_{request.user.uuid}",
            {"type": "user_event", "data": {
                "event": event,
                "follower_uuid": str(request.user.uuid),
                "follower_username": request.user.userName,
                "following_uuid": str(follow.follower.uuid),
                "following_username": follow.follower.userName,
                "status": "accepted" if action == "accept" else "none",
                "is_mutual": follow.is_mutual if action == "accept" else False,
            }}
        )

        return Response({
            "message": message, 
            "status": follow.status,
            "is_mutual": follow.is_mutual if action == "accept" else False
        })

class UserListWithFollowFilterView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        filter_type = request.query_params.get("filter")
        current_user = request.user

        print(f"🔍 Filter type: {filter_type}, Current user: {current_user.userName}")

        if filter_type in ["followed", "pending", "rejected"]:
            # fetch only users that match follow status
            users = User.objects.filter(
                uuid__in=Follow.objects.filter(
                    follower=current_user, status=filter_type
                ).values_list("following__uuid", flat=True)
            )
            print(f"✅ {filter_type.capitalize()} users count: {users.count()}")

        elif filter_type == "not_followed":
            # exclude users already followed by me
            followed_users = Follow.objects.filter(
                follower=current_user
            ).values_list("following__uuid", flat=True)

            users = User.objects.exclude(uuid=current_user.uuid).exclude(uuid__in=followed_users)
            print(f"✅ Not followed users count: {users.count()}")

        else:  # default: show all (except self)
            users = User.objects.exclude(uuid=current_user.uuid)
            print(f"✅ All users count: {users.count()}")

        # build follow maps
        outgoing = Follow.objects.filter(follower=current_user)  # me → others
        incoming = Follow.objects.filter(following=current_user) # others → me

        outgoing_map = {f.following.uuid: f.status for f in outgoing}
        incoming_map = {f.follower.uuid: f.status for f in incoming}

        result = []
        for user in users:
            my_status = outgoing_map.get(user.uuid, None)   # how I follow them
            their_status = incoming_map.get(user.uuid, None)  # how they follow me

            print(f"👤 {user.userName} → me→them: {my_status}, them→me: {their_status}")

            # presigned profile image url
            profile_image_url = None
            if user.profile_image:
                try:
                    profile_image_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        user.profile_image,
                        expires=timedelta(hours=1),
                    )
                except S3Error:
                    profile_image_url = None

            result.append({
                "uuid": str(user.uuid),
                "username": user.userName,
                "my_status": my_status,       # relationship from me → user
                "their_status": their_status, # relationship from user → me
                "profile_image": profile_image_url,
            })

        return Response(result, status=200)

class NotificationListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        notifications = request.user.notifications.all()
        serializer = NotificationSerializer(notifications, many=True)
        return Response(serializer.data, status=200)

class NotificationUnreadCountView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        count = request.user.notifications.filter(is_read=False).count()
        return Response({"unread_count": count}, status=200)

class NotificationMarkReadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, notification_uuid):
        notif = get_object_or_404(Notification, uuid=notification_uuid, recipient=request.user)
        notif.is_read = True
        notif.save()
        serializer = NotificationSerializer(notif)
        return Response(serializer.data, status=200)

class NotificationMarkAllReadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        updated = request.user.notifications.filter(is_read=False).update(is_read=True)
        return Response({"message": f"{updated} notifications marked as read"}, status=200)
    
class SafePageNumberPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "limit"

    def paginate_queryset(self, queryset, request, view=None):
        try:
            return super().paginate_queryset(queryset, request, view=view)
        except Exception:
            # If page is out of range, return empty list instead of 404
            self.page = []
            return []
    
    def get_paginated_response(self, data):
        return Response({
            "count": getattr(self.page, "paginator", None).count if self.page else 0,
            "next": self.get_next_link() if self.page else None,
            "previous": self.get_previous_link() if self.page else None,
            "results": data,
        })

class FeedView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        following_users = Follow.objects.filter(
            follower=request.user, status="accepted"
        ).values_list("following", flat=True)

        # Annotate posts with saved status using Exists
        posts = Post.objects.filter(
            Q(user=request.user) | Q(user__in=following_users)
        ).annotate(
            is_saved_by_me=Exists(
                SavedPost.objects.filter(
                    post=OuterRef('pk'),
                    user=request.user
                )
            )
        ).order_by("-created_at")

        paginator = SafePageNumberPagination()
        result_page = paginator.paginate_queryset(posts, request)
        serializer = FeedPostSerializer(result_page, many=True, context={"request": request})
        return paginator.get_paginated_response(serializer.data)

class UserProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, uuid):
        user = get_object_or_404(User, uuid=uuid)

        # Stories
        stories = Story.objects.filter(user=user, is_active=True).order_by("-created_at")
        story_data = StorySerializer(stories, many=True, context={"request": request}).data

        # Followers / Following counts
        followers_count = Follow.objects.filter(following=user, status="accepted").count()
        following_count = Follow.objects.filter(follower=user, status="accepted").count()

        # Enhanced Follow Status
        follow_status = self.get_follow_status(request.user, user)

        # Get user data WITHOUT posts
        user_data = UserProfileSerializer(user, context={"request": request}).data

        # Get posts separately with enhanced data
        posts = Post.objects.filter(user=user).order_by("-created_at")
        post_data = []
        for post in posts:
            post_dict = PostSerializer(post, context={"request": request}).data
            post_dict["likes"] = {
                "count": post.likes.count(),
                "liked_by_me": post.likes.filter(user=request.user).exists()
            }
            post_data.append(post_dict)

        return Response({
            "user": user_data,
            "followers_count": followers_count,
            "following_count": following_count,
            "follow_status": follow_status,
            "posts": post_data,
            "stories": story_data,
        })

    def get_follow_status(self, current_user, target_user):
        """
        Simplified follow status - only shows is_following and is_pending
        """
        # If viewing own profile
        if current_user.uuid == target_user.uuid:
            return {
                "is_following": False,
                "is_pending": False
            }

        # Check if current user is following target user
        following_relationship = Follow.objects.filter(
            follower=current_user, 
            following=target_user
        ).first()

        if not following_relationship:
            # Not following at all
            return {
                "is_following": False,
                "is_pending": False
            }
        
        if following_relationship.status == "accepted":
            # Following
            return {
                "is_following": True,
                "is_pending": False
            }
        
        elif following_relationship.status == "pending":
            # Request pending
            return {
                "is_following": False,
                "is_pending": True
            }
        
        # Default case (shouldn't reach here normally)
        return {
            "is_following": False,
            "is_pending": False
        }

    def put(self, request, uuid):
        """Update user profile - only allow users to update their own profile"""
        user = get_object_or_404(User, uuid=uuid)
        
        # Check if the authenticated user is trying to update their own profile
        if request.user.uuid != user.uuid:
            return Response(
                {"error": "You can only update your own profile."}, 
                status=status.HTTP_403_FORBIDDEN
            )
        
        serializer = UserProfileUpdateSerializer(
            user, 
            data=request.data, 
            partial=True,  # Allow partial updates
            context={"request": request}
        )
        
        if serializer.is_valid():
            serializer.save()
            
            # Return updated profile data
            updated_user = UserProfileSerializer(user, context={"request": request})
            return Response({
                "message": "Profile updated successfully",
                "user": updated_user.data
            }, status=status.HTTP_200_OK)
        
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, uuid):
        """PATCH method for partial updates (same logic as PUT)"""
        return self.put(request, uuid)

class ChatRoomCreateView(APIView):
    """
    Create (or fetch existing) chat room between two users.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        other_uuid = request.data.get("user_uuid")
        if not other_uuid:
            return Response({"error": "user_uuid required"}, status=400)

        user1 = request.user
        user2 = get_object_or_404(User, uuid=other_uuid)

        # Check if room already exists with both participants
        room = ChatRoom.objects.filter(participants=user1).filter(participants=user2).first()
        room_created = False
        
        if not room:
            room = ChatRoom.objects.create()
            room.participants.add(user1, user2)
            room_created = True

        # Send room creation notification via WebSocket
        if room_created:
            self.notify_room_creation(room, user1, user2)

        return Response(ChatRoomSerializer(room, context={"request": request}).data)

    def notify_room_creation(self, room, user1, user2):
        """Send room creation notification using notification service"""
        ChatNotificationService.send_room_created_notification(room, user1)

class ChatRoomListView(generics.ListAPIView):
    """
    List all chat rooms for the logged-in user.
    """
    serializer_class = ChatRoomSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return ChatRoom.objects.filter(participants=self.request.user).order_by("-created_at")

class ChatMessageListCreateView(generics.ListCreateAPIView):
    """
    List messages in a room OR send new message.
    """
    serializer_class = ChatMessageSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_paginate_by(self, queryset):
        return 10

    def get_queryset(self):
        room_uuid = self.kwargs["room_uuid"]
        return ChatMessage.objects.filter(room__uuid=room_uuid).order_by("-created_at")

    def perform_create(self, serializer):
        room_uuid = self.kwargs["room_uuid"]
        room = get_object_or_404(ChatRoom, uuid=room_uuid)
        
        # Save the message
        message = serializer.save(room=room, sender=self.request.user)
        
        # Send real-time notification via WebSocket
        self.send_realtime_message(message, room)

    def send_realtime_message(self, message, room):
        """Send message to WebSocket consumers with notifications"""
        channel_layer = get_channel_layer()
        
        # Serialize the message
        serialized_message = ChatMessageSerializer(message).data
        
        # Send to the specific room group
        async_to_sync(channel_layer.group_send)(
            f"chat_{room.uuid}",
            {
                "type": "chat_message",
                "data": serialized_message
            }
        )
        
        # Use the notification service for smart notifications
        ChatNotificationService.send_message_notification(message, room)

    def send_message_notifications(self, message, room):
        """Send message notifications to all participants"""
        channel_layer = get_channel_layer()
        
        # Get other participants (excluding sender)
        other_participants = room.participants.exclude(uuid=self.request.user.uuid)
        
        notification_data = {
            'type': 'new_message',
            'room_uuid': str(room.uuid),
            'sender': self.request.user.userName,
            'content': message.content or 'Sent a file',
            'message_uuid': str(message.uuid),
            'created_at': message.created_at.isoformat()
        }
        
        for participant in other_participants:
            # Send to user's personal notification channel
            async_to_sync(channel_layer.group_send)(
                f"user_{participant.uuid}",
                {
                    "type": "message_notification",
                    "data": notification_data
                }
            )

class ChatRoomExistenceCheckView(APIView):
    """
    Check if a chat room already exists between the authenticated user and another user.
    If exists: return room with last 10 messages
    If not exists: create new room and return it
    URL pattern: /api/check-chatroom/<user_uuid>/
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, user_uuid):
        """
        Check if a chatroom exists between authenticated user (from token) and target user (from URL)
        If no room exists, create a new one
        """
        try:
            # Get the target user by UUID from URL
            target_user = get_object_or_404(User, uuid=user_uuid)
            
            # Get authenticated user from token
            current_user = request.user
            
            # Prevent checking with self
            if current_user.uuid == target_user.uuid:
                return Response({
                    "error": "Cannot create chatroom with yourself"
                }, status=status.HTTP_400_BAD_REQUEST)
            
            # Check if room already exists with both participants
            existing_room = ChatRoom.objects.filter(
                participants=current_user
            ).filter(
                participants=target_user
            ).first()
            
            room_created = False
            
            if not existing_room:
                # Room doesn't exist - create new room
                existing_room = ChatRoom.objects.create()
                existing_room.participants.add(current_user, target_user)
                room_created = True
                
                # Send room creation notification
                self.notify_room_creation(existing_room, current_user, target_user)
            
            # Get last 10 messages from the room (will be empty for new rooms)
            last_messages = ChatMessage.objects.filter(
                room=existing_room
            ).order_by('-created_at')[:10]
            
            # Reverse the messages so oldest appears first (normal chat order)
            messages_list = list(reversed(last_messages))
            
            # Serialize the room and messages
            room_serializer = ChatRoomSerializer(existing_room, context={"request": request})
            messages_serializer = ChatMessageSerializer(
                messages_list, 
                many=True, 
                context={"request": request}
            )
            
            return Response({
                "exists": not room_created,
                "room_created": room_created,
                "room": room_serializer.data,
                "last_messages": messages_serializer.data,
                "messages_count": len(messages_list),
                "message": "New chat room created" if room_created else "Chat room already exists"
            }, status=status.HTTP_201_CREATED if room_created else status.HTTP_200_OK)
                
        except User.DoesNotExist:
            return Response({
                "error": "User not found"
            }, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({
                "error": f"An error occurred: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def notify_room_creation(self, room, user1, user2):
        """Send room creation notification using notification service"""
        ChatNotificationService.send_room_created_notification(room, user1)

class ChatFileUploadView(APIView):
    """
    Upload files for chat messages
    """
    permission_classes = [permissions.IsAuthenticated]
    
    def post(self, request):
        try:
            room_uuid = request.data.get('room_uuid')
            file = request.FILES.get('file')
            message_content = request.data.get('content', '')
            reply_to_uuid = request.data.get('reply_to')
            
            if not room_uuid or not file:
                return Response({
                    "error": "room_uuid and file are required"
                }, status=status.HTTP_400_BAD_REQUEST)
            
            # Get room and check permissions
            room = get_object_or_404(ChatRoom, uuid=room_uuid)
            if request.user not in room.participants.all():
                return Response({
                    "error": "You are not a participant in this room"
                }, status=status.HTTP_403_FORBIDDEN)
            
            # Determine message type
            content_type = file.content_type
            if content_type.startswith('image/'):
                message_type = 'image'
            elif content_type.startswith('video/'):
                message_type = 'video'
            elif content_type.startswith('audio/'):
                message_type = 'audio'
            else:
                message_type = 'file'
            
            # Upload file to MinIO
            file_path = f"chat_files/{room_uuid}/{uuid.uuid4()}_{file.name}"
            minio_client.put_object(
                settings.MINIO_BUCKET,
                file_path,
                file,
                file.size,
                content_type=content_type
            )
            
            # Get reply_to message if specified
            reply_to_message = None
            if reply_to_uuid:
                try:
                    reply_to_message = ChatMessage.objects.get(uuid=reply_to_uuid)
                except ChatMessage.DoesNotExist:
                    pass
            
            # Create message
            message = ChatMessage.objects.create(
                room=room,
                sender=request.user,
                content=message_content,
                message_type=message_type,
                file_path=file_path,
                file_name=file.name,
                file_size=file.size,
                reply_to=reply_to_message
            )
            
            # Send real-time notification
            self.send_realtime_message(message, room)
            
            serializer = ChatMessageSerializer(message, context={"request": request})
            return Response(serializer.data, status=status.HTTP_201_CREATED)
            
        except Exception as e:
            return Response({
                "error": f"An error occurred: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def send_realtime_message(self, message, room):
        """Send message to WebSocket consumers with notifications"""
        channel_layer = get_channel_layer()
        serialized_message = ChatMessageSerializer(message).data
        
        async_to_sync(channel_layer.group_send)(
            f"chat_{room.uuid}",
            {
                "type": "chat_message",
                "data": serialized_message
            }
        )
        
        # Use the notification service
        ChatNotificationService.send_message_notification(message, room)

class MessageReactionView(APIView):
    """
    Add or remove reactions to messages
    """
    permission_classes = [permissions.IsAuthenticated]
    
    def post(self, request, message_uuid):
        try:
            message = get_object_or_404(ChatMessage, uuid=message_uuid)
            reaction_emoji = request.data.get('reaction')
            
            if not reaction_emoji:
                return Response({
                    "error": "reaction is required"
                }, status=status.HTTP_400_BAD_REQUEST)
            
            # Check if user is participant in the room
            if request.user not in message.room.participants.all():
                return Response({
                    "error": "You are not a participant in this room"
                }, status=status.HTTP_403_FORBIDDEN)
            
            # Check if reaction already exists
            existing_reaction = MessageReaction.objects.filter(
                message=message, 
                user=request.user
            ).first()
            
            if existing_reaction:
                if existing_reaction.reaction == reaction_emoji:
                    # Remove reaction if same emoji
                    existing_reaction.delete()
                    action = "removed"
                else:
                    # Update reaction if different emoji
                    existing_reaction.reaction = reaction_emoji
                    existing_reaction.save()
                    action = "updated"
            else:
                # Create new reaction
                MessageReaction.objects.create(
                    message=message,
                    user=request.user,
                    reaction=reaction_emoji
                )
                action = "added"
            
            # Send real-time reaction update
            self.send_reaction_update(message, request.user, reaction_emoji, action)
            
            # Get updated reaction counts
            reactions = message.reactions.values('reaction').annotate(count=Count('reaction'))
            reaction_counts = {r['reaction']: r['count'] for r in reactions}
            
            return Response({
                "message": f"Reaction {action}",
                "reaction_counts": reaction_counts
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            return Response({
                "error": f"An error occurred: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    # Update this method in your existing MessageReactionView:
    def send_reaction_update(self, message, user, reaction, action):
        """Send reaction update to WebSocket consumers with notifications"""
        channel_layer = get_channel_layer()
        
        # Send to room for real-time updates
        async_to_sync(channel_layer.group_send)(
            f"chat_{message.room.uuid}",
            {
                "type": "reaction_update",
                "data": {
                    "message_uuid": str(message.uuid),
                    "user_uuid": str(user.uuid),
                    "username": user.userName,
                    "reaction": reaction,
                    "action": action,
                    "timestamp": timezone.now().isoformat()
                }
            }
        )
        
        # Send notification using your existing system
        ChatNotificationService.send_reaction_notification(message, user, reaction, action)

class MarkMessageReadView(APIView):
    """
    Mark messages as read
    """
    permission_classes = [permissions.IsAuthenticated]
    
    def post(self, request):
        try:
            message_uuids = request.data.get('message_uuids', [])
            
            if not message_uuids:
                return Response({
                    "error": "message_uuids is required"
                }, status=status.HTTP_400_BAD_REQUEST)
            
            # Get messages and mark as read
            messages = ChatMessage.objects.filter(uuid__in=message_uuids)
            
            for message in messages:
                # Check if user is participant
                if request.user in message.room.participants.all():
                    message.read_by.add(request.user)
                    if not message.read_at:
                        message.read_at = timezone.now()
                        message.status = 'read'
                        message.save()
                    
                    # Send read receipt
                    self.send_read_receipt(message, request.user)
            
            return Response({
                "message": f"Marked {len(messages)} messages as read"
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            return Response({
                "error": f"An error occurred: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def send_read_receipt(self, message, user):
        """Send read receipt to WebSocket consumers"""
        channel_layer = get_channel_layer()
        
        async_to_sync(channel_layer.group_send)(
            f"chat_{message.room.uuid}",
            {
                "type": "read_receipt",
                "data": {
                    "message_uuid": str(message.uuid),
                    "read_by": str(user.uuid),
                    "username": user.userName,
                    "read_at": timezone.now().isoformat()
                }
            }
        )

class UserSearchView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        query = request.GET.get("q", "").strip()
        details = request.GET.get("details", "false").lower() == "true"
        
        if query:
            # 🔹 Search by username
            users = User.objects.filter(userName__icontains=query).exclude(uuid=request.user.uuid)
        else:
            # 🔹 No query → return random users (limit 20 for example)
            users = User.objects.exclude(uuid=request.user.uuid).order_by("?")[:20]

        # Follow relations - get all follow relationships for current user
        follows = Follow.objects.filter(follower=request.user)
        follow_map = {f.following.uuid: f for f in follows}

        results = []
        for user in users:
            # Initialize status variables
            follow_status = "not_following"
            is_request_sent_by_me = False
            is_following = False

            # Check if there's any follow relationship
            if user.uuid in follow_map:
                f = follow_map[user.uuid]
                if getattr(f, "status", None) == "accepted":
                    follow_status = "following"
                    is_following = True
                    is_request_sent_by_me = True  # Originally sent by me, now accepted
                elif getattr(f, "status", None) == "pending":
                    follow_status = "pending"
                    is_request_sent_by_me = True  # I sent the request, still pending
                else:
                    # Handle other statuses if any
                    follow_status = "not_following"
                    is_request_sent_by_me = False

            # 🔹 Handle profile_image properly
            profile_image_url = None
            if user.profile_image:
                try:
                    # If it's a FileField/ImageField object
                    if hasattr(user.profile_image, 'url'):
                        profile_image_url = user.profile_image.url
                    # If it's stored as a string (MinIO key or path)
                    else:
                        # Assuming you're using MinIO like in your FollowSerializer
                        from datetime import timedelta
                        # Import your MinIO client here
                        # from your_app.utils import minio_client
                        profile_image_url = minio_client.presigned_get_object(
                            settings.MINIO_BUCKET,
                            str(user.profile_image),
                            expires=timedelta(hours=1),
                        )
                except Exception as e:
                    # If MinIO fails or any other error, set to None
                    profile_image_url = None

            user_data = {
                "uuid": str(user.uuid),
                "userName": user.userName,
                "profile_image": profile_image_url,
                "follow_status": follow_status,
                "is_request_sent_by_me": is_request_sent_by_me,
                "is_following": is_following
            }

            if details:
                user_data["followers_count"] = Follow.objects.filter(following=user, status="accepted").count()
                user_data["following_count"] = Follow.objects.filter(follower=user, status="accepted").count()

            results.append(user_data)

        return Response({"results": results})

# Static list of Indian girl names
INDIAN_GIRL_NAMES = [
    "Aadhya", "Aahana", "Aakriti", "Aaliya", "Aanchal", "Aaradhya", "Aarohi", "Aastha", "Aayushi",
    "Abha", "Abhilasha", "Aditi", "Adrika", "Advika", "Afreen", "Agrata", "Ahana", "Aishani", "Aishwarya",
    "Akanksha", "Akira", "Akshara", "Alekhya", "Alisha", "Amara", "Amisha", "Amrita", "Amruta", "Anaisha",
    "Anamika", "Ananya", "Anaya", "Anika", "Anisha", "Anjali", "Ankita", "Anshika", "Antara", "Anuja",
    "Anvi", "Anvika", "Aparna", "Aradhana", "Archana", "Arpita", "Arshi", "Aruna", "Arya", "Ashita",
    "Ashna", "Asmita", "Astha", "Avani", "Avika", "Avni", "Ayana", "Ayushi", "Barkha", "Bhakti",
    "Bhavana", "Bhavika", "Bhumika", "Charita", "Charvi", "Chhavi", "Chitra", "Daksha", "Damini", "Darshana",
    "Deepa", "Deepali", "Deepika", "Deepti", "Devanshi", "Devika", "Diksha", "Disha", "Divya", "Diya",
    "Drishti", "Durga", "Ekta", "Esha", "Eshita", "Gargi", "Garima", "Gayatri", "Geet", "Geetanjali",
    "Gitanjali", "Grishma", "Gunjan", "Hansa", "Harini", "Harshita", "Hema", "Hemangi", "Hetal", "Himani",
    "Ira", "Ipsita", "Iraja", "Isha", "Ishani", "Ishita", "Iti", "Jahnavi", "Jasleen", "Jaya",
    "Jayanti", "Jhanvi", "Jigyasa", "Juhi", "Jyoti", "Jyotsna", "Kajal", "Kala", "Kalpana", "Kamakshi",
    "Kamya", "Kanak", "Kanika", "Kanupriya", "Karishma", "Kashish", "Kavita", "Kavya", "Kiran", "Kirti",
    "Komal", "Kriti", "Krupa", "Kruti", "Kshama", "Kumari", "Kusum", "Lakshmi", "Lalita", "Lavanya",
    "Leela", "Lekha", "Lipi", "Lopa", "Madhavi", "Madhumita", "Madhuri", "Mahima", "Maitreyi", "Malini",
    "Mallika", "Mamta", "Manasi", "Manisha", "Mansi", "Mantasha", "Manya", "Meera", "Megha", "Mehak",
    "Menaka", "Minal", "Mira", "Mitali", "Moksha", "Mridula", "Mrunal", "Mukta", "Myra", "Mythili",
    "Namita", "Nandini", "Nandika", "Navya", "Neelam", "Neena", "Neerja", "Neeta", "Neha", "Nikita",
    "Nimisha", "Nisha", "Nishita", "Nitya", "Niyati", "Noor", "Ojasvi", "Omisha", "Oviya", "Pallavi",
    "Palak", "Pankhuri", "Pari", "Parineeti", "Parul", "Pavitra", "Payal", "Pihu", "Pooja", "Poorvi",
    "Pragati", "Prajakta", "Pranavi", "Pranjal", "Pranita", "Prarthana", "Pratibha", "Preeti", "Preksha", "Prerna",
    "Priya", "Priyanka", "Purnima", "Purvi", "Rachana", "Radha", "Ragini", "Rajshree", "Raksha", "Rama",
    "Ramya", "Rani", "Rashmi", "Rashi", "Rasika", "Rati", "Reema", "Rekha", "Reshma", "Revati",
    "Rhea", "Richa", "Riddhi", "Ritika", "Ritu", "Riya", "Roshni", "Ruchi", "Rukmini", "Runjhun",
    "Rupali", "Saanvi", "Sadhana", "Saisha", "Sakshi", "Saloni", "Samaira", "Sameera", "Samiksha", "Samriddhi",
    "Samyukta", "Sana", "Sanjana", "Sanjita", "Sanjukta", "Sanya", "Sapna", "Sarika", "Sarita", "Sarla",
    "Sashi", "Seema", "Shalini", "Shanaya", "Shanta", "Sharanya", "Sharmila", "Shashi", "Sheela", "Shikha",
    "Shilpa", "Shipra", "Shivangi", "Shivani", "Shobhna", "Shraddha", "Shreya", "Shriya", "Shrishti", "Shruti",
    "Shubhi", "Shweta", "Simran", "Smita", "Sneha", "Sonia", "Sonika", "Sonali", "Soumya", "Srishti",
    "Suhana", "Sujata", "Sukhmani", "Sukriti", "Sulakshana", "Sumati", "Suman", "Sunanda", "Sunita", "Supriya",
    "Surabhi", "Surbhi", "Sushma", "Suvarna", "Swara", "Swati", "Sweta", "Tanisha", "Tanvi", "Tapasya",
    "Tanya", "Tara", "Tarini", "Tejal", "Trisha", "Tripti", "Tulika", "Tvesa", "Uma", "Upasana",
    "Urmila", "Urvi", "Usha", "Vaidehi", "Vaishali", "Vaishnavi", "Varsha", "Vasudha", "Vasundhara", "Vedika",
    "Veena", "Vibha", "Vidhi", "Vidya", "Vinita", "Vishakha", "Yamika", "Yamini", "Yashasvi", "Yashika",
    "Yogita", "Zara", "Zeenat", "Zoya"
]

def get_deterministic_name(video_filename: str):
    """
    Always return the same girl name for a given video.
    """
    # Example filename: "1.mp4" or "147.mp4"
    base_name = video_filename.split(".")[0]  # "1"
    video_id = int(base_name)

    # Map video_id deterministically to a name
    return INDIAN_GIRL_NAMES[video_id % len(INDIAN_GIRL_NAMES)]

class CreatorVideoView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        page = int(request.query_params.get("page", 1))
        page_size = 6

        # --- List all objects in the 'creators/' folder ---
        video_objects = list(minio_client.list_objects(
            settings.MINIO_BUCKET,
            prefix="creators/",  # ✅ corrected prefix
            recursive=True
        ))

        if not video_objects:
            return Response({"results": []}, status=200)

        # --- Extract filenames ---
        video_files = [obj.object_name for obj in video_objects]

        # --- Shuffle for randomness ---
        random.shuffle(video_files)

        total_videos = len(video_files)
        total_pages = ceil(total_videos / page_size)

        if page < 1 or page > total_pages:
            return Response({"error": "Invalid page"}, status=400)

        start = (page - 1) * page_size
        end = start + page_size
        selected_files = video_files[start:end]

        data = []
        for file_path in selected_files:
            try:
                presigned_url = minio_client.presigned_get_object(
                    settings.MINIO_BUCKET,
                    file_path,
                    expires=timedelta(hours=1)
                )
            except Exception as e:
                print(f"⚠️ Could not generate presigned URL for {file_path}: {e}")
                continue

            video_filename = file_path.split("/")[-1]  # e.g., "139.mp4"

            data.append({
                "video_id": int(video_filename.split(".")[0]),
                "girl_name": get_deterministic_name(video_filename),
                "file_url": presigned_url
            })

        return Response({
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "results": data
        }, status=200)
    
class FollowersListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, user_uuid=None):
        # If user_uuid is provided, get that user's followers, otherwise get current user's followers
        if user_uuid:
            target_user = get_object_or_404(User, uuid=user_uuid)
        else:
            target_user = request.user

        # Get accepted followers
        followers = Follow.objects.filter(
            following=target_user, 
            status="accepted"
        ).select_related('follower')

        results = []
        for follow in followers:
            follower = follow.follower
            
            # Get profile image URL
            profile_image_url = None
            if follower.profile_image:
                try:
                    from datetime import timedelta
                    # from your_app.utils import minio_client  # Add your import
                    profile_image_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        follower.profile_image,
                        expires=timedelta(hours=1),
                    )
                except Exception:
                    profile_image_url = None

            # Check if current user follows this follower
            current_user_follows = Follow.objects.filter(
                follower=request.user, 
                following=follower, 
                status="accepted"
            ).exists()

            results.append({
                "uuid": str(follower.uuid),
                "userName": follower.userName,
                "profile_image": profile_image_url,
                "follow_status": "following" if current_user_follows else "not_following",
                "is_mutual": follow.is_mutual,
                "followed_date": follow.created_at.isoformat()
            })

        return Response({
            "followers": results,
            "count": len(results)
        })

class FollowingListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, user_uuid=None):
        # If user_uuid is provided, get that user's following, otherwise get current user's following
        if user_uuid:
            target_user = get_object_or_404(User, uuid=user_uuid)
        else:
            target_user = request.user

        # Get accepted following
        following = Follow.objects.filter(
            follower=target_user, 
            status="accepted"
        ).select_related('following')

        results = []
        for follow in following:
            following_user = follow.following
            
            # Get profile image URL
            profile_image_url = None
            if following_user.profile_image:
                try:
                    from datetime import timedelta
                    # from your_app.utils import minio_client  # Add your import
                    profile_image_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        following_user.profile_image,
                        expires=timedelta(hours=1),
                    )
                except Exception:
                    profile_image_url = None

            # Check if current user follows this person (if viewing someone else's list)
            current_user_follows = "self"  # Default for current user's own list
            if target_user != request.user:
                current_user_follows = "following" if Follow.objects.filter(
                    follower=request.user, 
                    following=following_user, 
                    status="accepted"
                ).exists() else "not_following"

            results.append({
                "uuid": str(following_user.uuid),
                "userName": following_user.userName,
                "profile_image": profile_image_url,
                "follow_status": current_user_follows,
                "is_mutual": follow.is_mutual,
                "followed_date": follow.created_at.isoformat()
            })

        return Response({
            "following": results,
            "count": len(results)
        })

class PendingFollowRequestsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        # Get pending follow requests received by current user
        pending_requests = Follow.objects.filter(
            following=request.user, 
            status="pending"
        ).select_related('follower')

        results = []
        for follow in pending_requests:
            requester = follow.follower
            
            # Get profile image URL
            profile_image_url = None
            if requester.profile_image:
                try:
                    from datetime import timedelta
                    # from your_app.utils import minio_client  # Add your import
                    profile_image_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        requester.profile_image,
                        expires=timedelta(hours=1),
                    )
                except Exception:
                    profile_image_url = None

            results.append({
                "follow_uuid": str(follow.uuid),
                "requester": {
                    "uuid": str(requester.uuid),
                    "userName": requester.userName,
                    "profile_image": profile_image_url,
                },
                "requested_date": follow.created_at.isoformat()
            })

        return Response({
            "pending_requests": results,
            "count": len(results)
        })

class SentFollowRequestsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        # Get pending follow requests sent by current user
        sent_requests = Follow.objects.filter(
            follower=request.user, 
            status="pending"
        ).select_related('following')

        results = []
        for follow in sent_requests:
            recipient = follow.following
            
            # Get profile image URL
            profile_image_url = None
            if recipient.profile_image:
                try:
                    from datetime import timedelta
                    # from your_app.utils import minio_client  # Add your import
                    profile_image_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        recipient.profile_image,
                        expires=timedelta(hours=1),
                    )
                except Exception:
                    profile_image_url = None

            results.append({
                "follow_uuid": str(follow.uuid),
                "recipient": {
                    "uuid": str(recipient.uuid),
                    "userName": recipient.userName,
                    "profile_image": profile_image_url,
                },
                "sent_date": follow.created_at.isoformat()
            })

        return Response({
            "sent_requests": results,
            "count": len(results)
        })

class SavedPostView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, user_uuid):
        """
        Get all saved posts for a user
        """
        user = get_object_or_404(User, uuid=user_uuid)
        
        # Check if requesting user is the same as the profile user
        if request.user.uuid != user.uuid:
            return Response(
                {"error": "You can only view your own saved posts"}, 
                status=status.HTTP_403_FORBIDDEN
            )

        saved_posts = SavedPost.objects.filter(user=user).order_by("-created_at")
        
        data = []
        for saved_post in saved_posts:
            post = saved_post.post
            media_list = []
            
            for media in post.media.all():
                try:
                    presigned_url = minio_client.presigned_get_object(
                        settings.MINIO_BUCKET,
                        media.file_path,
                        expires=timedelta(hours=1)
                    )
                except Exception:
                    presigned_url = f"{settings.MINIO_URL}/{settings.MINIO_BUCKET}/{media.file_path}"

                media_list.append({
                    "uuid": str(media.uuid),
                    "media_type": media.media_type,
                    "file_url": presigned_url,
                    "created_at": media.created_at,
                })

            # Likes info
            likes_count = post.likes.count()
            user_liked = post.likes.filter(user=request.user).exists()

            data.append({
                "saved_uuid": str(saved_post.uuid),
                "saved_at": saved_post.created_at,
                "post": {
                    "uuid": str(post.uuid),
                    "caption": post.caption,
                    "created_at": post.created_at,
                    "user": {
                        "uuid": str(post.user.uuid),
                        "username": post.user.userName,
                    },
                    "media": media_list,
                    "likes": {
                        "count": likes_count,
                        "liked_by_me": user_liked
                    }
                }
            })

        return Response(data, status=status.HTTP_200_OK)

    def post(self, request, user_uuid):
        """
        Save/Unsave a post (toggle functionality)
        """
        user = get_object_or_404(User, uuid=user_uuid)
        
        # Check if requesting user is the same as the profile user
        if request.user.uuid != user.uuid:
            return Response(
                {"error": "You can only save posts to your own profile"}, 
                status=status.HTTP_403_FORBIDDEN
            )

        post_uuid = request.data.get("post_uuid")
        if not post_uuid:
            return Response(
                {"error": "post_uuid is required"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        post = get_object_or_404(Post, uuid=post_uuid)
        
        # Check if post is already saved
        saved_post = SavedPost.objects.filter(user=user, post=post).first()
        
        if saved_post:
            # Unsave the post
            saved_post.delete()
            return Response(
                {
                    "message": "Post unsaved successfully",
                    "saved": False,
                    "post_uuid": str(post.uuid)
                }, 
                status=status.HTTP_200_OK
            )
        else:
            # Save the post
            saved_post = SavedPost.objects.create(user=user, post=post)
            return Response(
                {
                    "message": "Post saved successfully",
                    "saved": True,
                    "post_uuid": str(post.uuid),
                    "saved_uuid": str(saved_post.uuid)
                }, 
                status=status.HTTP_201_CREATED
            )

    def delete(self, request, user_uuid, post_uuid):
        """
        Delete a saved post by post UUID
        """
        user = get_object_or_404(User, uuid=user_uuid)
        
        # Check if requesting user is the same as the profile user
        if request.user.uuid != user.uuid:
            return Response(
                {"error": "You can only manage your own saved posts"}, 
                status=status.HTTP_403_FORBIDDEN
            )

        # Get the post first
        post = get_object_or_404(Post, uuid=post_uuid)
        
        # Find the saved post entry
        saved_post = get_object_or_404(SavedPost, user=user, post=post)
        saved_post.delete()
        
        return Response(
            {"message": "Saved post removed successfully"}, 
            status=status.HTTP_204_NO_CONTENT
        )

class PresignedChatFileUploadView(APIView):
    """
    Generate presigned URL for chat file upload (Step 1)
    """
    permission_classes = [permissions.IsAuthenticated]
    
    def post(self, request):
        try:
            room_uuid = request.data.get('room_uuid')
            content_type = request.data.get('content_type')
            file_name = request.data.get('file_name', 'file')
            message_content = request.data.get('content', '')
            reply_to_uuid = request.data.get('reply_to')
            
            if not room_uuid or not content_type:
                return Response({
                    "error": "room_uuid and content_type are required"
                }, status=status.HTTP_400_BAD_REQUEST)
            
            # Get room and check permissions
            room = get_object_or_404(ChatRoom, uuid=room_uuid)
            if request.user not in room.participants.all():
                return Response({
                    "error": "You are not a participant in this room"
                }, status=status.HTTP_403_FORBIDDEN)
            
            # Auto-detect extension from content_type
            ext = mimetypes.guess_extension(content_type)
            if not ext:
                return Response({
                    "error": "Unsupported content_type"
                }, status=status.HTTP_400_BAD_REQUEST)
            
            ext = ext.lstrip(".")  # remove dot
            
            # Determine message type
            if content_type.startswith('image/'):
                message_type = 'image'
            elif content_type.startswith('video/'):
                message_type = 'video'
            elif content_type.startswith('audio/'):
                message_type = 'audio'
            else:
                message_type = 'file'
            
            # Get reply_to message if specified
            reply_to_message = None
            if reply_to_uuid:
                try:
                    reply_to_message = ChatMessage.objects.get(uuid=reply_to_uuid)
                except ChatMessage.DoesNotExist:
                    pass
            
            # Create placeholder message
            message = ChatMessage.objects.create(
                room=room,
                sender=request.user,
                content=message_content,
                message_type=message_type,
                file_name=file_name,
                reply_to=reply_to_message,
                status='sent'
            )
            
            # Generate MinIO object name
            object_name = f"chat_files/{request.user.uuid}/{room_uuid}/{message.uuid}.{ext}"
            
            # Generate presigned upload URL
            upload_url = minio_client.presigned_put_object(
                settings.MINIO_BUCKET,
                object_name,
                expires=timedelta(minutes=10),
            )
            
            # Store object name in message
            message.file_path = object_name
            message.save(update_fields=["file_path"])
            
            return Response({
                "message_uuid": str(message.uuid),
                "upload_url": upload_url,
                "object_name": object_name,
                "file_url": f"{settings.MINIO_URL}/{settings.MINIO_BUCKET}/{object_name}",
                "message_type": message_type
            }, status=status.HTTP_201_CREATED)
            
        except Exception as e:
            return Response({
                "error": f"An error occurred: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class CompleteChatFileUploadView(APIView):
    """
    Complete chat file upload after client uploads to MinIO (Step 2)
    """
    permission_classes = [permissions.IsAuthenticated]
    
    def patch(self, request, message_uuid):
        try:
            file_size = request.data.get('file_size')
            
            # Get the message
            message = get_object_or_404(ChatMessage, uuid=message_uuid, sender=request.user)
            
            # Update file size if provided
            if file_size:
                message.file_size = file_size
                message.save(update_fields=["file_size"])
            
            # Send real-time notification
            self.send_realtime_message(message, message.room)
            
            serializer = ChatMessageSerializer(message, context={"request": request})
            return Response({
                "success": True,
                "message": "File upload completed",
                "data": serializer.data
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            return Response({
                "error": f"An error occurred: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def send_realtime_message(self, message, room):
        """Send message to WebSocket consumers"""
        channel_layer = get_channel_layer()
        serialized_message = ChatMessageSerializer(message, context={"request": None}).data
        
        async_to_sync(channel_layer.group_send)(
            f"chat_{room.uuid}",
            {
                "type": "chat_message",
                "data": serialized_message
            }
        )
        
        # Use the notification service
        ChatNotificationService.send_message_notification(message, room)

class PresignedChatFileAccessView(APIView):
    """
    Get presigned URL for accessing chat files
    """
    permission_classes = [permissions.IsAuthenticated]
    
    def get(self, request, message_uuid):
        try:
            message = get_object_or_404(ChatMessage, uuid=message_uuid)
            
            # Check if user is participant in the room
            if request.user not in message.room.participants.all():
                return Response({
                    "error": "You are not a participant in this room"
                }, status=status.HTTP_403_FORBIDDEN)
            
            if not message.file_path:
                return Response({
                    "error": "No file attached to this message"
                }, status=status.HTTP_404_NOT_FOUND)
            
            # Generate presigned GET URL
            file_url = minio_client.presigned_get_object(
                settings.MINIO_BUCKET,
                message.file_path,
                expires=timedelta(hours=1),
            )
            
            return Response({
                "message_uuid": str(message.uuid),
                "file_url": file_url,
                "file_name": message.file_name,
                "file_size": message.file_size,
                "message_type": message.message_type,
                "content_type": self.get_content_type(message.file_path)
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            return Response({
                "error": f"An error occurred: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def get_content_type(self, file_path):
        """Get content type from file extension"""
        return mimetypes.guess_type(file_path)[0] or 'application/octet-stream'
