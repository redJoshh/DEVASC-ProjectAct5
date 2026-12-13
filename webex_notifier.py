"""
Webex Teams notifier for DEVASC Project Activity 5.

Posts the L1 SE change report (Webex markdown) into the
"L1 & L2 SE Network Updates" space via the Webex REST API.

Reads WEBEX_TOKEN and WEBEX_ROOM_ID from .env (python-dotenv).
Personal Access Tokens from developer.webex.com expire after 12 hours:
refresh WEBEX_TOKEN right before testing or recording.

Standalone usage:
    python webex_notifier.py            # send a test message to WEBEX_ROOM_ID
    python webex_notifier.py --rooms    # list your spaces and their roomIds
"""
import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

WEBEX_API = "https://webexapis.com/v1"
TIMEOUT = 15  # seconds


class WebexError(Exception):
    """Raised when a Webex API call fails; the message is safe to print."""


def _get_token():
    token = os.getenv("WEBEX_TOKEN", "").strip()
    if not token or token.startswith("your_"):
        raise WebexError("WEBEX_TOKEN is missing in .env")
    return token


def _headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def _api_error(resp):
    """Turn a failed HTTP response into a readable WebexError."""
    try:
        message = resp.json().get("message", "")
    except ValueError:
        message = resp.text[:200]
    hints = {
        401: "token invalid or expired (PATs last 12 hours); get a new one at developer.webex.com",
        403: "token's user is not allowed to post in this space",
        404: "WEBEX_ROOM_ID not found, or the token's user is not a member of the space",
        429: "rate limited by Webex; wait and retry",
    }
    hint = hints.get(resp.status_code, "")
    detail = f"HTTP {resp.status_code}"
    if message:
        detail += f": {message}"
    if hint:
        detail += f" ({hint})"
    return WebexError(detail)


def send_webex_notification(summary_text):
    """Post summary_text (Webex markdown) to WEBEX_ROOM_ID.

    Returns a dict with the created message id and timestamp on success
    (HTTP 200/201). Raises WebexError on any failure, which main.py reports
    as [ FAILED ].
    """
    if not summary_text or not str(summary_text).strip():
        raise WebexError("summary_text is empty")

    token = _get_token()
    room_id = os.getenv("WEBEX_ROOM_ID", "").strip()
    if not room_id or room_id.startswith("your_"):
        raise WebexError("WEBEX_ROOM_ID is missing in .env (run: python webex_notifier.py --rooms)")

    payload = {"roomId": room_id, "markdown": str(summary_text)}
    try:
        resp = requests.post(
            f"{WEBEX_API}/messages",
            headers=_headers(token),
            json=payload,
            timeout=TIMEOUT,
        )
    except requests.exceptions.RequestException as e:
        raise WebexError(f"could not reach Webex: {type(e).__name__}") from e

    if resp.status_code not in (200, 201):
        raise _api_error(resp)

    data = resp.json()
    return {
        "status_code": resp.status_code,
        "message_id": data.get("id"),
        "created": data.get("created"),
    }


def list_rooms(max_rooms=100):
    """Return [(title, roomId), ...] for the spaces the token's user is in."""
    token = _get_token()
    try:
        resp = requests.get(
            f"{WEBEX_API}/rooms",
            headers=_headers(token),
            params={"max": max_rooms, "sortBy": "lastactivity"},
            timeout=TIMEOUT,
        )
    except requests.exceptions.RequestException as e:
        raise WebexError(f"could not reach Webex: {type(e).__name__}") from e

    if resp.status_code != 200:
        raise _api_error(resp)
    return [(r.get("title", ""), r.get("id", "")) for r in resp.json().get("items", [])]


def _main(argv):
    try:
        if "--rooms" in argv:
            rooms = list_rooms()
            if not rooms:
                print("No spaces found for this token.")
            for title, room_id in rooms:
                print(f"{title}\n    {room_id}")
            return 0

        test_message = (
            "**Webex notifier test**\n\n"
            "- Source: `webex_notifier.py` standalone run\n"
            "- Status: markdown rendering check (**bold**, `code`, list)"
        )
        result = send_webex_notification(test_message)
        print(f"[ SENT ] message id {result['message_id']} at {result['created']}")
        return 0
    except WebexError as e:
        print(f"[ FAILED ] {e}")
        return 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
