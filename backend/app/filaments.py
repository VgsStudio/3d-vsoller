"""Filament spools. Stock is never decremented: what is left = last known amount minus what the prints started after it
used, so a repeated status update or a corrected print can never be discounted twice. Public to read, admin key to write.
Kept in the prints table as hidden `filament` records."""
import re
import time
import unicodedata
from datetime import datetime

from boto3.dynamodb.conditions import Attr

from . import store

TEXT = {"material", "color", "hex", "brand", "note", "buyUrl", "image"}
MATERIALS = {"PLA", "PETG"}  # the ones with a slicing profile (nuvem/fatiar.py)
WASTE = 1.1  # on spools nobody weighed, 10% more than the prints used: purges, cut-offs, failures without grams


class Invalid(Exception):
    pass


def _plain(text):
    return unicodedata.normalize("NFD", str(text or "")).encode("ascii", "ignore").decode().lower()


def _words(text):
    return set(re.findall(r"[a-z]+", _plain(text)))


def _rows():
    rows, kwargs = [], {"FilterExpression": Attr("category").eq("filament")}
    while True:
        page = store._table.scan(**kwargs)
        rows += page.get("Items", [])
        if "LastEvaluatedKey" not in page:
            return sorted(rows, key=lambda r: r["id"])
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def _match(item, rows):
    """The spool a print used: the one it names, else the only one whose material and color are in its texts,
    active ones first (a finished spool keeps its pieces)."""
    if item.get("filamentId"):
        return item["filamentId"]
    material = _words(item.get("material"))
    text = _words(" ".join(str(item.get(k) or "") for k in ("title", "material", "stlKey", "description")))
    found = [r for r in rows if _words(r["material"]) <= material and _words(r["color"]) <= text]
    found = [r for r in found if r.get("active", True)] or found
    return found[0]["id"] if len(found) == 1 else None


def link(prints):
    """Sets filamentId on every print (None when unknown)."""
    rows = _rows()
    for p in prints:
        if p.get("category", "print") == "print":
            p["filamentId"] = _match(p, rows)
    return prints


def _grams(p):
    grams = float(p.get("filamentGrams") or 0)
    if p.get("status") == "completed":
        return grams
    return 0 if p.get("status") == "queued" else grams * float(p.get("progressPercent") or 0) / 100


def _started(p):
    try:
        return datetime.fromisoformat(p.get("startedAt") or "").timestamp()
    except ValueError:
        return float(p.get("createdAt") or 0)


def _view(row, prints):
    out = {"brand": "", "note": "", "buyUrl": "", "image": "", "spoolGrams": None, "price": None, "measuredGrams": None, "measuredAt": None,
           "estimated": False, "active": True, "low": False, **row}
    since = float(out["measuredAt"] or 0)
    used = sum(_grams(p) for p in prints if p.get("filamentId") == row["id"] and _started(p) >= since)
    out["usedGrams"] = round(used, 1)
    if out["estimated"]:
        used *= WASTE
    known = out["measuredGrams"]
    out["remainingGrams"] = None if known is None else round(max(0, float(known) - used), 1)
    for private in ("hidden", "category"):
        out.pop(private, None)
    return out


def list_all():
    prints = [p for p in link(store.list_prints()) if p.get("category", "print") == "print"]
    return [_view(r, prints) for r in _rows()]


def _clean(data):
    out = {k: str(data[k]).strip() for k in TEXT if data.get(k) is not None}
    if "material" in out:
        out["material"] = out["material"].upper()
        if out["material"] not in MATERIALS:
            raise Invalid(f"material must be one of {', '.join(sorted(MATERIALS))}")
    if "hex" in out and not re.fullmatch(r"#[0-9A-Fa-f]{6}", out["hex"]):
        raise Invalid("hex must look like #A1B2C3")
    for k in ("buyUrl", "image"):
        if out.get(k) and not out[k].startswith("https://"):
            raise Invalid(f"{k} must be https")
    for k in ("spoolGrams", "measuredGrams"):
        if data.get(k) is not None:
            value = data[k]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 10000:
                raise Invalid(f"{k} must be grams, 0 to 10000")
            out[k] = value
    if data.get("price") is not None:
        price = data["price"]
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not 0 < price <= 10000:
            raise Invalid("price must be reais per spool, up to 10000")
        out["price"] = price
    for k in ("active", "estimated", "low"):
        if k in data:
            out[k] = bool(data[k])
    if "measuredGrams" in out:
        out["measuredAt"] = int(time.time())
        out.setdefault("estimated", False)
        out.setdefault("low", False)  # the amount says it better
    return out


def create(data):
    row = _clean(data)
    if not all(row.get(k) for k in ("material", "color", "hex")):
        raise Invalid("material, color and hex are required")
    base = "fil-" + re.sub(r"[^a-z0-9]+", "-", _plain(f"{row['material']} {row['color']}")).strip("-")
    taken, spool_id, n = {r["id"] for r in _rows()}, base, 2
    while spool_id in taken:
        spool_id, n = f"{base}-{n}", n + 1
    now = int(time.time())
    row = {"active": True, **row, "id": spool_id, "category": "filament", "hidden": True, "createdAt": now, "updatedAt": now}
    store._table.put_item(Item={k: store._to_decimal(v) for k, v in row.items()})
    return row


def update(spool_id, data):
    if spool_id not in {r["id"] for r in _rows()}:
        raise KeyError(spool_id)
    changes = _clean(data)
    if not changes:
        raise Invalid("nothing to change")
    changes["updatedAt"] = int(time.time())
    store._table.update_item(
        Key={"id": spool_id},
        UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in changes),
        ExpressionAttributeNames={f"#{k}": k for k in changes},
        ExpressionAttributeValues={f":{k}": store._to_decimal(v) for k, v in changes.items()},
    )


def handle(method, spool_id, body, authorized):
    try:
        if method == "GET" and not spool_id:
            return 200, {"items": list_all()}
        if method not in ("POST", "PATCH"):
            return 404, {"error": "Not found"}
        if not authorized:
            return 401, {"error": "Unauthorized"}
        code = 200
        if method == "POST":
            spool_id, code = create(body)["id"], 201
        else:
            update(spool_id, body)
        return code, next(f for f in list_all() if f["id"] == spool_id)
    except KeyError:
        return 404, {"error": "Filament not found"}
    except Invalid as exc:
        return 409, {"error": str(exc)}
