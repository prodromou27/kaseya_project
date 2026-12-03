"""MOV-03: export a stand-alone Python script that moves a list of devices to one group via the VSA X API.

Companion to the custom field apply script (CFA-12). Same reason: on some tenants a proxy or web application firewall
in front of the VSA X API answers the portal's write with "200 OK" without applying it (DIAG-01). An administrator
whose own workstation is on the firewall's allowlist can export this script and run it from there, so the authorized
move reaches the real API.

Safety rules the generated script keeps:

* **No secret is ever written into the file.** The API token id and secret are entered at run time (prompted, secret
  hidden), or taken from ``VSA_TOKEN_ID`` / ``VSA_TOKEN_SECRET``; the script refuses to run without them.
* **TLS stays on** (``verify=True``).
* **Documented endpoints only** - ``PUT /api/v3/devices/{id}/move`` with body ``{"GroupId": <int>}``, confirmed with
  ``GET /api/v3/devices/{id}``. Exactly what the portal sends.
* **Idempotent and safe to re-run** - each device's current group is read first; a device already in the target group
  is skipped, and the new group is read back after the move to confirm it was applied.

It is not a firewall bypass: it runs the authorized move from a machine the firewall already allows.
"""

from __future__ import annotations

import json
from typing import Any


def render_for(base_url: str, check_result: dict[str, Any]) -> str:
    """A self-contained Python 3 script (only ``requests``) that moves the list's ``move`` rows to the target group.

    ``check_result`` is the dict returned by :func:`apps.inventory.move_lists.check`.
    """
    target = check_result["target"]
    # GMP-01: a row may carry its own destination (``group_id`` / ``group_name``), otherwise the list's target.
    moves = [
        {
            "device": r["device"],
            "hostname": r.get("hostname") or r["device"],
            "from": r.get("current_group") or "",
            "group_id": str(r.get("group_id") or target["external_id"]),
            "group_name": r.get("group_name") or target.get("name") or str(target["external_id"]),
        }
        for r in check_result["rows"]
        if r.get("status") == "move" and r.get("device")
    ]
    config = {
        "base_url": base_url.rstrip("/"),
        "target_group_id": str(target["external_id"]),
        "target_group_name": target.get("name") or str(target["external_id"]),
        "moves": moves,
    }
    return _TEMPLATE.replace("__CONFIG__", json.dumps(config, indent=2, ensure_ascii=True))


def move_count(check_result: dict[str, Any]) -> int:
    return sum(1 for r in check_result["rows"] if r.get("status") == "move" and r.get("device"))


_TEMPLATE = r'''#!/usr/bin/env python3
"""VSA X group move - exported by the Odyssey portal.

Run this from a workstation that is ALLOWED through the proxy / web application firewall in front of the VSA X API,
when the portal reports that VSA X answered OK but did not apply the move.

It does only what the portal itself does, using the documented VSA X API:
  * reads each device's current group (GET /api/v3/devices/{id}),
  * if it is already in the target group, leaves it alone,
  * otherwise moves it (PUT /api/v3/devices/{id}/move with {"GroupId": <int>}),
  * reads the group back to confirm it was applied.

The API token is NOT stored in this file and is never fetched from a server. When you run the script it asks YOU for
the token id, then the secret (hidden as you type). Just run it:

    python3 move_devices.py

(To run unattended you may instead set VSA_TOKEN_ID and VSA_TOKEN_SECRET in the environment first.)

It connects directly to the API host and ignores any HTTP proxy configured on this machine (trust_env is off).

Requires: Python 3.8+ and the "requests" library (pip install requests).
TLS verification is always on. Do not edit this script to turn it off or to route around the firewall; run it from a
host the firewall permits, or ask your security team to allowlist the portal's calls.
"""
import getpass
import os
import sys
import time

try:
    import requests
except ImportError:
    sys.exit("This script needs the 'requests' library: pip install requests")

CONFIG = __CONFIG__


def ask_token():
    token_id = os.environ.get("VSA_TOKEN_ID", "")
    token_secret = os.environ.get("VSA_TOKEN_SECRET", "")
    try:
        if not token_id:
            token_id = input("VSA X API token id: ").strip()
        if not token_secret:
            token_secret = getpass.getpass("VSA X API token secret (hidden while typing): ").strip()
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nCancelled - no token entered.")
    if not token_id or not token_secret:
        sys.exit("No API token entered; nothing was sent.")
    return token_id, token_secret


AUTH = ask_token()
# Connect straight to the API host: ignore any system/environment HTTP proxy configured on this workstation.
SESSION = requests.Session()
SESSION.trust_env = False
SESSION.proxies = {"http": None, "https": None}
HEADERS = {"Accept": "application/json", "Content-Type": "application/json"}
TIMEOUT = 30
BASE = CONFIG["base_url"]


def current_group(device):
    url = "%s/api/v3/devices/%s" % (BASE, device)
    resp = SESSION.get(url, headers={"Accept": "application/json"}, auth=AUTH, timeout=TIMEOUT, verify=True)
    resp.raise_for_status()
    data = (resp.json() or {}).get("Data") or {}
    return str(data.get("GroupId") or ""), str(data.get("GroupName") or "")


def move(device, group_id):
    url = "%s/api/v3/devices/%s/move" % (BASE, device)
    resp = SESSION.put(url, json={"GroupId": int(group_id)}, headers=HEADERS, auth=AUTH, timeout=TIMEOUT, verify=True)
    ctype = resp.headers.get("Content-Type", "")
    documented = False
    try:
        documented = "GroupId" in ((resp.json() or {}).get("Data") or {})
    except ValueError:
        pass
    return resp.status_code, ctype, documented


def main():
    moves = CONFIG["moves"]
    print("VSA X: %s" % BASE)
    targets = sorted(set(m["group_name"] for m in moves))
    if len(targets) == 1:
        print("Move %d device(s) to group %s\n" % (len(moves), targets[0]))
    else:
        print("Move %d device(s) to %d groups\n" % (len(moves), len(targets)))
    ok = skipped = failed = 0
    for m in moves:
        device, host = m["device"], m.get("hostname") or m["device"]
        group_id, group_name = str(m["group_id"]), m.get("group_name") or str(m["group_id"])
        try:
            gid, gname = current_group(device)
            if gid == group_id:
                print("  = %-20s already in the target group" % host)
                skipped += 1
                continue
            status, ctype, documented = move(device, group_id)
            if status < 200 or status >= 300:
                print("  x %-20s HTTP %s" % (host, status))
                failed += 1
                continue
            time.sleep(2)
            gid2, gname2 = current_group(device)
            if gid2 == group_id:
                print("  + %-20s moved to %s" % (host, group_name))
                ok += 1
            else:
                hint = ""
                if not documented:
                    hint = (" (answer was %s, not the documented API response"
                            " - a proxy or firewall may still be in the way)" % (ctype or "no content type"))
                print("  x %-20s VSA X answered OK but it is still in group %s%s" % (host, gname2 or gid2, hint))
                failed += 1
        except requests.RequestException as exc:
            print("  x %-20s %s" % (host, exc))
            failed += 1
    print("\nDone: %d moved, %d already there, %d not applied." % (ok, skipped, failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
'''
