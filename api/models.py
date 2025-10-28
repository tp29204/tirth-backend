import uuid
from django.db import models
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.conf import settings



# --------------------
# USER MANAGER
# --------------------
class UserManager(BaseUserManager):
    def create_user(self, email, password=None, role='user', **extra_fields):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email)
        user = self.model(email=email, role=role, **extra_fields)
        if password:
            user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(email, password, role='admin', **extra_fields)


def profile_image_upload_path(instance, filename):
    return f"api/assets/profile_image/{instance.uuid}_{filename}"


# --------------------
# USER MODEL
# --------------------
# class User(AbstractBaseUser, PermissionsMixin):
#     ROLE_CHOICES = [
#         ('user', 'User'),
#         ('creator', 'Creator'),
#         ('admin', 'Admin'),
#     ]
#     GENDER_CHOICES = [
#         ('male', 'Male'),
#         ('female', 'Female'),
#         ('other', 'Other'),
#     ]

#     uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
#     userName = models.CharField(max_length=255)
#     email = models.EmailField(unique=True)
#     mobileNo = models.CharField(max_length=20, unique=True)
#     country = models.CharField(max_length=100)
#     role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='user')

#     # Instead of ImageField, just store MinIO file path / URL
#     profile_image = models.CharField(max_length=500, null=True, blank=True)

#     referenceCode = models.CharField(max_length=50, blank=True, null=True)
#     gender = models.CharField(max_length=10, choices=GENDER_CHOICES, blank=True, null=True)

#     is_active = models.BooleanField(default=True)
#     is_staff = models.BooleanField(default=False)

#     objects = UserManager()

#     USERNAME_FIELD = 'email'
#     REQUIRED_FIELDS = ['userName', 'mobileNo', 'country']

#     def _str_(self):
#         return f"{self.userName} ({self.role})"

class User(AbstractBaseUser, PermissionsMixin):
    ROLE_CHOICES = [
        ('user', 'User'),
        ('creator', 'Creator'),
        ('admin', 'Admin'),
    ]
    GENDER_CHOICES = [
        ('male', 'Male'),
        ('female', 'Female'),
        ('other', 'Other'),
    ]

    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    userName = models.CharField(max_length=255)
    email = models.EmailField(unique=True)
    mobileNo = models.CharField(max_length=20, unique=True)
    country = models.CharField(max_length=100)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='user')
    
    # New bio field
    bio = models.TextField(max_length=500, blank=True, null=True)
    
    profile_image = models.CharField(max_length=500, null=True, blank=True)
    referenceCode = models.CharField(max_length=50, blank=True, null=True)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, blank=True, null=True)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['userName', 'mobileNo', 'country']

    def _str_(self):
        return f"{self.userName} ({self.role})"


# --------------------
# POST MODEL
# --------------------
class Post(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "api.User",
        to_field="uuid",
        db_column="user_uuid",
        on_delete=models.CASCADE,
        related_name="posts"
    )
    caption = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def _str_(self):
        caption_preview = (self.caption[:20] + "...") if self.caption else ""
        return f"Post by {self.user.userName} - {caption_preview}"


# --------------------
# POST MEDIA MODEL (Photos & Videos)
# --------------------
class PostMedia(models.Model):
    MEDIA_TYPE_CHOICES = [
        ("photo", "Photo"),
        ("video", "Video"),
    ]

    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    post = models.ForeignKey(
        "api.Post",
        on_delete=models.CASCADE,
        related_name="media"
    )
    media_type = models.CharField(max_length=10, choices=MEDIA_TYPE_CHOICES)
    file_path = models.TextField(null=True, blank=True)  # permanent MinIO URL (not base64, not presigned)
    created_at = models.DateTimeField(auto_now_add=True)

    def _str_(self):
        return f"{self.media_type} for post {self.post.uuid}"    

# --------------------
# COMMENT MODEL
# --------------------
class Comment(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    post = models.ForeignKey(
        Post,
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="comments"
    )
    user = models.ForeignKey(
        User,
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="comments"
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def _str_(self):
        return f"Comment by {self.user.userName} on {self.post.caption[:20]}"


# --------------------
# LIKE MODEL
# --------------------
class Like(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    post = models.ForeignKey(
        Post,
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="likes"
    )
    user = models.ForeignKey(
        User,
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="likes"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["post", "user"], name="unique_like_per_user_post")
        ]

    def _str_(self):
        return f"Like by {self.user.userName} on {self.post.caption[:20]}"
    


# --------------------
# FOLLOW MODEL
# --------------------

class Follow(models.Model):
    STATUS_CHOICES = (
        ("pending", "Pending"),
        ("accepted", "Accepted"),
        ("rejected", "Rejected"),
    )

    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    follower = models.ForeignKey(
        "api.User",
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="following"
    )
    following = models.ForeignKey(
        "api.User",
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="followers"
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    is_mutual = models.BooleanField(default=False)  # New field to track mutual follows
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("follower", "following")

    def _str_(self):
        return f"{self.follower.userName} → {self.following.userName} ({self.status})"



# --------------------
# STORY MODEL
# --------------------
class Story(models.Model):
    MEDIA_TYPE_CHOICES = [
        ("photo", "Photo"),
        ("video", "Video"),
    ]

    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "api.User",
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="stories"
    )
    media_type = models.CharField(max_length=10, choices=MEDIA_TYPE_CHOICES)
    file_path = models.TextField(null=True, blank=True)  # stored file path (MinIO/S3/CDN)
    caption = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()  # auto set = created_at + 24h
    is_active = models.BooleanField(default=True)

    def _str_(self):
        return f"Story by {self.user.userName} ({self.media_type})"


# --------------------
# STORY VIEW MODEL
# --------------------
class StoryView(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    story = models.ForeignKey(
        Story,
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="views"
    )
    viewer = models.ForeignKey(
        User,
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="story_views"
    )
    viewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("story", "viewer")  # one view per user

    def _str_(self):
        return f"{self.viewer.userName} viewed story {self.story.uuid}"



class Notification(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="actor_notifications")
    verb = models.CharField(max_length=255)
    notification_type = models.CharField(default="general", max_length=50)
    target_uuid = models.UUIDField(null=True, blank=True)  # 🔹 reference to follow/post/etc
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    

    class Meta:
        ordering = ["-created_at"]


# --------------------
# CHAT ROOM MODEL
# --------------------
class ChatRoom(models.Model):
    """
    Represents a chat room between two users.
    (For now we only support 1-to-1 chats. Later you can extend for group chats.)
    """
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    participants = models.ManyToManyField("api.User", related_name="chat_rooms")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Chat Room"
        verbose_name_plural = "Chat Rooms"

    def _str_(self):
        users = ", ".join([u.userName for u in self.participants.all()])
        return f"ChatRoom ({users})"


# --------------------
# CHAT MESSAGE MODEL (Updated with MinIO)
# --------------------
class ChatMessage(models.Model):
    """
    Messages exchanged in a chat room with Instagram-like features and MinIO storage.
    """
    MESSAGE_TYPES = [
        ('text', 'Text'),
        ('image', 'Image'),
        ('video', 'Video'),
        ('audio', 'Audio'),
        ('file', 'File'),
    ]
    
    MESSAGE_STATUS = [
        ('sent', 'Sent'),
        ('delivered', 'Delivered'),
        ('read', 'Read'),
    ]

    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room = models.ForeignKey(
        ChatRoom,
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="messages"
    )
    sender = models.ForeignKey(
        "api.User",
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="sent_messages"
    )
    content = models.TextField(blank=True, null=True)  # text message
    message_type = models.CharField(max_length=10, choices=MESSAGE_TYPES, default='text')
    file_path = models.TextField(blank=True, null=True)  # MinIO object name (not full URL)
    file_name = models.CharField(max_length=255, blank=True, null=True)  # original filename
    file_size = models.BigIntegerField(blank=True, null=True)  # file size in bytes
    created_at = models.DateTimeField(auto_now_add=True)
    
    # Message status tracking
    status = models.CharField(max_length=10, choices=MESSAGE_STATUS, default='sent')
    delivered_at = models.DateTimeField(blank=True, null=True)
    read_at = models.DateTimeField(blank=True, null=True)
    read_by = models.ManyToManyField("api.User", blank=True, related_name="read_messages")
    
    # Reply functionality
    reply_to = models.ForeignKey(
        'self', 
        on_delete=models.CASCADE, 
        blank=True, 
        null=True, 
        related_name='replies'
    )

    class Meta:
        ordering = ["created_at"]

    def _str_(self):
        return f"Message from {self.sender.userName} in {self.room.uuid}"


# --------------------
# MESSAGE REACTIONS MODEL (Same as before)
# --------------------
class MessageReaction(models.Model):
    """
    Reactions on chat messages (like Instagram reactions)
    """
    REACTION_TYPES = [
        ('❤', 'Heart'),
        ('😂', 'Laugh'),
        ('😮', 'Wow'),
        ('😢', 'Sad'),
        ('😡', 'Angry'),
        ('👍', 'Like'),
        ('👎', 'Dislike'),
    ]

    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(
        ChatMessage,
        on_delete=models.CASCADE,
        related_name="reactions"
    )
    user = models.ForeignKey(
        "api.User",
        to_field="uuid",
        on_delete=models.CASCADE,
        related_name="message_reactions"
    )
    reaction = models.CharField(max_length=10, choices=REACTION_TYPES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('message', 'user')

    def _str_(self):
        return f"{self.user.userName} reacted {self.reaction} to message {self.message.uuid}"


# --------------------
# SAVED POST MODEL
# --------------------
class SavedPost(models.Model):
    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "api.User",
        to_field="uuid",
        db_column="user_uuid",
        on_delete=models.CASCADE,
        related_name="saved_posts"
    )
    post = models.ForeignKey(
        "api.Post",
        to_field="uuid",
        db_column="post_uuid",
        on_delete=models.CASCADE,
        related_name="saved_by"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'post')  # Prevent duplicate saves

    def _str_(self):
        return f"{self.user.userName} saved {self.post.uuid}"