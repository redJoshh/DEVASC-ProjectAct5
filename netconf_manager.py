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


def check_yang_capabilities(session=None):
    """Verify the router advertises ietf-interfaces and ietf-ip YANG models."""
    if session is None:
        with connect_device() as m:
            return check_yang_capabilities(session=m)

    caps = list(session.server_capabilities)
    return {
        "ietf-interfaces": any("ietf-interfaces" in c for c in caps),
        "ietf-ip": any("ietf-ip" in c for c in caps),
    }


def get_running_config(session=None):
    """Fetch the current running-config filtered to ietf-interfaces as pretty XML."""
    if session is None:
        with connect_device() as m:
            return get_running_config(session=m)

    netconf_filter = """
    <interfaces xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces"/>
    """
    reply = session.get_config(source="running", filter=("subtree", netconf_filter))
    return xml.dom.minidom.parseString(reply.xml).toprettyxml(indent="  ")


def apply_config_changes(
    target_iface="GigabitEthernet3",
    desc_1="Updated via L1 SE Automation",
    lo99_name="Loopback99",
    lo99_ip="10.99.99.1",
    lo99_mask="255.255.255.0",
    lo100_name="Loopback100",
    lo100_desc="L1 SE Automated Loopback",
    session=None,
):
    """Apply 3 non-disruptive running-config changes via NETCONF <edit-config>."""
    if session is None:
        with connect_device() as m:
            return apply_config_changes(
                target_iface, desc_1, lo99_name, lo99_ip, lo99_mask, lo100_name, lo100_desc, session=m
            )

    target_type = (
        "ianaift:softwareLoopback"
        if target_iface.lower().startswith("loopback")
        else "ianaift:ethernetCsmacd"
    )

    netconf_payload = f"""
    <config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
        <interfaces xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces">
            <interface>
                <name>{target_iface}</name>
                <description>{desc_1}</description>
                <type xmlns:ianaift="urn:ietf:params:xml:ns:yang:iana-if-type">{target_type}</type>
            </interface>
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
            <interface>
                <name>{lo100_name}</name>
                <description>{lo100_desc}</description>
                <type xmlns:ianaift="urn:ietf:params:xml:ns:yang:iana-if-type">ianaift:softwareLoopback</type>
                <enabled>true</enabled>
            </interface>
        </interfaces>
    </config>
    """

    reply = session.edit_config(target="running", config=netconf_payload)
    return reply.xml


if __name__ == "__main__":
    with connect_device() as m:
        print("1. Checking YANG capabilities...")
        print(check_yang_capabilities(session=m))

        print("\n2. Fetching running-config BEFORE changes...")
        print(get_running_config(session=m))

        print("\n3. Applying 3 configuration changes...")
        rpc_reply = apply_config_changes(session=m)
        print("RPC Reply:", rpc_reply)

        print("\n4. Fetching running-config AFTER changes...")
        print(get_running_config(session=m))