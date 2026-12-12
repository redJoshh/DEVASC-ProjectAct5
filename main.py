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
import re
import socket

import xmltodict  # noqa: F401  (used by Step 3 verification, not yet implemented)
from ncclient.operations.rpc import RPCError
from ncclient.transport.errors import AuthenticationError, SSHError

import netconf_manager  # noqa: F401  (used by the workflow, not yet implemented)

# webex_notifier.py (owned by Remiel) does not exist yet. Import it lazily and
# guarded inside the Step 5 function, NOT here, so main.py still runs without it:
#
#     try:
#         import webex_notifier
#     except ImportError:
#         ...report "Webex notifier not available" and skip Step 5...


# --------------------------------------------------------------------------
# Constants / safe defaults (mirroring netconf_manager.apply_config_changes)
# --------------------------------------------------------------------------
TARGET_IFACE = "GigabitEthernet1"  # team decision; passed explicitly
DEFAULT_DESC_1 = "Updated via L1 SE Automation"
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
def handle_errors(func):
    """Turn NETCONF / config errors into a short message instead of a traceback.

    Returns the wrapped function's result, or None if an error was handled.
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ValueError as e:
            print(f"\n  [ERROR] Configuration problem: {e}")
        except AuthenticationError:
            print("\n  [ERROR] Authentication failed: check ROUTER_USER / ROUTER_PASS in .env.")
        except SSHError as e:
            print(f"\n  [ERROR] SSH/NETCONF session failed: {e}")
        except RPCError as e:
            print(f"\n  [ERROR] Router rejected the RPC: {getattr(e, 'message', None) or e}")
        except (socket.timeout, TimeoutError):
            print("\n  [ERROR] Connection timed out: check ROUTER_HOST / ROUTER_PORT and reachability.")
        except OSError as e:
            print(f"\n  [ERROR] Network/socket error: {e}")
        except Exception as e:  # last resort: never show a raw stack trace
            print(f"\n  [ERROR] Unexpected {type(e).__name__}: {e}")
        return None
    return wrapper


# --------------------------------------------------------------------------
# Workflow (stubs)
# --------------------------------------------------------------------------
@handle_errors
def run_workflow():
    """Run the full 5-step workflow. (Stub.)"""
    print("\n  run_workflow(): not implemented yet.")


@handle_errors
def show_config():
    """Fetch and display the current running-config. (Stub.)"""
    print("\n  show_config(): not implemented yet.")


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
