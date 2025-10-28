import base64
import uuid
from django.core.files.base import ContentFile

def save_base64_to_minio(user_uuid, base64_string, ext="png"):
    """
    Decode base64 string and save to MinIO in structured path.
    Returns: file path saved in MinIO (to store in DB).
    """
    if ";base64," in base64_string:
        base64_string = base64_string.split(";base64,")[1]

    file_data = base64.b64decode(base64_string)
    filename = f"users/{user_uuid}/profile_image/{uuid.uuid4()}.{ext}"
    file = ContentFile(file_data, name=filename)
    return file
