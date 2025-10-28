from django.urls import re_path
from api.consumers import PostConsumer, UserConsumer, ChatConsumer

websocket_urlpatterns = [
    re_path(r"ws/post/(?P<post_uuid>[0-9a-f-]+)/$", PostConsumer.as_asgi()),
    re_path(r"ws/user/(?P<user_uuid>[0-9a-f-]+)/$", UserConsumer.as_asgi()),
    re_path(r"ws/chat/(?P<room_uuid>[0-9a-f-]+)/$", ChatConsumer.as_asgi()),
]
