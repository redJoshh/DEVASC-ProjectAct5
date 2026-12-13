"""
L1 SE Network Automation CLI for DEVASC Project Activity 5.

Menu-driven driver that orchestrates the 5-step workflow against an IOS-XE
router over NETCONF (via netconf_manager):
    1. Show running-config BEFORE changes
    2. Apply the 3 agreed configuration changes
    3. Verify programmatically ([ PASS ] / [ FAIL ])
    4. Show running-config AFTER changes
    5. Send a summary to Webex

SCAFFOLD ONLY: the workflow steps are stubs for now.
"""
import functools
import os
import re
import socket
from datetime import datetime


import xmltodict
from ncclient.operations.rpc import RPCError
from ncclient.transport.errors import AuthenticationError, SSHError

import netconf_manager

# webex_notifier.py (owned by Remiel) is imported lazily and guarded inside
# send_notification(), NOT here, so main.py still runs without it (dry run).
# main.py never reads WEBEX_TOKEN / WEBEX_ROOM_ID; that is the notifier's job.


# --------------------------------------------------------------------------
# Constants / safe defaults (mirroring netconf_manager.apply_config_changes)
# --------------------------------------------------------------------------
TARGET_IFACE = "GigabitEthernet1/0/1"  # Catalyst 9000v physical port
DEFAULT_DESC_1 = "Updated via L1 SE Automation"  # base text; see default_desc_1()
DEFAULT_LO99_IP = "10.99.99.1"
DEFAULT_LO99_MASK = "255.255.255.0"
DEFAULT_LO100_DESC = "L1 SE Automated Loopback"

WIDTH = 70
FORBIDDEN_XML_CHARS = "<>&"
MAX_DESC_LEN = 240  # IOS-XE interface description limit

# ASCII digits only: \d would also match non-ASCII Unicode digits.
_IPV4_RE = re.compile(r"([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})")


# --------------------------------------------------------------------------
# Display helpers
# --------------------------------------------------------------------------
def print_banner():
    """Print the application title banner."""
    print("=" * WIDTH)
    print("L1 SE NETWORK AUTOMATION TOOL".center(WIDTH))
    print("DEVASC Project Activity 5 - NETCONF / YANG".center(WIDTH))
    print("=" * WIDTH)


def print_step(n, title):
    """Print a divider announcing workflow step n."""
    print()
    print("-" * WIDTH)
    print(f" STEP {n}: {title}")
    print("-" * WIDTH)


def print_menu():
    """Print the main menu options."""
    print()
    print("  [1] Run full 5-step workflow")
    print("  [2] Show current running-config only")
    print("  [3] Quit")


# --------------------------------------------------------------------------
# Validators (pure: return an error message, or None if the value is valid)
# --------------------------------------------------------------------------
def validate_text(value):
    """Reject blank text, XML-breaking characters, and over-long text."""
    if not value:
        return "Value cannot be empty."
    bad = sorted({c for c in value if c in FORBIDDEN_XML_CHARS})
    if bad:
        return f"Characters {' '.join(bad)} are not allowed (they break the XML payload)."
    if len(value) > MAX_DESC_LEN:
        return f"Value must be at most {MAX_DESC_LEN} characters."
    return None


def validate_ipv4(value):
    """Require dotted-decimal IPv4 with each octet 0-255 and no leading zeros."""
    match = _IPV4_RE.fullmatch(value)
    if not match:
        return "Not a dotted-decimal IPv4 address (expected e.g. 10.99.99.1)."
    for octet in match.groups():
        if len(octet) > 1 and octet.startswith("0"):
            return f"Octet '{octet}' has a leading zero."
        if int(octet) > 255:
            return f"Octet '{octet}' is out of range (0-255)."
    return None


def validate_netmask(value):
    """Require a valid IPv4 whose bits are contiguous ones followed by zeros."""
    error = validate_ipv4(value)
    if error:
        return error
    bits = 0
    for octet in value.split("."):
        bits = (bits << 8) | int(octet)
    if bits == 0:
        return "Netmask 0.0.0.0 is not allowed."
    inverted = ~bits & 0xFFFFFFFF
    if inverted & (inverted + 1):  # host part must be 2^k - 1
        return "Not a valid netmask (ones must be contiguous, e.g. 255.255.255.0)."
    return None


# --------------------------------------------------------------------------
# Input helpers (Enter accepts the default; re-prompt until valid)
# --------------------------------------------------------------------------
def _prompt(label, default, validator):
    """Prompt until validator accepts the input; empty input uses the default."""
    while True:
        raw = input(f"  {label} [{default}]: ").strip()
        value = raw or default
        error = validator(value)
        if error is None:
            return value
        print(f"  [!] {error}")


def prompt_nonempty(label, default):
    """Prompt for non-empty text free of < > & characters."""
    return _prompt(label, default, validate_text)


def prompt_ipv4(label, default):
    """Prompt for a valid IPv4 address."""
    return _prompt(label, default, validate_ipv4)


def prompt_netmask(label, default):
    """Prompt for a valid dotted-decimal netmask."""
    return _prompt(label, default, validate_netmask)


# --------------------------------------------------------------------------
# Error handling
# --------------------------------------------------------------------------
def describe_error(e):
    """Return a short, operator-friendly description of an exception."""
    if isinstance(e, ValueError):
        return f"Configuration problem: {e}"
    if isinstance(e, AuthenticationError):
        return "Authentication failed: check ROUTER_USER / ROUTER_PASS in .env."
    if isinstance(e, SSHError):
        return f"SSH/NETCONF session failed: {e}"
    if isinstance(e, RPCError):
        return f"Router rejected the RPC: {getattr(e, 'message', None) or e}"
    if isinstance(e, (socket.timeout, TimeoutError)):  # before OSError (subclass)
        return "Connection timed out: check ROUTER_HOST / ROUTER_PORT and reachability."
    if isinstance(e, OSError):
        return f"Network/socket error: {e}"
    return f"Unexpected {type(e).__name__}: {e}"


def handle_errors(func):
    """Turn NETCONF / config errors into a short message instead of a traceback.

    If the exception carries a 'workflow_note' attribute (set by the workflow
    to say which steps were skipped), it is printed after the error.
    Returns the wrapped function's result, or None if an error was handled.
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except KeyboardInterrupt as e:  # Ctrl+C: no traceback
            print("\n  [CANCELLED] Interrupted by user.")
            _print_workflow_note(e)
        except Exception as e:  # never show a raw stack trace
            print(f"\n  [ERROR] {describe_error(e)}")
            _print_workflow_note(e)
        return None
    return wrapper


def _print_workflow_note(e):
    note = getattr(e, "workflow_note", None)
    if note:
        print(f"  [ABORTED] {note}")


# --------------------------------------------------------------------------
# Running-config capture / parsing / display (read-only)
# --------------------------------------------------------------------------
CONFIG_TITLES = ("BEFORE", "AFTER")


def capture_config(session):
    """Return the raw running-config XML (ietf-interfaces) on an open session."""
    return netconf_manager.get_running_config(session=session)


def parse_interfaces(xml_str):
    """Parse running-config XML into a list of interface dicts (may be empty).

    force_list keeps 'interface' a list even when only one is configured.
    """
    doc = xmltodict.parse(xml_str, force_list=("interface",))
    data = doc.get("rpc-reply", {}).get("data") or {}
    interfaces = data.get("interfaces") or {}
    return interfaces.get("interface", [])


def print_running_config(title, xml_str):
    """Print the XML under '=== RUNNING-CONFIG <BEFORE|AFTER> CHANGES ==='."""
    title = title.strip().upper()
    if title not in CONFIG_TITLES:
        raise ValueError(f"title must be one of {CONFIG_TITLES}, got {title!r}")

    print()
    print(f"=== RUNNING-CONFIG {title} CHANGES ===")
    for line in xml_str.splitlines():
        if line.strip():  # drop blank lines minidom sometimes adds
            print(line)

    names = [iface.get("name", "?") for iface in parse_interfaces(xml_str)]
    print(f"\n  Interfaces found: {len(names)} -> {', '.join(names) or '(none)'}")


# --------------------------------------------------------------------------
# Step 2: collect inputs, show plan, confirm, apply
# --------------------------------------------------------------------------
def default_desc_1():
    """Default description: Karl's base text plus a local 'YYYY-MM-DD HH:MM' stamp."""
    return f"{DEFAULT_DESC_1} {datetime.now().strftime('%Y-%m-%d %H:%M')}"


def collect_changes():
    """Prompt for the 4 change inputs and return them as a dict."""
    print("\n  Enter the change values (press Enter to accept the default).")
    return {
        "desc_1": prompt_nonempty(f"New {TARGET_IFACE} description", default_desc_1()),
        "lo99_ip": prompt_ipv4("Loopback99 IPv4 address", DEFAULT_LO99_IP),
        "lo99_mask": prompt_netmask("Loopback99 netmask", DEFAULT_LO99_MASK),
        "lo100_desc": prompt_nonempty("Loopback100 description", DEFAULT_LO100_DESC),
    }


def print_change_plan(changes):
    """Print exactly what will be pushed, and what will NOT be touched."""
    rows = [
        (TARGET_IFACE, "description", changes["desc_1"]),
        ("Loopback99", "ipv4 address", f"{changes['lo99_ip']} / {changes['lo99_mask']}"),
        ("Loopback99", "enabled", "true (created if missing)"),
        ("Loopback100", "description", changes["lo100_desc"]),
        ("Loopback100", "enabled", "true"),
    ]
    print("\n  CHANGE PLAN (running-config, ietf-interfaces / ietf-ip)")
    print(f"  {'Interface':<18}{'Field':<15}New value")
    print(f"  {'-' * 18}{'-' * 15}{'-' * 33}")
    for iface, field, value in rows:
        print(f"  {iface:<18}{field:<15}{value}")
    print(f"\n  NOTE: {TARGET_IFACE} IP address and enabled state are NOT touched;")
    print("        only its description changes.")


def confirm_push():
    """Ask for confirmation; True only for 'y' / 'yes' (default No)."""
    answer = input("\n  Push these changes to the router? [y/N]: ").strip().lower()
    return answer in ("y", "yes")


def apply_changes(session, changes):
    """Push the 3 agreed changes on the open session; return the raw reply XML."""
    return netconf_manager.apply_config_changes(
        target_iface=TARGET_IFACE,
        desc_1=changes["desc_1"],
        lo99_ip=changes["lo99_ip"],
        lo99_mask=changes["lo99_mask"],
        lo100_desc=changes["lo100_desc"],
        session=session,
    )


# --------------------------------------------------------------------------
# Step 3: programmatic verification
# --------------------------------------------------------------------------
MISSING = "(missing)"


def _local(tag):
    """Strip any namespace prefix: 'nc:ok' -> 'ok'."""
    return tag.rsplit(":", 1)[-1]


def check_rpc_ok(reply_xml):
    """True only if the rpc-reply contains <ok/> (any prefix); never raises."""
    try:
        doc = xmltodict.parse(reply_xml)
    except Exception:
        return False
    if not isinstance(doc, dict) or len(doc) != 1:
        return False
    root_tag, body = next(iter(doc.items()))
    if _local(root_tag) != "rpc-reply" or not isinstance(body, dict):
        return False  # also covers an empty <rpc-reply/>
    children = {_local(k) for k in body if not k.startswith("@")}
    return "ok" in children and "rpc-error" not in children


def _safe_interface_map(xml_str):
    """Map interface name -> interface dict; {} on missing data or bad XML."""
    try:
        doc = xmltodict.parse(xml_str, force_list=("interface", "address"))
    except Exception:
        return {}
    reply = doc.get("rpc-reply") if isinstance(doc, dict) else None
    data = reply.get("data") if isinstance(reply, dict) else None
    interfaces = data.get("interfaces") if isinstance(data, dict) else None
    entries = interfaces.get("interface", []) if isinstance(interfaces, dict) else []
    return {i["name"]: i for i in entries if isinstance(i, dict) and i.get("name")}


def _field(iface, *path):
    """Walk nested keys; return the text value or MISSING. Never raises.

    A list (e.g. several ipv4 addresses) is resolved to its first entry,
    which is the primary address on IOS-XE.
    """
    node = iface
    for key in path:
        if isinstance(node, list):
            node = node[0] if node else None
        if not isinstance(node, dict) or key not in node:
            return MISSING
        node = node[key]
    if isinstance(node, dict):  # element with attributes -> '#text'
        node = node.get("#text")
    return MISSING if node is None else str(node)


def _check(name, expected, actual):
    return {"name": name, "expected": expected, "actual": actual,
            "passed": actual != MISSING and actual == expected}


def verify_changes(before_xml, after_xml, reply_xml, changes):
    """Compare the post-change config with the operator's inputs.

    Returns {"checks": [ {name, expected, actual, passed}, ... ], "all_passed": bool}.
    """
    before = _safe_interface_map(before_xml)
    after = _safe_interface_map(after_xml)
    gi1_after = after.get(TARGET_IFACE)
    lo99 = after.get("Loopback99")
    lo100 = after.get("Loopback100")

    ok = check_rpc_ok(reply_xml)
    checks = [
        {"name": "NETCONF reply contains <ok/>", "expected": "<ok/>",
         "actual": "<ok/>" if ok else "no <ok/> (error or unexpected reply)", "passed": ok},
        _check(f"{TARGET_IFACE} description", changes["desc_1"], _field(gi1_after, "description")),
        _check("Loopback99 IPv4 address", changes["lo99_ip"], _field(lo99, "ipv4", "address", "ip")),
        _check("Loopback99 netmask", changes["lo99_mask"], _field(lo99, "ipv4", "address", "netmask")),
        _check("Loopback100 enabled", "true", _field(lo100, "enabled")),
        _check("Loopback100 description", changes["lo100_desc"], _field(lo100, "description")),
    ]

    # g. Target interface IP / mask / enabled must be identical to BEFORE.
    # g. Target interface IP / mask / enabled must be identical to BEFORE.
    def _state(iface):
        if iface is None:
            return MISSING
        ip = _field(iface, "ipv4", "address", "ip")
        mask = _field(iface, "ipv4", "address", "netmask")
        enabled = _field(iface, "enabled")
        return f"{ip} / {mask}, enabled={enabled}"

    checks.append(_check(f"{TARGET_IFACE} IP, mask and enabled unchanged",
                         _state(before.get(TARGET_IFACE)), _state(gi1_after)))

    return {"checks": checks, "all_passed": all(c["passed"] for c in checks)}


def print_verification(result):
    """Print one [ PASS ] / [ FAIL ] line per check plus a summary block."""
    checks = result["checks"]
    print()
    for c in checks:
        if c["passed"]:
            print(f"  [ PASS ] {c['name']}")
        else:
            print(f"  [ FAIL ] {c['name']}")
            print(f"           expected: {c['expected']}")
            print(f"           actual:   {c['actual']}")

    total = len(checks)
    failed = sum(not c["passed"] for c in checks)
    print()
    print("  " + "=" * (WIDTH - 4))
    if failed == 0:
        print(f"  [ PASS ] ALL CHECKS PASSED ({total}/{total})")
    else:
        print(f"  [ FAIL ] {failed} of {total} CHECKS FAILED")
    print("  " + "=" * (WIDTH - 4))


# --------------------------------------------------------------------------
# Step 5: Webex summary + guarded dispatch
# --------------------------------------------------------------------------
MAX_SUMMARY_BYTES = 7000  # Webex message limit is 7439 bytes
UNKNOWN_ROUTER = "unknown router"


def _ascii(text):
    """Force plain ASCII (Webex-safe); non-ASCII characters become '?'."""
    return str(text).encode("ascii", "replace").decode("ascii")


def build_summary(changes, verification, router_host):
    """Build the Webex markdown change report (ASCII, < MAX_SUMMARY_BYTES)."""
    checks = verification["checks"]
    total = len(checks)
    failed = [c["name"] for c in checks if not c["passed"]]
    if failed:
        result = f"FAIL ({len(failed)} of {total} checks)"
    else:
        result = f"PASS ({total}/{total} checks)"

    lines = [
        "**L1 SE Network Change Report**",
        "",
        f"- **Time:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Router:** {router_host or UNKNOWN_ROUTER}",
        "",
        "**Changes applied (NETCONF edit-config, running):**",
        f"- {TARGET_IFACE} description: {changes['desc_1']}",
        f"- Loopback99 address: {changes['lo99_ip']} / {changes['lo99_mask']}",
        f"- Loopback100 description: {changes['lo100_desc']}, enabled=true",
        "",
        f"**Verification:** {result}",
    ]
    # check names contain '<ok/>': code spans stop Webex treating it as HTML
    lines += [f"- Failed: `{name}`" for name in failed]

    summary = _ascii("\n".join(lines))
    if len(summary) > MAX_SUMMARY_BYTES:  # ASCII: 1 char == 1 byte
        summary = summary[:MAX_SUMMARY_BYTES - 15] + "\n...(truncated)"
    return summary


def _short_repr(value, limit=200):
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


def send_notification(summary):
    """Send the summary via webex_notifier (guarded). Never raises.

    Returns {"status": "sent" | "failed" | "dry_run", "detail": str}.
    """
    try:
        import webex_notifier
    except ImportError:
        webex_notifier = None
    except Exception as e:  # the module exists but fails while loading
        reason = f"could not load webex_notifier: {type(e).__name__}: {e}"
        print(f"\n  [ FAILED ] Webex notification not delivered: {reason}")
        return {"status": "failed", "detail": reason}

    send = getattr(webex_notifier, "send_webex_notification", None)
    if not callable(send):
        print("\n  [ DRY RUN ] webex_notifier.py not available. Message was NOT sent. "
              "It would have said:\n")
        print(summary)
        return {"status": "dry_run", "detail": "webex_notifier.send_webex_notification not available"}

    try:
        result = send(summary)
    except Exception as e:
        reason = f"{type(e).__name__}: {e}"
        print(f"\n  [ FAILED ] Webex notification not delivered: {reason}")
        return {"status": "failed", "detail": reason}

    if result is False:
        reason = "send_webex_notification() returned False"
        print(f"\n  [ FAILED ] Webex notification not delivered: {reason}")
        return {"status": "failed", "detail": reason}

    print("\n  [ SENT ] Webex notification delivered")
    detail = ""
    if result is not None:
        detail = _short_repr(result)
        print(f"           notifier returned: {detail}")
    return {"status": "sent", "detail": detail}


# --------------------------------------------------------------------------
# Workflow
# --------------------------------------------------------------------------
def _post_push_note(verified):
    if verified:
        return "The Step 2 changes were already applied to the router (and verified)."
    return ("The Step 2 push succeeded (router changes were already applied), "
            "but verification could not be completed.")


@handle_errors
def run_workflow():
    """Run the 5-step workflow over ONE NETCONF session."""
    pushed = verified = False
    try:
        with netconf_manager.connect_device() as session:
            # Step 1: pre-state capture (kept for Step 3 verification)
            print_step(1, "Show running-config BEFORE changes")
            before_xml = capture_config(session)
            print_running_config("BEFORE", before_xml)

            # Step 2: collect inputs, confirm, apply the 3 agreed changes
            print_step(2, "Apply configuration changes")
            changes = collect_changes()
            print_change_plan(changes)
            if not confirm_push():
                print("\n  Cancelled. Nothing was changed.")
                return None
            try:
                reply_xml = apply_changes(session, changes)
            except KeyboardInterrupt as e:
                e.workflow_note = ("Interrupted during the push: the router may or may not "
                                   "have applied the changes. Check with menu option 2.")
                raise
            except Exception as e:
                e.workflow_note = "Step 2 failed: Steps 3, 4 and 5 were NOT run."
                raise
            pushed = True
            print("\n  RPC reply:")
            print(reply_xml)

            # Step 3: ONE re-fetch, shared with Step 4
            print_step(3, "Verify changes")
            after_xml = capture_config(session)
            verification = verify_changes(before_xml, after_xml, reply_xml, changes)
            print_verification(verification)
            verified = True

            # Step 4: show the same after_xml (no second fetch); runs even on FAIL
            print_step(4, "Show running-config AFTER changes")
            print_running_config("AFTER", after_xml)

        # Step 5: Webex notification, sent on PASS and FAIL alike. Runs after the
        # session is closed; send_notification() never raises.
        print_step(5, "Send Webex notification")
        summary = build_summary(changes, verification, os.getenv("ROUTER_HOST"))
        notification = send_notification(summary)
    except BaseException as e:
        if pushed and not getattr(e, "workflow_note", None):
            e.workflow_note = _post_push_note(verified)
        raise

    return {
        "before_xml": before_xml,
        "after_xml": after_xml,
        "changes": changes,
        "reply_xml": reply_xml,
        "verification": verification,
        "notification": notification,
    }


@handle_errors
def show_config():
    """Fetch and display the current running-config over ONE session."""
    with netconf_manager.connect_device() as session:
        xml_str = capture_config(session)
    print_running_config("BEFORE", xml_str)


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
MENU_ACTIONS = {
    "1": run_workflow,
    "2": show_config,
}


def main():
    """Show the menu and dispatch the operator's choice until Quit."""
    print_banner()
    while True:
        print_menu()
        try:
            choice = input("\n  Select an option: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Exiting.")
            break
        if choice == "3":
            print("  Goodbye.")
            break
        action = MENU_ACTIONS.get(choice)
        if action is None:
            print("  [!] Invalid choice. Enter 1, 2, or 3.")
            continue
        action()


if __name__ == "__main__":
    main()
