"""One key per holder, each doing only what its role needs, so a leaked key is replaced alone and gives away little.
ADMIN_API_KEY does everything. The others are optional: a role without a key in the environment simply does not exist."""
import hmac
import os

# role -> what it may do. "queue" = ask for a print, look, cancel; "printer" = what only the Raspberry reports.
ROLES = {
    "admin": {"queue", "printer", "prints", "filaments", "light"},
    "pi": {"printer", "prints", "light"},  # PI_API_KEY, on the Raspberry
    "claude": {"queue", "prints", "filaments", "light"},  # CLAUDE_API_KEY, in the cloud sessions
    "actions": {"prints"},  # ACTIONS_API_KEY, in GitHub Actions: only publishes sets on the site
}


def role(event) -> str | None:
    headers = event.get("headers") or {}
    provided = (headers.get("x-api-key") or headers.get("X-Api-Key") or "").encode()
    found = None
    for name in ROLES:  # every key is compared, whichever matches
        expected = os.environ.get(f"{name.upper()}_API_KEY", "").encode()
        if expected and hmac.compare_digest(provided, expected):
            found = found or name
    return found


def can(event, what: str) -> bool:
    return what in ROLES.get(role(event), ())


def is_authorized(event) -> bool:
    return role(event) is not None
