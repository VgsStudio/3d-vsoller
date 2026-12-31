import os
import re
import uuid

import boto3

_s3 = boto3.client("s3")
_BUCKET = os.environ["MEDIA_BUCKET"]

_SAFE_NAME = re.compile(r"[^a-zA-Z0-9_.-]+")
# media/ is served on the site's own address, so nothing a browser would run as a page may be stored there
_SAFE_TYPE = re.compile(r"image/(jpeg|png|webp|gif)|model/[a-z0-9.+-]+|application/(octet-stream|sla|vnd\.ms-pki\.stl)|text/(plain|x-gcode)")


class Invalid(Exception):
    pass

_KIND_PREFIX = {
    "photo": "photos",
    "stl": "stl",
    "gcode": "gcode",
    "bed": "bed",
    "render": "renders",
    "preview": "preview",
    "thumb": "thumb",
}


def presigned_upload(print_id: str, kind: str, filename: str, content_type: str):
    if not _SAFE_TYPE.fullmatch(str(content_type)):
        raise Invalid("contentType must be an image, a 3D model, text/plain or application/octet-stream")
    prefix = _KIND_PREFIX.get(kind, "misc")
    safe_name = _SAFE_NAME.sub("-", str(filename)) or "file"
    owner = _SAFE_NAME.sub("-", str(print_id)).strip(".") or "x"
    key = f"media/{owner}/{prefix}/{uuid.uuid4().hex[:8]}-{safe_name}"

    url = _s3.generate_presigned_url(
        ClientMethod="put_object",
        Params={"Bucket": _BUCKET, "Key": key, "ContentType": content_type},
        ExpiresIn=300,
    )
    return {"uploadUrl": url, "key": key}
