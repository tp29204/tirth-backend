# myproject/asgi.py
import os
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from django.core.asgi import get_asgi_application
import api.routing  # your websocket routes

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "myproject.settings")

django_asgi_app = get_asgi_application()

application = ProtocolTypeRouter({
    "http": django_asgi_app,  # HTTP requests go to Django
    "websocket": AuthMiddlewareStack(  # WebSocket requests
        URLRouter(
            api.routing.websocket_urlpatterns  # define this in api/routing.py
        )
    ),
})
