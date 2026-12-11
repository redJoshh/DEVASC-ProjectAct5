"""
NETCONF & YANG Manager for DEVASC Project Activity 5.
Handles connecting to an IOS-XE router over port 830, reading the running-config
(filtered to ietf-interfaces), and pushing 3 configuration changes via <edit-config>.
"""
import os
import xml.dom.minidom
from ncclient import manager
from dotenv import load_dotenv

load_dotenv()


def connect_device():
    """Open and return an ncclient NETCONF session using .env credentials."""
    host = os.getenv("ROUTER_HOST")
    port = int(os.getenv("ROUTER_PORT", 830))
    username = os.getenv("ROUTER_USER")
    password = os.getenv("ROUTER_PASS")

    if not all([host, username, password]):
        raise ValueError("Missing ROUTER_HOST, ROUTER_USER, or ROUTER_PASS in .env")

    return manager.connect(
        host=host,
        port=port,
        username=username,
        password=password,
        hostkey_verify=False,
        device_params={"name": "iosxe"},
        allow_agent=False,
        look_for_keys=False,
        timeout=30,
    )


def check_yang_capabilities():
    """Verify the router advertises ietf-interfaces and ietf-ip YANG models."""
    with connect_device() as m:
        caps = list(m.server_capabilities)
        has_interfaces = any("ietf-interfaces" in c for c in caps)
        has_ip = any("ietf-ip" in c for c in caps)
        return {
            "ietf-interfaces": has_interfaces,
            "ietf-ip": has_ip,
        }


def get_running_config():
    """Fetch the current running-config filtered to ietf-interfaces as pretty XML."""
    netconf_filter = """
    <interfaces xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces"/>
    """
    with connect_device() as m:
        reply = m.get_config(source="running", filter=("subtree", netconf_filter))
        return xml.dom.minidom.parseString(reply.xml).toprettyxml(indent="  ")


def apply_config_changes(
    target_iface="GigabitEthernet1",
    desc_1="Updated via L1 SE Automation",
    lo99_name="Loopback99",
    lo99_ip="10.99.99.1",
    lo99_mask="255.255.255.0",
    lo100_name="Loopback100",
    lo100_desc="L1 SE Automated Loopback",
):
    """
    Apply 3 non-disruptive running-config changes via NETCONF <edit-config>:
      1. Update the description on an existing interface (default: GigabitEthernet1)
      2. Create/configure a new Loopback interface with an IPv4 address & mask
      3. Configure & enable a second Loopback interface with a custom description
    """
    # Use ethernetCsmacd for physical GigabitEthernet interfaces, softwareLoopback for Loopbacks
    target_type = (
        "ianaift:softwareLoopback"
        if target_iface.lower().startswith("loopback")
        else "ianaift:ethernetCsmacd"
    )

    netconf_payload = f"""
    <config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
        <interfaces xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces">
            <!-- Change 1: Update description on existing interface -->
            <interface>
                <name>{target_iface}</name>
                <description>{desc_1}</description>
                <type xmlns:ianaift="urn:ietf:params:xml:ns:yang:iana-if-type">{target_type}</type>
            </interface>

            <!-- Change 2: Create/configure Loopback with IPv4 address -->
            <interface>
                <name>{lo99_name}</name>
                <description>Provisioned by L1 SE Automation</description>
                <type xmlns:ianaift="urn:ietf:params:xml:ns:yang:iana-if-type">ianaift:softwareLoopback</type>
                <enabled>true</enabled>
                <ipv4 xmlns="urn:ietf:params:xml:ns:yang:ietf-ip">
                    <address>
                        <ip>{lo99_ip}</ip>
                        <netmask>{lo99_mask}</netmask>
                    </address>
                </ipv4>
            </interface>

            <!-- Change 3: Update description and enable second Loopback -->
            <interface>
                <name>{lo100_name}</name>
                <description>{lo100_desc}</description>
                <type xmlns:ianaift="urn:ietf:params:xml:ns:yang:iana-if-type">ianaift:softwareLoopback</type>
                <enabled>true</enabled>
            </interface>
        </interfaces>
    </config>
    """

    with connect_device() as m:
        reply = m.edit_config(target="running", config=netconf_payload)
        return reply.xml


if __name__ == "__main__":
    print("1. Checking YANG capabilities...")
    print(check_yang_capabilities())

    print("\n2. Fetching running-config BEFORE changes...")
    print(get_running_config())

    print("\n3. Applying 3 configuration changes...")
    rpc_reply = apply_config_changes()
    print("RPC Reply:", rpc_reply)

    print("\n4. Fetching running-config AFTER changes...")
    print(get_running_config())