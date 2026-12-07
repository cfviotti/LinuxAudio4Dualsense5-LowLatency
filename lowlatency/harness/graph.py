"""Read PipeWire graph state without changing system settings."""

import json
import re
import subprocess
import time

from device import SENDER_INSTANCE


DECK_JACK = re.compile(r"alsa_output\.[A-Za-z0-9_.-]+\.HiFi__Headphones__sink\Z")
USB_EDGE = "alsa_output.usb-Sony_Interactive_Entertainment_DualSense_Edge_Wireless_Controller-"


def command(*args):
    return subprocess.check_output(args, text=True, timeout=6).strip()


def graph():
    return json.loads(command("pw-dump"))


def node(rows, name):
    matches = [row for row in rows if row["type"] == "PipeWire:Interface:Node"
               and row["info"]["props"].get("node.name") == name]
    return matches[0] if len(matches) == 1 else None


def driver_id(row):
    props = row["info"]["props"]
    value = props.get("node.driver-id")
    return int(value) if value is not None else row["id"] if props.get("node.driver") is True else None


def active_samples(text):
    for line in text.splitlines():
        if match := re.match(r"^\s*R\s+(\d+)\s+(\d+)\s+(\d+)\s+", line):
            yield tuple(map(int, match.groups()))


def wait_for(predicate, seconds=3):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(.05)
    raise RuntimeError("The probe or its exact audio links did not become ready.")


def stop(proc):
    if proc is None:
        return
    if proc.poll() is None:
        proc.terminate()
    try:
        proc.wait(timeout=1)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=1)


def verify_sender_output(rows, name, instance):
    target = node(rows, name)
    if instance is None or target is None or target["info"]["props"].get(SENDER_INSTANCE) != instance:
        raise RuntimeError("The LowLatency Bluetooth output changed during probe setup or playback.")


def targets(bluetooth_sink, *, route, sender_instance=None):
    sinks = json.loads(command("pactl", "-f", "json", "list", "sinks"))
    candidates = [sink["name"] for sink in sinks if DECK_JACK.fullmatch(sink.get("name", ""))
                  and any(port.get("name") == sink.get("active_port") and port.get("availability") == "available"
                          for port in sink.get("ports", ()))]
    if len(candidates) != 1:
        raise ValueError("Connect the Deck branch to the Deck headphone jack.")
    if route == "bluetooth":
        output = bluetooth_sink
    elif route == "usb":
        usb_outputs = [sink["name"] for sink in sinks if sink.get("name", "").startswith(USB_EDGE)]
        if not usb_outputs:
            raise ValueError("Connect the Edge by USB and wait for the native Edge output to appear in SteamOS.")
        output = usb_outputs[0] if len(usb_outputs) == 1 else command("pactl", "get-default-sink")
        if output not in usb_outputs:
            raise ValueError("More than one native Edge output is available. Select the intended one in SteamOS.")
    else:
        output = command("pactl", "get-default-sink")
        if output != bluetooth_sink and not output.startswith(USB_EDGE):
            raise ValueError("Choose a probe output in Harness or select an Edge headphone output in SteamOS.")
    matches = [sink for sink in sinks if sink["name"] == output]
    if len(matches) != 1:
        raise ValueError("The probe's Edge output is unavailable.")
    if output == bluetooth_sink:
        properties = matches[0].get("properties")
        if sender_instance is None or not isinstance(properties, dict) or properties.get(SENDER_INSTANCE) != sender_instance:
            raise ValueError("Wait for Playback to confirm the LowLatency Bluetooth headphone output, then start the probe again.")
    return candidates[0], output
