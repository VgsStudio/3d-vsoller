import os
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr

_dynamodb = boto3.resource("dynamodb")
_table = _dynamodb.Table(os.environ["TABLE_NAME"])

ALLOWED_FIELDS = {
    "title",
    "description",
    "category",
    "status",
    "progressPercent",
    "material",
    "filamentGrams",
    "printer",
    "startedAt",
    "finishedAt",
    "durationSeconds",
    "hidden",
    "stlKey",
    "gcodeKey",
    "photos",
    "bedPhotoKey",
    "renderKey",
    "tags",
    "dimensions",
    "nozzleTemp",
    "nozzleTarget",
    "bedTemp",
    "bedTarget",
    "printTimeLeft",
    "printerState",
    "previewKey",  # light mesh for the page; stlKey stays the original
    "thumbKey",  # still of the 3D preview
    "settings",  # slicing settings read from the gcode
    "filamentId",  # spool used, see filaments.py
    "parts",  # category "set": the pieces that fit together, already in place (nuvem/conjuntos.py)
    "setChecked",  # this print was already compared with the others
}

CATEGORIES = {"print", "issue", "maintenance", "set"}
STATUSES = {"queued", "printing", "paused", "completed", "failed", "cancelled", "open", "resolved", "monitoring"}


def _to_decimal(value):
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, list):
        return [_to_decimal(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_decimal(v) for k, v in value.items()}
    return value


def _utc(value):
    """Dates are stored as explicit UTC ("...Z"). Naive input is taken as UTC (what pi_agent sends)."""
    if not isinstance(value, str) or not value:
        return value
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


MERGE_WINDOW = 20 * 60  # seconds


def _same_running_print(data: dict, now: int) -> dict | None:
    """There is one printer, so a second "printing" entry created minutes after the first is the same job,
    published both by pi_agent (bare title) and by update_print.py (nice title). Keep a single record."""
    if data.get("status") != "printing" or data.get("category", "print") != "print" or data.get("hidden"):
        return None
    return next(
        (
            p
            for p in list_prints()
            if p.get("category", "print") == "print"
            and p.get("status") in ("printing", "paused")
            and now - int(p["createdAt"]) < MERGE_WINDOW
        ),
        None,
    )


def new_print(data: dict) -> dict:
    now = int(time.time())
    running = _same_running_print(data, now)
    if running:
        if "description" not in data:  # pi_agent's bare entry: the existing one is already better
            return running
        keep = {k: v for k, v in data.items() if v not in (None, "", 0, []) and k not in ("startedAt", "status")}
        return update_print(running["id"], keep)
    item = {
        "id": data.get("id") or str(uuid.uuid4())[:8],
        "title": data.get("title", "Sem titulo"),
        "description": data.get("description", ""),
        "category": data.get("category", "print"),
        "status": data.get("status", "queued"),
        "progressPercent": _to_decimal(data.get("progressPercent", 0)),
        "material": data.get("material", ""),
        "filamentGrams": _to_decimal(data.get("filamentGrams", 0)),
        "printer": data.get("printer", "Ender 3 V2"),
        "startedAt": _utc(data.get("startedAt")),
        "finishedAt": _utc(data.get("finishedAt")),
        "durationSeconds": _to_decimal(data.get("durationSeconds")),
        "hidden": bool(data.get("hidden", False)),
        "stlKey": data.get("stlKey"),
        "gcodeKey": data.get("gcodeKey"),
        "photos": data.get("photos", []),
        "bedPhotoKey": data.get("bedPhotoKey"),
        "renderKey": data.get("renderKey"),
        "tags": data.get("tags", []),
        "dimensions": data.get("dimensions", ""),
        "previewKey": data.get("previewKey"),
        "thumbKey": data.get("thumbKey"),
        "settings": _to_decimal(data.get("settings") or {}),
        "createdAt": now,
        "updatedAt": now,
    }
    if item["category"] == "set":
        item["parts"] = _to_decimal(data.get("parts") or [])
    _table.put_item(Item=item)
    return item


def update_print(print_id: str, data: dict) -> dict | None:
    existing = get_print(print_id)
    if existing is None:
        return None

    updates = {k: _utc(v) if k in ("startedAt", "finishedAt") else v for k, v in data.items() if k in ALLOWED_FIELDS}
    if not updates:
        return existing

    expr_names = {}
    expr_values = {":updatedAt": int(time.time())}
    set_clauses = ["updatedAt = :updatedAt"]
    for key, value in updates.items():
        name_placeholder = f"#{key}"
        value_placeholder = f":{key}"
        expr_names[name_placeholder] = key
        expr_values[value_placeholder] = _to_decimal(value)
        set_clauses.append(f"{name_placeholder} = {value_placeholder}")

    _table.update_item(
        Key={"id": print_id},
        UpdateExpression="SET " + ", ".join(set_clauses),
        ExpressionAttributeNames=expr_names,
        ExpressionAttributeValues=expr_values,
    )
    return get_print(print_id)


def delete_print(print_id: str) -> bool:
    existing = get_print(print_id)
    if existing is None:
        return False
    _table.delete_item(Key={"id": print_id})
    return True


def get_print(print_id: str) -> dict | None:
    result = _table.get_item(Key={"id": print_id})
    return result.get("Item")


def list_prints(include_hidden: bool = False) -> list[dict]:
    scan_kwargs = {}
    if not include_hidden:
        scan_kwargs["FilterExpression"] = Attr("hidden").ne(True)

    items = []
    while True:
        resp = _table.scan(**scan_kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]

    items.sort(key=_timeline_sort_key, reverse=True)
    return items


def _timeline_sort_key(item: dict) -> float:
    # Sort by when the thing actually happened (finishedAt, else startedAt),
    # not by when it was entered into the system — an issue/maintenance
    # entry logged today about something that happened last week must still
    # sort as last week's event, not today's.
    for field in ("finishedAt", "startedAt"):
        value = item.get(field)
        if not value:
            continue
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    return float(item.get("createdAt", 0))
