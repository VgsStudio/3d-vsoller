"""Run from backend/: python tests/test_jobs.py (needs boto3; no AWS access, the table is faked)."""
import json
import os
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


NEW = {"title": "Peça", "gcodeName": "../a b.gcode", "modelName": "a.stl", "gcodeMd5": "0" * 32, "modelMd5": "1" * 32}

for m, p in (("GET", "/jobs"), ("POST", "/jobs"), ("GET", "/jobs/job-1"), ("PATCH", "/jobs/job-1"), ("POST", "/jobs/job-1/bed-upload")):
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
assert call("PATCH", path, {"status": "confirmed", "bedKey": "other"})[0] == 409

row = table.rows[job["id"]]
row["photoAt"] -= jobs.PHOTO_MAX_AGE + 1
assert call("PATCH", path, {"status": "confirmed", "bedKey": key})[0] == 409  # old photo
row["photoAt"] += jobs.PHOTO_MAX_AGE + 1
assert call("PATCH", path, {"status": "confirmed", "bedKey": key})[0] == 200
row["confirmedAt"] -= jobs.CONFIRM_MAX_AGE + 1
assert call("PATCH", path, {"status": "starting"})[0] == 409  # Pi was offline for too long
row["confirmedAt"] += jobs.CONFIRM_MAX_AGE + 1
assert call("PATCH", path, {"status": "starting"})[0] == 200
assert call("PATCH", path, {"status": "starting"})[0] == 409  # never twice
assert call("PATCH", path, {"status": "started", "printId": "p"})[0] == 200
assert call("GET", "/jobs", query={"active": "1"})[1]["items"] == []
assert len(call("GET", "/jobs")[1]["items"]) == 1
assert call("GET", "/jobs/job-nope")[0] == 404
print("ok")
