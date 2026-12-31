"""Run from backend/: python tests/test_jobs.py (needs boto3; no AWS access, the table is faked)."""
import json
import os
import re
import sys

os.environ.update(TABLE_NAME="t", MEDIA_BUCKET="b", ADMIN_API_KEY="k", AWS_DEFAULT_REGION="us-east-1",
                  AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="x")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import handler, jobs, store  # noqa: E402


class FakeTable:
    def __init__(self):
        self.rows = {}

    def put_item(self, Item):
        self.rows[Item["id"]] = dict(Item)

    def get_item(self, Key):
        row = self.rows.get(Key["id"])
        return {"Item": dict(row)} if row else {}

    def scan(self, FilterExpression=None, **_):
        rows = [dict(r) for r in self.rows.values()]
        if FilterExpression:  # only Attr(x).eq(v) and Attr(x).ne(v) are used
            e = FilterExpression.get_expression()
            attr, value = e["values"]
            rows = [r for r in rows if (r.get(attr.name) == value) == (e["operator"] == "=")]
        return {"Items": rows}

    def update_item(self, Key, ExpressionAttributeNames, ExpressionAttributeValues, **_):
        for ph, name in ExpressionAttributeNames.items():
            if ":" + ph[1:] in ExpressionAttributeValues:
                self.rows[Key["id"]][name] = ExpressionAttributeValues[":" + ph[1:]]


table = store._table = FakeTable()


def call(method, path, body=None, key="k", query=None):
    parts = path.split("/")
    event = {"requestContext": {"http": {"method": method}}, "rawPath": path, "headers": {"x-api-key": key},
             "pathParameters": {"id": parts[2]} if len(parts) > 2 else {}, "queryStringParameters": query,
             "body": json.dumps(body or {})}
    r = handler.lambda_handler(event, None)
    return r["statusCode"], json.loads(r["body"] or "null")


def approve(path, action, bed, token):
    signed = dict.fromkeys(("authenticatorData", "clientDataJSON", "signature"), "x")  # checked by the Raspberry, not here
    return call("POST", path.replace("/jobs/", "/approvals/"), {"action": action, "bedKey": bed, **signed}, key=None, query={"t": token})[0]


NEW = {"title": "Peça", "gcodeName": "../a b.gcode", "modelName": "a.stl", "gcodeMd5": "0" * 32, "modelMd5": "1" * 32}

for m, p in (("GET", "/jobs"), ("POST", "/jobs"), ("GET", "/jobs/job-1"), ("PATCH", "/jobs/job-1"), ("POST", "/jobs/job-1/bed-upload"),
             ("GET", "/light"), ("POST", "/light")):
    assert call(m, p, key="wrong")[0] == 401, p

assert call("POST", "/jobs", {**NEW, "modelName": "a.exe"})[0] == 409
code, job = call("POST", "/jobs", NEW)
assert code == 201 and job["gcodeName"] == "a_b.gcode" and job["gcodeKey"].startswith("jobs/"), job
path = "/jobs/" + job["id"]
assert call("GET", "/prints/" + job["id"])[0] == 404  # never on the public site

assert call("PATCH", path, {"status": "confirmed"})[0] == 409  # no photo yet
assert call("PATCH", path, {"status": "ready"})[0] == 200
key = call("POST", path + "/bed-upload")[1]["key"]
assert call("PATCH", path, {"status": "awaiting_confirmation", "bedKey": "media/x.jpg"})[0] == 409
assert call("PATCH", path, {"status": "awaiting_confirmation", "bedKey": key})[0] == 200
assert call("PATCH", path, {"status": "confirmed", "bedKey": key, "approval": {"action": "imprimir"}})[0] == 409  # admin key is not Vitor
assert call("PATCH", path, {"status": "heat_requested"})[0] == 409
assert approve(path, "imprimir", key, "wrong") == approve(path, "imprimir", key, None) == 404
assert approve(path, "outra", key, job["approvalToken"]) == 409
seen = call("GET", path.replace("/jobs/", "/approvals/"), key=None, query={"t": job["approvalToken"]})[1]
assert seen["bedPhotoUrl"] and "gcodeUrl" not in seen and "approvalToken" not in seen, seen
assert approve(path, "imprimir", "other", job["approvalToken"]) == 409

row = table.rows[job["id"]]
row["photoAt"] -= jobs.PHOTO_MAX_AGE + 1
assert approve(path, "imprimir", key, job["approvalToken"]) == 409  # old photo
row["photoAt"] += jobs.PHOTO_MAX_AGE + 1
assert approve(path, "imprimir", key, job["approvalToken"]) == 200
row["confirmedAt"] -= jobs.CONFIRM_MAX_AGE + 1
assert call("PATCH", path, {"status": "starting"})[0] == 409  # Pi was offline for too long
row["confirmedAt"] += jobs.CONFIRM_MAX_AGE + 1
assert call("PATCH", path, {"status": "starting"})[0] == 200
assert call("PATCH", path, {"status": "starting"})[0] == 409  # never twice
assert call("PATCH", path, {"status": "started", "printId": "p"})[0] == 200
assert call("GET", "/jobs", query={"active": "1"})[1]["items"] == []
assert len(call("GET", "/jobs")[1]["items"]) == 1
assert call("GET", "/jobs/job-nope")[0] == 404
assert not call("GET", "/light")[1]["wanted"]
assert call("POST", "/light")[1]["wanted"] and not call("POST", "/light", {"lit": True})[1]["wanted"]

# /prints is not a way around the queue, the spools or the lamp
table.rows["fil-x"] = {"id": "fil-x", "category": "filament", "hidden": True}
for m, p, body in (("PATCH", path.replace("/jobs/", "/prints/"), {"status": "confirmed"}), ("DELETE", path.replace("/jobs/", "/prints/"), None),
                   ("POST", "/prints", {"title": "x", "id": job["id"]}), ("POST", "/prints", {"title": "x", "id": "job-new"}),
                   ("POST", "/prints", {"title": "x", "category": "job"}), ("PATCH", "/prints/light", {"hidden": False}),
                   ("PATCH", "/prints/fil-x", {"hidden": False}), ("DELETE", "/prints/fil-x", None), ("POST", "/prints", {"title": "x", "id": "fil-x"})):
    assert call(m, p, body)[0] == 403, (m, p, body)
assert table.rows[job["id"]]["status"] == "started" and table.rows["fil-x"]["hidden"]
assert call("POST", "/prints", {"title": "printer", "id": "printer", "hidden": True})[0] == 201  # pi_agent's heartbeat record
assert call("PATCH", "/prints/printer", {"nozzleTemp": 20})[0] == 200
assert call("PATCH", "/prints/p", {"category": "filament"})[0] == 403

# nothing a browser would open as a page goes into media/, which is served on the site's own address
for ct, code in (("image/jpeg", 200), ("model/stl", 200), ("application/octet-stream", 200), ("text/plain", 200), ("image/webp", 200),
                 ("text/html", 400), ("image/svg+xml", 400), ("application/xhtml+xml", 400), ("text/javascript", 400), ("image/jpeg\ntext/html", 400), ("", 400)):
    assert call("POST", "/prints/p/upload-url", {"kind": "photo", "filename": "a.jpg", "contentType": ct})[0] == code, ct
key = call("POST", "/prints/..%2F.. x/upload-url", {"filename": "../a.jpg", "contentType": "image/jpeg"})[1]["key"]
assert re.fullmatch(r"media/[A-Za-z0-9_-][A-Za-z0-9_.-]*/photos/[0-9a-f]{8}-[A-Za-z0-9_.-]+", key) and "/../" not in key, key

# one key per role: each does its own part and nothing else
os.environ.update(PI_API_KEY="pi", CLAUDE_API_KEY="cl", ACTIONS_API_KEY="ga")
code, j2 = call("POST", "/jobs", NEW, key="cl")
p2 = "/jobs/" + j2["id"]
assert code == 201 and call("POST", "/jobs", NEW, key="pi")[0] == 403 and call("POST", "/jobs", NEW, key="ga")[0] == 401
assert call("GET", p2, key="pi")[0] == 200 and call("GET", "/jobs", key="ga")[0] == 401
assert call("PATCH", p2, {"status": "ready"}, key="cl")[0] == 200
assert call("POST", p2 + "/bed-upload", key="cl")[0] == 403  # Claude cannot hand in a photo of the bed
bed2 = call("POST", p2 + "/bed-upload", key="pi")[1]["key"]
assert call("PATCH", p2, {"status": "awaiting_confirmation", "bedKey": bed2, "nonce": "n"}, key="cl")[0] == 403
assert call("PATCH", p2, {"status": "awaiting_confirmation", "bedKey": bed2, "nonce": "n"}, key="pi")[0] == 200
assert call("PATCH", p2, {"nonce": "x"}, key="cl")[0] == 403 and call("PATCH", p2, {"status": "started"}, key="cl")[0] == 403
assert call("PATCH", p2, {"status": "cancelled"}, key="cl")[0] == 200
assert call("POST", "/light", key="cl")[0] == 200 and call("POST", "/light", {"lit": True}, key="pi")[0] == 200 and call("POST", "/light", key="ga")[0] == 401
spool = {"material": "PLA", "color": "Azul", "hex": "#0000FF"}
assert call("POST", "/filaments", spool, key="pi")[0] == 401 and call("POST", "/filaments", spool, key="ga")[0] == 401
assert call("POST", "/filaments", spool, key="cl")[0] == 201
made = call("POST", "/prints", {"title": "Conjunto", "category": "set"}, key="ga")[1]["id"]
for k in ("pi", "cl", "ga", "k"):
    assert call("PATCH", "/prints/" + made, {"progressPercent": 1}, key=k)[0] == 200, k
assert call("PATCH", "/prints/" + made, {"progressPercent": 1}, key="")[0] == 401
for name in ("PI_API_KEY", "CLAUDE_API_KEY", "ACTIONS_API_KEY"):  # a role without a key does not exist; an empty key opens nothing
    os.environ[name] = ""
assert call("GET", "/jobs", key="")[0] == 401 and call("GET", "/jobs", key="pi")[0] == 401 and call("GET", "/jobs")[0] == 200
print("ok")
