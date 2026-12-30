"""Private print queue. A cloud session creates a job (gcode + model), the Raspberry pulls it, publishes a photo of
the bed, and only prints after Vitor signs that photo on his phone (approvals below). Every /jobs route needs the admin key,
which Claude also has, so that key can never approve anything. The Raspberry checks the signature itself; files live
under jobs/ in the media bucket, which CloudFront does not serve (it only routes media/*)."""
import hmac
import os
import re
import time
import uuid

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

from . import store

_s3 = boto3.client("s3")
_BUCKET = os.environ["MEDIA_BUCKET"]

PHOTO_MAX_AGE = 30 * 60  # a confirmation is only accepted for a photo this fresh
LIGHT_MAX_AGE = 3 * 60
CONFIRM_MAX_AGE = 10 * 60  # a Pi that was offline must not start an old confirmation hours later

# status -> statuses it can move to
FLOW = {
    "uploading": {"ready", "cancelled", "failed"},
    "ready": {"awaiting_confirmation", "cancelled", "failed"},
    # back to ready = take a new photo; heat_requested = hot nozzle to load the filament before printing
    "awaiting_confirmation": {"confirmed", "heat_requested", "ready", "cancelled", "failed"},
    "heat_requested": {"heating", "ready", "cancelled", "failed"},
    "heating": {"heated", "ready", "cancelled", "failed"},
    "heated": {"confirmed", "ready", "cancelled", "failed"},
    "confirmed": {"starting", "ready", "cancelled", "failed"},
    "starting": {"started", "failed"},
    "started": set(),
    "failed": set(),
    "cancelled": set(),
}
FIELDS = {"error", "printId", "syncedAt", "nonce"}
SIGNED = {"confirmed", "heat_requested"}  # only through approve()
ACTIONS = {"imprimir": "confirmed", "aquecer": "heat_requested", "mesa": "ready"}  # "mesa:110" = move the bed to Y=110
SHOWN = ("id", "status", "title", "description", "material", "color", "filamentGrams", "estimatedSeconds", "error",
         "gcodeMd5", "bedKey", "photoAt", "nonce")
_NAME = re.compile(r"[^A-Za-z0-9_.-]+")
_MD5 = re.compile(r"^[0-9a-f]{32}$")


class Invalid(Exception):
    pass


def _get(job_id):
    item = store.get_print(job_id) if job_id.startswith("job-") else None
    if not item:
        raise KeyError(job_id)
    return item


def _put_url(key, content_type):
    params = {"Bucket": _BUCKET, "Key": key, "ContentType": content_type}
    return _s3.generate_presigned_url("put_object", Params=params, ExpiresIn=900)


def _get_url(key):
    return _s3.generate_presigned_url("get_object", Params={"Bucket": _BUCKET, "Key": key}, ExpiresIn=3600)


def create(data):
    gcode, model = (_NAME.sub("_", os.path.basename(str(data.get(k) or ""))) for k in ("gcodeName", "modelName"))
    if not data.get("title") or not gcode.lower().endswith(".gcode") or not model.lower().endswith((".stl", ".3mf")):
        raise Invalid("title, gcodeName (.gcode) and modelName (.stl/.3mf) are required")
    if not all(_MD5.match(str(data.get(k) or "")) for k in ("gcodeMd5", "modelMd5")):
        raise Invalid("gcodeMd5 and modelMd5 are required")
    job_id = f"job-{uuid.uuid4().hex[:8]}"
    now = int(time.time())
    item = {
        "id": job_id, "approvalToken": uuid.uuid4().hex, "category": "job", "hidden": True, "status": "uploading", "createdAt": now, "updatedAt": now,
        "title": str(data["title"]), "description": str(data.get("description") or ""),
        "material": str(data.get("material") or ""), "color": str(data.get("color") or ""),
        "filamentId": str(data.get("filamentId") or ""), "folder": str(data.get("folder") or ""),
        "gcodeName": gcode, "modelName": model, "gcodeMd5": data["gcodeMd5"], "modelMd5": data["modelMd5"],
        "gcodeKey": f"jobs/{job_id}/{gcode}.gz", "modelKey": f"jobs/{job_id}/{model}.gz",
        "estimatedSeconds": int(data.get("estimatedSeconds") or 0),
        "filamentGrams": store._to_decimal(float(data.get("filamentGrams") or 0)),
    }
    store._table.put_item(Item=item)
    return {**item, "gcodeUploadUrl": _put_url(item["gcodeKey"], "application/gzip"),
            "modelUploadUrl": _put_url(item["modelKey"], "application/gzip")}


def view(item):
    out = dict(item)
    for field, url in (("gcodeKey", "gcodeUrl"), ("modelKey", "modelUrl"), ("bedKey", "bedPhotoUrl")):
        if item.get(field):
            out[url] = _get_url(item[field])
    return out


def get(job_id):
    return view(_get(job_id))


def list_jobs(active_only=False):
    jobs, kwargs = [], {"FilterExpression": Attr("category").eq("job")}
    while True:
        page = store._table.scan(**kwargs)
        jobs += page.get("Items", [])
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    if active_only:
        jobs = [j for j in jobs if FLOW.get(j["status"])]
    return sorted(jobs, key=lambda j: int(j["createdAt"]))


def bed_upload(job_id):
    _get(job_id)
    key = f"jobs/{job_id}/mesa-{uuid.uuid4().hex[:8]}.jpg"
    return {"key": key, "uploadUrl": _put_url(key, "image/jpeg")}


def update(job_id, data, approval=None):
    item, now = _get(job_id), int(time.time())
    current, target = item["status"], data.get("status")
    changes = {k: store._to_decimal(v) for k, v in data.items() if k in FIELDS}
    if target:
        if target not in FLOW.get(current, set()):
            raise Invalid(f"cannot go from {current} to {target}")
        if target in SIGNED and not approval:
            raise Invalid("only Vitor can approve this, on the approval page")
        changes["approval"] = approval  # any other move drops the previous one
        changes["status"] = target
        if target == "awaiting_confirmation":
            key = str(data.get("bedKey") or "")
            if not key.startswith(f"jobs/{job_id}/mesa-"):
                raise Invalid("bedKey is required")
            changes.update(bedKey=key, photoAt=now)
        elif target == "confirmed":
            # the caller names the photo that was looked at, so a newer or older one is never confirmed by accident
            if data.get("bedKey") != item.get("bedKey"):
                raise Invalid("bedKey does not match the latest photo")
            if now - int(item.get("photoAt") or 0) > PHOTO_MAX_AGE:
                raise Invalid("photo is too old, ask for a new one")
            changes["confirmedAt"] = now
        elif target == "heat_requested":
            changes["heatRequestedAt"] = now
        elif target == "heating" and now - int(item.get("heatRequestedAt") or 0) > CONFIRM_MAX_AGE:
            raise Invalid("heat request expired")
        elif target == "starting" and now - int(item.get("confirmedAt") or 0) > CONFIRM_MAX_AGE:
            raise Invalid("confirmation expired")
    if not changes:
        return view(item)
    changes["updatedAt"] = now
    names = {f"#{k}": k for k in changes}
    try:
        store._table.update_item(
            Key={"id": job_id},
            UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in changes),
            ConditionExpression="#status = :was",  # two writers never both win the same transition
            ExpressionAttributeNames={**names, "#status": "status"},
            ExpressionAttributeValues={**{f":{k}": v for k, v in changes.items()}, ":was": current},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise Invalid("job changed meanwhile, read it again") from exc
        raise
    if target == "started" and data.get("printId") and item.get("filamentId"):
        store.update_print(str(data["printId"]), {"filamentId": item["filamentId"]})  # so the stock knows which spool
    return view(_get(job_id))


def approval_view(job_id, token):
    """What the approval page shows. The link's token lets someone look at one job, not approve it."""
    item = _get(job_id)
    if not hmac.compare_digest(str(item.get("approvalToken") or "-"), str(token or "")):
        raise KeyError(job_id)
    return {k: v for k, v in view(item).items() if k in SHOWN or k == "bedPhotoUrl"}


def approve(job_id, token, body):
    """Passes the signature on. It is not checked here on purpose: the Raspberry does it, so that not even a change to
    this API can start a print."""
    approval_view(job_id, token)
    action = str(body.get("action") or "")
    signed = {k: body.get(k) for k in ("authenticatorData", "clientDataJSON", "signature")}
    if action.split(":")[0] not in ACTIONS or not all(isinstance(v, str) and 0 < len(v) < 3000 for v in signed.values()):
        raise Invalid("action and signature are required")
    update(job_id, {"status": ACTIONS[action.split(":")[0]], "bedKey": body.get("bedKey")}, {"action": action, **signed})
    return approval_view(job_id, token)


def light(method, body):
    """The one thing Claude may switch on by itself, any time: the lamp. The Raspberry sees the request on its next poll."""
    now = int(time.time())
    row = store.get_print("light") or {"id": "light", "category": "light", "hidden": True, "requestedAt": 0, "litAt": 0}
    if method == "POST":
        row["litAt" if body.get("lit") else "requestedAt"] = now
        store._table.put_item(Item=row)
    return {"requestedAt": row["requestedAt"], "litAt": row["litAt"],
            "wanted": row["requestedAt"] > row["litAt"] and now - int(row["requestedAt"]) < LIGHT_MAX_AGE}


def handle_approval(method, params, body, query):
    try:
        args = params.get("id") or "", query.get("t")
        return 200, approve(*args, body) if method == "POST" else approval_view(*args)
    except KeyError:
        return 404, {"error": "Job not found"}
    except Invalid as exc:
        return 409, {"error": str(exc)}


def handle(method, raw_path, params, body, query):
    """Returns (status, body) for an already authorized request."""
    job_id = params.get("id")
    try:
        if not job_id:
            if method == "POST":
                return 201, create(body)
            return 200, {"items": list_jobs(active_only=query.get("active") == "1")}
        if raw_path.endswith("/bed-upload"):
            return 200, bed_upload(job_id)
        if method == "PATCH":
            return 200, update(job_id, body)
        return 200, get(job_id)
    except KeyError:
        return 404, {"error": "Job not found"}
    except Invalid as exc:
        return 409, {"error": str(exc)}
