"""Run from backend/: python tests/test_store.py (needs boto3; no AWS access, the table is faked)."""
import os
import sys

os.environ.update(TABLE_NAME="t", MEDIA_BUCKET="b", AWS_DEFAULT_REGION="us-east-1")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import store  # noqa: E402


class FakeTable:
    def __init__(self):
        self.rows = {}

    def put_item(self, Item):
        self.rows[Item["id"]] = Item

    def get_item(self, Key):
        row = self.rows.get(Key["id"])
        return {"Item": row} if row else {}

    def scan(self, **_):
        return {"Items": [r for r in self.rows.values() if not r["hidden"]]}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeNames, ExpressionAttributeValues):
        for placeholder, name in ExpressionAttributeNames.items():
            self.rows[Key["id"]][name] = ExpressionAttributeValues[":" + placeholder[1:]]


AGENT = {"title": "Copo 49 Pla", "status": "printing", "startedAt": "2026-10-30T18:23:15"}
NICE = {"title": "Copo Buggy 49mm", "description": "", "status": "printing", "startedAt": "2026-10-30T18:24:00Z", "material": "PLA"}

assert store._utc("2026-10-30T18:23:15") == "2026-10-30T18:23:15Z"
assert store._utc("2026-10-30T15:23:15-03:00") == "2026-10-30T18:23:15Z"
assert store._utc(None) is None

for first, second in ((AGENT, NICE), (NICE, AGENT)):
    store._table = FakeTable()
    a, b = store.new_print(first), store.new_print(second)
    assert a["id"] == b["id"] and len(store._table.rows) == 1
    assert b["title"] == "Copo Buggy 49mm" and b["material"] == "PLA", b

store._table = FakeTable()
old = store.new_print(AGENT)
old["createdAt"] -= store.MERGE_WINDOW + 1
store.new_print(NICE)
assert len(store._table.rows) == 2  # an old stuck entry is not the same job

store._table = FakeTable()
store.new_print({**AGENT, "status": "completed"})
store.new_print(NICE)
assert len(store._table.rows) == 2

# a set keeps its pieces, and never swallows or is swallowed by a running print
store._table = FakeTable()
store.new_print(AGENT)
parts = [{"key": "media/set-a/preview/a.stl", "printId": "a", "out": [0.0, 0.0, 1.0]}]
made = store.new_print({"id": "set-a", "title": "Urso e gorro", "category": "set", "status": "completed", "parts": parts})
assert made["id"] == "set-a" and made["parts"][0]["printId"] == "a" and len(store._table.rows) == 2
assert "parts" not in store.new_print({"title": "Copo", "parts": parts})
print("ok")
