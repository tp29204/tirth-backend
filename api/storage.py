# api/storage.py
from minio import Minio
from django.conf import settings

# MinIO client setup
minio_client = Minio(
    settings.MINIO_ENDPOINT,
    access_key=settings.MINIO_ACCESS_KEY,
    secret_key=settings.MINIO_SECRET_KEY,
    secure=settings.MINIO_USE_HTTPS,
)

def upload_to_minio(bucket_name, object_name, file_obj, content_type="application/octet-stream"):
    """
    Uploads a file-like object to MinIO.
    Returns the object path only, not full URL.
    """
    from minio import Minio
    from django.conf import settings

    minio_client = Minio(
        settings.MINIO_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY,
        secret_key=settings.MINIO_SECRET_KEY,
        secure=False
    )

    if not minio_client.bucket_exists(bucket_name):
        minio_client.make_bucket(bucket_name)

    file_obj.seek(0)  # ensure pointer at start
    minio_client.put_object(
        bucket_name=bucket_name,
        object_name=object_name,
        data=file_obj,
        length=file_obj.getbuffer().nbytes,
        content_type=content_type
    )

    # Return **only path inside bucket**
    return f"{bucket_name}/{object_name}"

