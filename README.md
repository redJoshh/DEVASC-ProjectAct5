# DEVASC Project Activity 5 – Network Programmability & Automation

A Python-based network automation application designed to empower **Level 1 Support Engineers (L1 SE)** to safely execute routine router configuration changes without direct CLI access. Using **NETCONF (`ncclient`)**, **YANG data modeling (`ietf-interfaces` & `ietf-ip`)**, and the **Webex Teams REST API**, the app automates configuration updates, verifies results, and notifies L1/L2 support teams.

---

## Operational Workflow (5 Steps)

1. **Verify Current State:** Fetch and display the router's `running-config` (filtered to `ietf-interfaces`) before changes.
2. **Apply 3 Configuration Changes:** Push 3 non-disruptive interface updates via NETCONF `<edit-config>`:
   - Update the description on `GigabitEthernet1` (`Updated via L1 SE Automation`).
   - Create and enable `Loopback99` with IPv4 `10.99.99.1 / 255.255.255.0`.
   - Create and enable `Loopback100` with description `L1 SE Automated Loopback`.
3. **Verify Changes:** Confirm the `<ok/>` NETCONF RPC reply and assert that the new values exist in the parsed XML.
4. **Verify New State:** Fetch and display the updated `running-config`.
5. **Notify Team:** Post a summary notification to the Webex L1 & L2 SE Teams space.

---

## Prerequisites & Setup

### 1. Target Router (Cisco DevNet Always-On Sandbox)
1. Sign in at [Cisco DevNet Sandbox](https://developer.cisco.com/sandbox) and launch **Catalyst 8000v Always On**.
2. Once **Active**, copy your generated **Username**, **Password**, and **Host** (`devnetsandboxiosxec8k.cisco.com`, NETCONF port `830`).
3. *Sandbox Rule:* Do not modify `GigabitEthernet1`'s IP address or shut it down.

### 2. Local Environment Setup
Clone the repository and run the following commands from the **project root** (`devasc-activity5/`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Configure Environment Variables
Copy `.env.example` to `.env` in the project root (never commit `.env` to GitHub) and fill in your credentials:

```env
ROUTER_HOST=devnetsandboxiosxec8k.cisco.com
ROUTER_PORT=830
ROUTER_USER=your_generated_username
ROUTER_PASS='your_generated_password'

WEBEX_TOKEN=your_webex_personal_access_token
WEBEX_ROOM_ID=your_webex_room_id
```

> **Note:** Wrap `ROUTER_PASS` in single quotes (`'...'`) if your generated password contains special characters like `#` or `$`.

### 4. Run Standalone NETCONF Test
```powershell
python netconf_manager.py
```

---

## Team Work Division & Tasks

| Member | Role | Primary Files | Key Tasks |
| :--- | :--- | :--- | :--- |
| **Karl** | NETCONF & YANG Lead | `netconf_manager.py`, `.gitignore`, `requirements.txt`, `.env.example` | Set up repository and dependencies, validate port `830` connectivity and YANG capabilities (`ietf-interfaces`, `ietf-ip`), and implement `get_running_config()` and `apply_config_changes()`. |
| **Jarvey** | L1 SE App & Verification Lead | `main.py` | Build the L1 SE CLI (or web) interface, wire the 5-step operational workflow, validate operator inputs, parse post-change XML with `xmltodict` to print `PASS/FAIL` checks, and trigger Webex notifications. |
| **Remiel** | Webex API & Presentation Lead | `webex_notifier.py`, Presentation Deck | Create the Webex Space and retrieve `WEBEX_TOKEN` / `WEBEX_ROOM_ID`, build `send_webex_notification()`, assist with end-to-end testing, and assemble the final presentation slides. |
| **Glenn** | Documentation & Rubric Lead | `Project_Activity_5_Rubric.docx` | Document the 3 chosen changes and rationale, update team roles and strategy, collect before/after outputs and Webex screenshots, and compile the technical and team reflections. |

---

## Development Log & Technical Feedback

Issues encountered and resolved during initial NETCONF setup and testing (useful for the Activity 5 reflection):

* **File Placement Inside `.venv/`:** Configuration files (`.env`, `.env.example`, `.gitignore`, `requirements.txt`) were initially created inside `.venv/` instead of the project root, causing `pip install -r requirements.txt` to fail with `No such file or directory`. Moving them to the root resolved the issue.
* **Special Characters in `.env` Passwords:** DevNet Sandbox generated passwords containing `#` and `^`. Wrapping `ROUTER_PASS` in single quotes prevented `python-dotenv` from truncating the password at `#`.
* **NETCONF `<filter>` Subtree Error:** Passing `<filter>...</filter>` inside the XML string caused IOS-XE to return `RPCError: bad-element <filter>` because `ncclient` automatically wraps subtree filters. Removing the outer `<filter>` tag and passing `filter=("subtree", netconf_filter)` fixed the query.
* **Verified Sandbox Run:** Confirmed `{'ietf-interfaces': True, 'ietf-ip': True}` capabilities, received `<ok/>` on `<edit-config>`, and verified all 3 interface changes in the post-change `running-config`.