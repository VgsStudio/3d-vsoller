"""Run from backend/: python tests/test_filaments.py (needs boto3; no AWS access, the table is faked)."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from test_jobs import NEW, call, store, table  # noqa: E402

table.rows.clear()
WHITE = {"material": "pla", "color": "Branco", "hex": "#F2F2EE"}
assert call("POST", "/filaments", WHITE, key="wrong")[0] == 401
assert call("POST", "/filaments", {**WHITE, "hex": "branco"})[0] == 409
assert call("POST", "/filaments", {**WHITE, "material": "ABS"})[0] == 409
assert call("POST", "/filaments", {**WHITE, "measuredGrams": -1})[0] == 409
code, f = call("POST", "/filaments", WHITE)
assert code == 201 and f["id"] == "fil-pla-branco" and f["remainingGrams"] is None and "hidden" not in f, f
call("POST", "/filaments", {**WHITE, "material": "PETG", "color": "Preto"})


def spool(i="fil-pla-branco"):
    return next(x for x in call("GET", "/filaments", key="")[1]["items"] if x["id"] == i)


# an old print never counts against a later weighing, but is still linked by its color
old = store.new_print({"title": "Urso Pla Branco", "material": "PLA", "status": "completed", "filamentGrams": 40, "startedAt": "2026-09-01T10:00:00Z"})
call("PATCH", "/filaments/fil-pla-branco", {"measuredGrams": 500})
assert spool()["remainingGrams"] == 500
assert call("GET", "/prints/" + old["id"])[1]["filamentId"] == "fil-pla-branco"
assert call("PATCH", "/filaments/fil-x", {"measuredGrams": 5})[0] == 404

later = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 60))
new = store.new_print({"title": "Carta Pla Branco", "material": "PLA", "status": "printing", "filamentGrams": 100, "startedAt": later})
store.update_print(new["id"], {"progressPercent": 50})
assert spool()["remainingGrams"] == 450
for _ in range(2):  # the same ending reported twice is discounted once
    store.update_print(new["id"], {"status": "cancelled"})
assert spool()["remainingGrams"] == 450

# an estimated spool also loses 10% of what is printed; a weighed one does not
call("PATCH", "/filaments/fil-pla-branco", {"measuredGrams": 500, "estimated": True})
assert spool()["remainingGrams"] == 445 and spool()["usedGrams"] == 50
call("PATCH", "/filaments/fil-pla-branco", {"measuredGrams": 500})
assert spool()["remainingGrams"] == 450

# a finished spool keeps its pieces
call("PATCH", "/filaments/fil-pla-branco", {"active": False})
assert call("GET", "/prints/" + old["id"])[1]["filamentId"] == "fil-pla-branco"
call("PATCH", "/filaments/fil-pla-branco", {"active": True})

assert call("PATCH", "/filaments/fil-pla-branco", {"price": 0})[0] == 409
call("PATCH", "/filaments/fil-pla-branco", {"price": 88.33})
assert spool()["price"] == 88.33 and spool()["remainingGrams"] == 450 and spool("fil-petg-preto")["price"] is None

# little left, nobody knows how much: no grams made up, and a weighing replaces it
f = call("PATCH", "/filaments/fil-petg-preto", {"low": True})[1]
assert f["low"] is True and f["remainingGrams"] is None
assert call("PATCH", "/filaments/fil-petg-preto", {"measuredGrams": 120})[1]["low"] is False

# color unknown, or PETG in a PLA color: linked to nothing
gray = store.new_print({"title": "Copo PETG branco", "material": "PETG", "status": "completed", "filamentGrams": 9, "startedAt": later})
assert call("GET", "/prints/" + gray["id"])[1]["filamentId"] is None
# two white spools: guessing would be wrong
assert call("POST", "/filaments", WHITE)[1]["id"] == "fil-pla-branco-2"
assert call("GET", "/prints/" + old["id"])[1]["filamentId"] is None

# a queue job carries its spool to the print
_, job = call("POST", "/jobs", {**NEW, "filamentId": "fil-petg-preto"})
entry = store.new_print({"title": "Peça", "material": "PETG", "status": "completed", "filamentGrams": 10, "startedAt": later})
table.rows[job["id"]]["status"] = "starting"
assert call("PATCH", "/jobs/" + job["id"], {"status": "started", "printId": entry["id"]})[0] == 200
assert spool("fil-petg-preto")["usedGrams"] == 10
assert all(p["category"] == "print" for p in call("GET", "/prints")[1]["items"] )
print("ok filaments")
