#!/usr/bin/env python3
"""Install, remove or inspect the macOS login job that runs check.py.

    python3 agent.py install | remove | status
"""
import os
import plistlib
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LABEL = "com.pco-lyrics-check"
PLIST = os.path.expanduser("~/Library/LaunchAgents/%s.plist" % LABEL)
LOG = os.path.expanduser("~/Library/Logs/pco-lyrics-check.log")
PY = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
DOMAIN = "gui/%d" % os.getuid()


def status():
    loaded = subprocess.call(["launchctl", "print", "%s/%s" % (DOMAIN, LABEL)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    return {"installed": os.path.exists(PLIST), "loaded": loaded, "log": LOG}


def install():
    os.makedirs(os.path.dirname(PLIST), exist_ok=True)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    plist = {
        "Label": LABEL,
        "ProgramArguments": [PY, "-I", os.path.join(HERE, "check.py"), "--auto"],
        "RunAtLoad": True,
        # the status page server is started by the check and must outlive it
        "AbandonProcessGroup": True,
        "StandardOutPath": LOG,
        "StandardErrorPath": LOG,
    }
    with open(PLIST, "wb") as f:
        plistlib.dump(plist, f)
    subprocess.call(["launchctl", "bootout", DOMAIN, PLIST], stderr=subprocess.DEVNULL)
    subprocess.check_call(["launchctl", "bootstrap", DOMAIN, PLIST])


def remove():
    subprocess.call(["launchctl", "bootout", DOMAIN, PLIST], stderr=subprocess.DEVNULL)
    if os.path.exists(PLIST):
        os.remove(PLIST)


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action == "install":
        install()
        print("Installed login job %s" % LABEL)
    elif action == "remove":
        remove()
        print("Removed login job %s" % LABEL)
    elif action == "status":
        print(status())
    else:
        sys.exit(__doc__)
