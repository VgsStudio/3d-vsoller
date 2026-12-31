import json

from . import filaments, jobs, mcp, media, store
from .auth import can, is_authorized
from .utils import error, response


def lambda_handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    raw_path = event.get("rawPath", "/")
    path_params = event.get("pathParameters") or {}

    if method == "OPTIONS":
        return response(204)

    try:
        if raw_path == "/mcp" and method == "GET":
            return error(405, "No server-initiated stream")  # Streamable HTTP: GET/SSE is optional

        if raw_path == "/mcp" and method == "POST":
            try:
                msg = _parse_body(event)
            except ValueError:
                return response(200, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            reply = mcp.handle(msg) if isinstance(msg, dict) else None
            return response(200, reply) if reply else response(202)

        if raw_path == "/jobs" or raw_path.startswith("/jobs/"):
            if not (can(event, "queue") or can(event, "printer")):
                return error(401, "Unauthorized")
            body = _parse_body(event) if method in ("POST", "PATCH") else {}
            if not _job_allowed(event, method, raw_path, body):
                return error(403, "This key's role cannot do this")
            return response(*jobs.handle(method, raw_path, path_params, body, event.get("queryStringParameters") or {}))

        if raw_path.startswith("/approvals/"):  # no admin key: the phone's signature is what counts, see jobs.approve
            body = _parse_body(event) if method == "POST" else {}
            return response(*jobs.handle_approval(method, path_params, body, event.get("queryStringParameters") or {}))

        if raw_path == "/light":
            if not can(event, "light"):
                return error(401, "Unauthorized")
            return response(200, jobs.light(method, _parse_body(event) if method == "POST" else {}))

        if raw_path == "/filaments" or raw_path.startswith("/filaments/"):
            body = _parse_body(event) if method in ("POST", "PATCH") else {}
            return response(*filaments.handle(method, path_params.get("id"), body, can(event, "filaments")))

        if raw_path == "/prints" and method == "GET":
            return handle_list()

        if raw_path.startswith("/prints/") and raw_path.endswith("/upload-url") and method == "POST":
            return handle_upload_url(event, path_params)

        if raw_path == "/prints" and method == "POST":
            return handle_create(event)

        if raw_path.startswith("/prints/") and method == "GET":
            return handle_get(path_params)

        if raw_path.startswith("/prints/") and method == "PATCH":
            return handle_update(event, path_params)

        if raw_path.startswith("/prints/") and method == "DELETE":
            return handle_delete(event, path_params)

        return error(404, "Not found")
    except Exception as exc:  # noqa: BLE001
        print(f"Unhandled error: {exc!r}")
        return error(500, "Internal error")


PRINTER_STATES = {"awaiting_confirmation", "heating", "heated", "starting", "started"}  # only the Raspberry knows these happened


def _job_allowed(event, method, raw_path, body) -> bool:
    """Asking for a print and reporting what the printer did are different roles: neither key can play the other part.
    Reading, asking for a new photo, cancelling and failing are open to both."""
    if raw_path.endswith("/bed-upload") or body.get("status") in PRINTER_STATES or {"nonce", "printId"} & set(body):
        return can(event, "printer")
    if method == "POST":
        return can(event, "queue")
    return True


def _parse_body(event) -> dict:
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64

        body = base64.b64decode(body).decode("utf-8")
    return json.loads(body)


def handle_list():
    items = filaments.link(store.list_prints(include_hidden=False))
    for item in items:  # a long print has hundreds of snapshots; the list only needs the latest (full set: GET /prints/{id})
        item["photos"] = (item.get("photos") or [])[-1:]
    return response(200, {"items": items})


def handle_get(path_params):
    print_id = path_params.get("id")
    item = store.get_print(print_id)
    if item is None or item.get("hidden"):
        return error(404, "Print not found")
    return response(200, filaments.link([item])[0])


RESERVED = {"job", "filament", "light"}  # each has its own routes and rules; /prints must not be a way around them


def _reserved(print_id, data=None):
    """True when a /prints write would create, change or delete a queue job, a spool or the lamp request."""
    if str(print_id or "").startswith("job-") or (data or {}).get("category") in RESERVED:
        return True
    item = store.get_print(print_id) if print_id else None
    return bool(item) and item.get("category") in RESERVED


def handle_create(event):
    if not can(event, "prints"):
        return error(403 if is_authorized(event) else 401, "Unauthorized")
    data = _parse_body(event)
    if not data.get("title"):
        return error(400, "title is required")
    if _reserved(data.get("id"), data):
        return error(403, "This record is not managed through /prints")
    item = store.new_print(data)
    return response(201, item)


def handle_update(event, path_params):
    if not can(event, "prints"):
        return error(403 if is_authorized(event) else 401, "Unauthorized")
    print_id = path_params.get("id")
    data = _parse_body(event)
    if _reserved(print_id, data):
        return error(403, "This record is not managed through /prints")
    item = store.update_print(print_id, data)
    if item is None:
        return error(404, "Print not found")
    return response(200, item)


def handle_delete(event, path_params):
    if not can(event, "prints"):
        return error(403 if is_authorized(event) else 401, "Unauthorized")
    print_id = path_params.get("id")
    if _reserved(print_id):
        return error(403, "This record is not managed through /prints")
    ok = store.delete_print(print_id)
    if not ok:
        return error(404, "Print not found")
    return response(204)


def handle_upload_url(event, path_params):
    if not can(event, "prints"):
        return error(403 if is_authorized(event) else 401, "Unauthorized")
    print_id = path_params.get("id")
    data = _parse_body(event)
    kind = data.get("kind", "photo")
    filename = data.get("filename", "file.bin")
    content_type = data.get("contentType", "application/octet-stream")
    try:
        result = media.presigned_upload(print_id, kind, filename, content_type)
    except media.Invalid as exc:
        return error(400, str(exc))
    return response(200, result)
