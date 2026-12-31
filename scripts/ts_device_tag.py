#!/usr/bin/env python3
"""Set the tags of a tailnet device by hostname (INFRA-2494).

Needed because our auth-key OAuth client can only mint tag:k8s keys, while
the proxy device must sit outside the ACL wildcard (tag:k8s is open to the
whole tailnet) so only tag:muse reaches it. The ACL policy declares the new
tag owned by tag:k8s (see docs/runbook-1password-connect.md), which lets this
client (scope devices:core:write) move the device to it after joining.

Credentials are read from files (mode 0600), never from argv, reusing the
helpers of ts_mint_authkey.py:
  TS_ACL_OAUTH_CLIENT_ID / TS_ACL_OAUTH_CLIENT_SECRET
or TS_ACL_OAUTH_ID_FILE (default /home/dibanez/k8s/.ts-oauth-acl-id) and
TS_ACL_OAUTH_SECRET_FILE (default /home/dibanez/k8s/.ts-oauth-acl-secret).
Tailnet slug: TS_TAILNET_SLUG (default e-dani.com).

Usage:
  ts_device_tag.py <hostname> <tag> [<tag> ...]

Example (after the onepassword-connect-tailnet pod first joins):
  scripts/ts_device_tag.py onepassword-connect tag:onepassword-connect
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse

from ts_acl_policy import api
from ts_mint_authkey import access_token, log, read_cred


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("usage: ts_device_tag.py <hostname> <tag> [<tag> ...]")
    hostname, tags = sys.argv[1], sys.argv[2:]
    for tag in tags:
        if not tag.startswith("tag:"):
            raise SystemExit(f"tag must start with 'tag:': {tag!r}")

    slug = os.environ.get("TS_TAILNET_SLUG", "e-dani.com")
    tok = access_token(
        read_cred("TS_ACL_OAUTH_CLIENT_ID", "TS_ACL_OAUTH_ID_FILE", "/home/dibanez/k8s/.ts-oauth-acl-id"),
        read_cred("TS_ACL_OAUTH_CLIENT_SECRET", "TS_ACL_OAUTH_SECRET_FILE", "/home/dibanez/k8s/.ts-oauth-acl-secret"),
    )

    devices = json.loads(api("GET", f"/tailnet/{urllib.parse.quote(slug)}/devices", tok))["devices"]
    matches = [d for d in devices if d.get("hostname") == hostname]
    if not matches:
        raise SystemExit(f"no device with hostname {hostname!r} in tailnet {slug}")

    # If a stale duplicate shares the hostname (empty state + same TS_HOSTNAME),
    # retag the most recently seen one.
    dev = max(matches, key=lambda d: d.get("lastSeen") or "")
    if len(matches) > 1:
        log(f"{len(matches)} devices named {hostname!r}; retagging {dev['id']} (latest lastSeen)")

    api("POST", f"/device/{dev['id']}/tags", tok,
        json.dumps({"tags": tags}).encode(), "application/json")
    log(f"device {hostname!r} ({dev['id']}): {dev.get('tags')} -> {tags}")


if __name__ == "__main__":
    main()
