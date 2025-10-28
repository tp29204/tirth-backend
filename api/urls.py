from django.urls import path
from .views import (
    # Auth & Registration
    RegisterUserView,
    RegisterCreatorView,
    SendOtpAPIView,
    VerifyOtpAPIView,
    
    # User Management
    UserDetailView,
    UserListWithFollowFilterView,
    UserProfileView,
    # UserProfileUpdateView,
    UserSearchView,
    
    # Posts
    UserPostView,
    PresignedPostMediaUploadView,
    
    # Stories
    UserStoryView,
    PresignedStoryUploadView,
    FollowersStoryView,
    
    # Coins
    CoinHistoryView,
    CurrentBalanceView,
    CoinPackagesView,
    
    # Profile Picture
    PresignedUploadView,
    UpdateProfilePictureView,
    PresignedProfileImageView,
    
    # Comments & Likes
    CommentListCreateView,
    LikeToggleView,
    PostLikeListView,
    
    # Follow System
    FollowToggleView,
    FollowRespondView,
    FollowersListView,
    FollowingListView,
    PendingFollowRequestsView,
    SentFollowRequestsView,
    
    # Notifications
    NotificationListView,
    NotificationUnreadCountView,
    NotificationMarkReadView,
    NotificationMarkAllReadView,
    
    # Feed
    FeedView,
    
    # Chat System
    ChatRoomCreateView,
    ChatRoomListView,
    ChatMessageListCreateView,
    ChatRoomExistenceCheckView,
    PresignedChatFileUploadView,
    CompleteChatFileUploadView,
    PresignedChatFileAccessView,
    MessageReactionView,
    MarkMessageReadView,
    
    # Saved Posts
    SavedPostView,
    
    # Creator Videos
    CreatorVideoView,
    
    # Test
    test
)

urlpatterns = [
    # Test endpoint
    path('test/', test, name='test'),
    
    # 🔹 Auth & Registration
    path('register/user/', RegisterUserView.as_view(), name='register_user'),
    path('register/creator/', RegisterCreatorView.as_view(), name='register_creator'),
    
    # 🔹 OTP
    path('send-otp/', SendOtpAPIView.as_view(), name='send-otp'),
    path('verify-otp/', VerifyOtpAPIView.as_view(), name='verify-otp'),
    
    # 🔹 User Management
    path('user/<uuid:uuid>/', UserDetailView.as_view(), name='user-detail'),
    path('users/', UserListWithFollowFilterView.as_view(), name='user-list-filter'),
    path('user/profile/<uuid:uuid>/', UserProfileView.as_view(), name='user-profile'),
    # path('user/profile/<uuid:uuid>/update/', UserProfileUpdateView.as_view(), name='user-profile-update'),
    path('users/search/', UserSearchView.as_view(), name='user-search'),
    
    # 🔹 Posts
    path('post/<uuid:user_uuid>/', UserPostView.as_view(), name='user-posts'),
    path('post/<uuid:post_uuid>/presigned-upload/', PresignedPostMediaUploadView.as_view(), name='presigned-post-media'),
    path('users/<uuid:user_uuid>/posts/<uuid:post_uuid>/', UserPostView.as_view(), name='delete-post'),
    
    # 🔹 Stories
    path('story/<uuid:user_uuid>/', UserStoryView.as_view(), name='user-stories'),
    path('story/presigned-upload/', PresignedStoryUploadView.as_view(), name='presigned-story-upload'),
    path('story/<uuid:user_uuid>/<uuid:story_uuid>/', UserStoryView.as_view(), name='delete-story'),
    path('story/followers/', FollowersStoryView.as_view(), name='followers-stories'),
    
    # 🔹 Coins
    path('coins/', CoinPackagesView.as_view(), name='coin-packages'),
    path('current_balance/', CurrentBalanceView.as_view(), name='current-balance'),
    path('coinhistory/', CoinHistoryView.as_view(), name='coin-history'),
    
    # 🔹 Profile Picture
    path('user/presigned-upload/', PresignedUploadView.as_view(), name='presigned-upload'),
    path('user/<uuid:uuid>/update-profile-pic/', UpdateProfilePictureView.as_view(), name='update-profile-pic'),
    path('user/<uuid:uuid>/profile-image/', PresignedProfileImageView.as_view(), name='presigned-profile-image'),
    
    # 🔹 Comments
    path('post/<uuid:post_uuid>/comments/', CommentListCreateView.as_view(), name='comments'),
    
    # 🔹 Likes
    path('post/like/<uuid:post_uuid>/', LikeToggleView.as_view(), name='like-toggle'),
    path('post/likes/<uuid:post_uuid>/', PostLikeListView.as_view(), name='post-likes'),
    
    # 🔹 Follow System
    path('follow/<uuid:user_uuid>/', FollowToggleView.as_view(), name='follow'),
    path('follow/respond/<uuid:follow_uuid>/', FollowRespondView.as_view(), name='follow-respond'),
    path('followers/', FollowersListView.as_view(), name='followers-list'),
    path('followers/<uuid:user_uuid>/', FollowersListView.as_view(), name='user-followers-list'),
    path('following/', FollowingListView.as_view(), name='following-list'),
    path('following/<uuid:user_uuid>/', FollowingListView.as_view(), name='user-following-list'),
    path('follow/requests/pending/', PendingFollowRequestsView.as_view(), name='pending-requests'),
    path('follow/requests/sent/', SentFollowRequestsView.as_view(), name='sent-requests'),
    
    # 🔹 Notifications
    path('notifications/', NotificationListView.as_view(), name='notifications'),
    path('notifications/unread-count/', NotificationUnreadCountView.as_view(), name='notifications-unread-count'),
    path('notifications/<uuid:notification_uuid>/read/', NotificationMarkReadView.as_view(), name='notification-read'),
    path('notifications/mark-all-read/', NotificationMarkAllReadView.as_view(), name='notifications-mark-all-read'),
    
    # 🔹 Feed
    path('feed/', FeedView.as_view(), name='feed'),
    
    # 🔹 Chat System - Basic
    path('chat/create/', ChatRoomCreateView.as_view(), name='chat-create'),
    path('chat/rooms/', ChatRoomListView.as_view(), name='chat-rooms'),
    path('chat/rooms/<uuid:room_uuid>/messages/', ChatMessageListCreateView.as_view(), name='chat-messages'),
    path('check-chatroom/<str:user_uuid>/', ChatRoomExistenceCheckView.as_view(), name='check-chatroom'),
    
    # 🔹 Chat System - File Upload & Advanced Features
    path('chat/upload/presigned/', PresignedChatFileUploadView.as_view(), name='chat-file-presigned-upload'),
    path('chat/upload/complete/<str:message_uuid>/', CompleteChatFileUploadView.as_view(), name='chat-file-complete-upload'),
    path('chat/file/<str:message_uuid>/', PresignedChatFileAccessView.as_view(), name='chat-file-access'),
    path('chat/messages/<str:message_uuid>/reaction/', MessageReactionView.as_view(), name='message-reaction'),
    path('chat/messages/mark-read/', MarkMessageReadView.as_view(), name='mark-messages-read'),
    
    # 🔹 Saved Posts
    path('users/<uuid:user_uuid>/saved-posts/', SavedPostView.as_view(), name='saved-posts'),
    path('users/<uuid:user_uuid>/saved-posts/<uuid:post_uuid>/', SavedPostView.as_view(), name='saved-posts-delete'),
    
    # 🔹 Creator Videos
    path('creators/videos/', CreatorVideoView.as_view(), name='creators-videos'),
]