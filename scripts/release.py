"""Puts a new version of SAM on Azure, and goes back to the old one if it doesn't start.

    python scripts/release.py test ghcr.io/someone/sam-bot:<commit>

`test` is the test bot and `live` is the main bot. GitHub runs this after every change that passes
the tests. Sign in first with `az login`. It never sees SAM's keys, which stay in Azure.
"""

import json
import shutil
import subprocess
import sys
import time
import urllib.request

WAIT_SECONDS = 180


def az(*command: str) -> dict:
    run = subprocess.run(
        [
            shutil.which("az") or "az",
            "containerapp",
            *command,
            "--output",
            "json",
            "--only-show-errors",
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if run.returncode:
        raise RuntimeError(run.stderr.rpartition("ERROR: ")[2].strip())  # without the spinner
    return json.loads(run.stdout)


def health(address: str) -> dict:
    try:
        with urllib.request.urlopen(address, timeout=30) as reply:
            return json.load(reply)
    except (OSError, ValueError):  # not up yet
        return {}


def switch(app: list[str], image: str, address: str) -> bool:
    """Starts this image, and waits until SAM says it is the version running."""
    try:
        az("update", *app, "--image", image)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"Azure refused it: {error}")
        return False
    version = image.rpartition(":")[2]
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        if health(address).get("version") == version:
            return True
        time.sleep(5)
    print("It didn't start in time.")
    return False


def release(stage: str, image: str) -> bool:
    app = ["--name", f"sam-{stage}", "--resource-group", f"sam-{stage}"]
    now = az("show", *app)["properties"]
    old = now["template"]["containers"][0]["image"]
    address = f"https://{now['configuration']['ingress']['fqdn']}/health"
    print(f"{stage}: {old.rpartition(':')[2][:7]} -> {image.rpartition(':')[2][:7]}", flush=True)
    if switch(app, image, address):
        print(f"{stage}: the new version is running.")
        return True
    back = switch(app, old, address)
    print(f"{stage}: {'went back to the old version' if back else 'THE OLD VERSION FAILED TOO'}.")
    return False


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("test", "live"):
        raise SystemExit(__doc__)
    sys.exit(0 if release(*sys.argv[1:]) else 1)
