#!/usr/bin/env python3
"""Push steps to one phone:

    python3 push.py <phone> <steps>
"""
import sys
import urllib.error
import urllib.request

import cloud


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    name, steps = sys.argv[1:]
    try:
        base = cloud.worker_url()
    except ValueError as error:
        sys.exit(str(error))
    request = urllib.request.Request(
        f"{base}/phones/{name}/steps",
        data=steps.encode(),
        # Cloudflare turns away Python's default User-Agent (error 1010), so name ourselves.
        headers={"Authorization": f"Bearer {cloud.admin_token()}", "User-Agent": "health-steps-push"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            print(f"{name}: {reply.read().decode()} steps waiting")
    except urllib.error.HTTPError as error:
        with error:
            sys.exit(f"Refused ({error.code}): {error.read().decode() or 'check the phone name'}")


if __name__ == "__main__":
    main()
