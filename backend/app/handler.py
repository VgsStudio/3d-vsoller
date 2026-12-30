import json

from . import filaments, jobs, mcp, media, store
from .auth import is_authorized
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
            if not is_authorized(event):
                return error(401, "Unauthorized")
            body = _parse_body(event) if method in ("POST", "PATCH") else {}
            return response(*jobs.handle(method, raw_path, path_params, body, event.get("queryStringParameters") or {}))

        if raw_path.startswith("/approvals/"):  # no admin key: the phone's signature is what counts, see jobs.approve
            body = _parse_body(event) if method == "POST" else {}
            return response(*jobs.handle_approval(method, path_params, body, event.get("queryStringParameters") or {}))

        if raw_path == "/light":
            if not is_authorized(event):
                return error(401, "Unauthorized")
            return response(200, jobs.light(method, _parse_body(event) if method == "POST" else {}))

        if raw_path == "/filaments" or raw_path.startswith("/filaments/"):
            body = _parse_body(event) if method in ("POST", "PATCH") else {}
            return response(*filaments.handle(method, path_params.get("id"), body, is_authorized(event)))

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


def handle_create(event):
    if not is_authorized(event):
        return error(401, "Unauthorized")
    data = _parse_body(event)
    if not data.get("title"):
        return error(400, "title is required")
    item = store.new_print(data)
    return response(201, item)


def handle_update(event, path_params):
    if not is_authorized(event):
        return error(401, "Unauthorized")
    print_id = path_params.get("id")
    data = _parse_body(event)
    item = store.update_print(print_id, data)
    if item is None:
        return error(404, "Print not found")
    return response(200, item)


def handle_delete(event, path_params):
    if not is_authorized(event):
        return error(401, "Unauthorized")
    print_id = path_params.get("id")
    ok = store.delete_print(print_id)
    if not ok:
        return error(404, "Print not found")
    return response(204)


def handle_upload_url(event, path_params):
    if not is_authorized(event):
        return error(401, "Unauthorized")
    print_id = path_params.get("id")
    data = _parse_body(event)
    kind = data.get("kind", "photo")
    filename = data.get("filename", "file.bin")
    content_type = data.get("contentType", "application/octet-stream")
    result = media.presigned_upload(print_id, kind, filename, content_type)
    return response(200, result)
