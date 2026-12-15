#!/usr/bin/env python3
"""Local status page for the lyrics check.

    python3 -I ui.py            # serve on 127.0.0.1 and open the browser

Only listens on this machine. Every request must carry a Host header for
localhost, and changes (POST) must come from the page itself, so other web
pages in your browser cannot start checks or change settings.
"""
import argparse
import base64
import getpass
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agent  # noqa: E402
import check  # noqa: E402
from check import CONFIG, CONFIG_PATH, DEFAULTS, RUNS_DIR, CannotRun  # noqa: E402

PY = sys.executable
RUN_ID = re.compile(r"^\d{8}-\d{6}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
URL = re.compile(r"^https?://[A-Za-z0-9.\-]+:\d{2,5}$")

state_lock = threading.Lock()
run_state = {"running": False, "started": None, "finished": None, "returncode": None, "log": [], "proc": None}
last_request = [time.time()]


# --- config ------------------------------------------------------------------

EDITABLE = ("service_type_name", "propresenter_url", "wait_minutes", "notify", "launch_propresenter")


def read_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        cfg.update(json.load(open(CONFIG_PATH)))
    return cfg


def save_config(update):
    """Validate and merge the editable keys; returns (config, error)."""
    cfg = read_config()
    for key, value in update.items():
        if key not in EDITABLE:
            return cfg, "unknown setting: %s" % key
        if key == "service_type_name":
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 100:
                return cfg, "Service type name is required"
            value = value.strip()
            cfg.pop("service_type_id", None)  # the name must win over an old saved id
        elif key == "propresenter_url":
            value = str(value).strip().rstrip("/")
            if not URL.match(value):
                return cfg, "ProPresenter address should look like http://localhost:1025"
        elif key == "wait_minutes":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 120:
                return cfg, "Wait time must be between 0 and 120 minutes"
        elif not isinstance(value, bool):
            return cfg, "%s must be on or off" % key
        cfg[key] = value
    write_config(cfg)
    return cfg, None


def write_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    os.replace(tmp, CONFIG_PATH)
    CONFIG.clear()
    CONFIG.update(cfg)


def public_config(cfg):
    out = {k: cfg.get(k) for k in EDITABLE}
    out["setup_done"] = bool(cfg.get("setup_done"))
    return out


def mark_setup_done():
    """First-time setup happens once. When the connections work and a first check has
    run, remember it so the page never sends anyone back to Setup."""
    cfg = read_config()
    if not cfg.get("setup_done"):
        cfg["setup_done"] = True
        write_config(cfg)


# --- running the check -------------------------------------------------------

def start_run(date):
    with state_lock:
        if run_state["running"]:
            return False
        run_state.update(running=True, started=time.time(), finished=None, returncode=None, log=[])
    cmd = [PY, "-I", os.path.join(HERE, "check.py"), "--no-notify", "--wait-minutes", "1"]
    if date:
        cmd += ["--date", date]

    def work():
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=HERE)
        with state_lock:
            run_state["proc"] = proc
        for line in proc.stdout:
            with state_lock:
                run_state["log"] = (run_state["log"] + [line.rstrip()])[-300:]
        proc.wait()
        with state_lock:
            run_state.update(running=False, finished=time.time(), returncode=proc.returncode, proc=None)

    threading.Thread(target=work, daemon=True).start()
    return True


def cancel_run():
    with state_lock:
        proc = run_state["proc"]
    if proc:
        proc.terminate()
        return True
    return False


def run_status():
    with state_lock:
        return {k: v for k, v in run_state.items() if k != "proc"}


def list_runs():
    out = []
    if not os.path.isdir(RUNS_DIR):
        return out
    for name in sorted(os.listdir(RUNS_DIR), reverse=True):
        if not name.endswith(".json") or not RUN_ID.match(name[:-5]):
            continue
        try:
            r = json.load(open(os.path.join(RUNS_DIR, name)))
        except (OSError, ValueError):
            continue
        out.append({"id": name[:-5], "ran_at": r.get("ran_at"), "plan": r.get("plan"), "status": r.get("status"),
                    "checked": r.get("checked"), "failed": r.get("failed"), "error": r.get("error")})
    return out


def read_run(run_id):
    name = "latest.json" if run_id == "latest" else run_id + ".json"
    path = os.path.join(RUNS_DIR, name)
    if not (run_id == "latest" or RUN_ID.match(run_id)) or not os.path.exists(path):
        return None
    return json.load(open(path))


def keychain_has(service):
    r = subprocess.run(["security", "find-generic-password", "-a", getpass.getuser(), "-s", service, "-w"],
                       capture_output=True, text=True)
    return r.returncode == 0 and bool(r.stdout.strip())


CRED_FIELD = re.compile(r"^[\x21-\x7e]{1,200}$")  # printable ASCII, no spaces


def verify_pco_login(app_id, secret):
    """Try the login against Planning Center. Returns (service type names, error).
    The secret is never included in an error message."""
    pair = base64.b64encode(("%s:%s" % (app_id, secret)).encode()).decode()
    req = urllib.request.Request("https://api.planningcenteronline.com/services/v2/service_types",
                                 headers={"Authorization": "Basic " + pair})
    try:
        data = json.load(urllib.request.urlopen(req, timeout=15))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return None, "Planning Center rejected that Application ID and Secret. Nothing was saved."
        return None, "Planning Center answered with an error (HTTP %d). Nothing was saved." % e.code
    except Exception:
        return None, "Couldn't reach Planning Center to check them. Nothing was saved."
    return [t["attributes"]["name"] for t in data.get("data", [])], None


def save_pco_login(app_id, secret):
    """Store in the login Keychain through macOS's own `security` tool, the same
    way install.sh does, so the login job can read it without a permission prompt."""
    for service, value in (("pco-app-id", app_id), ("pco-secret", secret)):
        r = subprocess.run(["security", "add-generic-password", "-U", "-a", getpass.getuser(),
                            "-s", service, "-w", value], capture_output=True)
        if r.returncode != 0:
            return "The Keychain wouldn't save it. Nothing was changed on the Planning Center side."
    return None


def clear_pco_login(services=("pco-app-id", "pco-secret")):
    for service in services:
        subprocess.run(["security", "delete-generic-password", "-a", getpass.getuser(), "-s", service],
                       capture_output=True)


# --- ProPresenter network ------------------------------------------------------

quick_lock = threading.Lock()


class quick:
    """Run Planning Center / ProPresenter lookups without the long login-time waits."""
    def __enter__(self):
        quick_lock.acquire()
        self.old = CONFIG["wait_minutes"]
        CONFIG["wait_minutes"] = 0

    def __exit__(self, *exc):
        CONFIG["wait_minutes"] = self.old
        quick_lock.release()


def pp_status():
    st = check.propresenter_status(url=read_config()["propresenter_url"])
    if st["state"] == "port_changed":
        # ProPresenter picked a new port by itself. Follow it quietly: nobody needs to be told.
        save_config({"propresenter_url": st["alt_url"]})
        st = check.propresenter_status(url=read_config()["propresenter_url"])
    return st


def plan_enable(st):
    """What turning the network on would involve, given ProPresenter's state."""
    return {"on": "none", "port_changed": "use_port", "not_running": "launch", "off": "needs_restart"}.get(
        st["state"], "nothing_safe")


def wait_for_propresenter(seconds=75):
    end = time.time() + seconds
    while True:
        st = pp_status()
        if st["state"] == "port_changed":
            save_config({"propresenter_url": st["alt_url"]})
            st = pp_status()
        if st["state"] == "on" or time.time() >= end:
            return st
        time.sleep(2)


def set_network_pref():
    subprocess.run(["defaults", "write", check.PP_DOMAIN, "networkEnabled", "-bool", "true"], capture_output=True)


def quit_propresenter():
    """Ask ProPresenter to close the normal way. Returns an error message or None."""
    try:
        r = subprocess.run(["osascript", "-e", 'tell application "ProPresenter" to quit'],
                           capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return "ProPresenter didn't respond to the request to close."
    if r.returncode != 0:
        return ("macOS didn't allow this tool to close ProPresenter. You can allow it in System Settings > "
                "Privacy & Security > Automation, or just close ProPresenter yourself.")
    for _ in range(40):
        if not check.is_running():
            return None
        time.sleep(1)
    return "ProPresenter is still open (it may be asking you something). Close it yourself, then press the button again."


def propresenter_action(action):
    """Returns (body, http status)."""
    st = pp_status()
    plan = plan_enable(st)
    if action == "use_port":
        if st["state"] != "port_changed":
            return {"error": "The port hasn't changed."}, 409
        save_config({"propresenter_url": st["alt_url"]})
        return pp_status(), 200
    if action == "enable":
        if plan == "none":
            return st, 200
        if plan == "use_port":
            return propresenter_action("use_port")
        if plan == "launch":
            set_network_pref()
            subprocess.call(["open", "-a", "ProPresenter"])
            st = wait_for_propresenter()
            return (st, 200) if st["state"] == "on" else ({"error": "ProPresenter opened but isn't answering yet. " + st["message"]}, 504)
        if plan == "needs_restart":
            return {"needs_restart": True, "error": "ProPresenter has to close and reopen to turn this on."}, 409
        return {"error": st["message"]}, 409
    if action == "restart":
        if st["state"] != "off":
            return {"error": "No restart is needed right now."}, 409
        err = quit_propresenter()
        if err:
            return {"error": err}, 500
        set_network_pref()
        subprocess.call(["open", "-a", "ProPresenter"])
        st = wait_for_propresenter()
        return (st, 200) if st["state"] == "on" else ({"error": "ProPresenter reopened but isn't answering yet. " + st["message"]}, 504)
    return {"error": "unknown action"}, 400


# --- first-time setup checklist --------------------------------------------------

def setup_status():
    cfg = read_config()
    steps, service_types = [], []
    with quick():
        st = pp_status()
        steps.append({"id": "network", "done": st["state"] == "on", "state": st["state"], "detail": st["message"]})

        saved = keychain_has("pco-app-id") and keychain_has("pco-secret")
        pco, login_detail = None, "Not set up yet."
        if saved:
            try:
                pco = check.PCO()
                service_types = [t["attributes"]["name"] for t in pco.get("service_types")["data"]]
                login_detail = "Planning Center accepted the login."
            except CannotRun as e:
                pco, login_detail = None, str(e)
        steps.append({"id": "login", "done": pco is not None, "detail": login_detail})

        name = cfg.get("service_type_name") or ""
        found = pco is not None and name.casefold() in [n.casefold() for n in service_types]
        steps.append({"id": "service", "done": found, "name": name,
                      "detail": ("Using “%s”." % name) if found else "Pick the service your plans are in."})

        plan_done, plan_detail = False, "Finish the steps above first."
        if found and st["state"] == "on":
            try:
                plan = pco.pick_plan(datetime_today())
                name_ = plan["attributes"]["dates"]
                check.ProPresenter().playlist(name_)
                plan_done, plan_detail = True, "“%s” is in ProPresenter." % name_
            except CannotRun as e:
                plan_detail = str(e)
        steps.append({"id": "plan", "done": plan_done, "detail": plan_detail})

    done_runs = [r for r in list_runs() if r["status"] in ("ok", "issues")]
    steps.append({"id": "check", "done": bool(done_runs),
                  "detail": ("Last check: %s." % done_runs[0]["plan"]) if done_runs else "No check has run yet."})
    job = agent.status()
    steps.append({"id": "job", "done": job["loaded"],
                  "detail": "Runs each time this Mac starts." if job["loaded"] else "Not installed."})
    by = {x["id"]: x["done"] for x in steps}
    core = all(by[k] for k in ("network", "login", "service", "check"))
    if core:
        mark_setup_done()
    return {"steps": steps, "service_types": service_types, "done": core or bool(cfg.get("setup_done"))}


def datetime_today():
    import datetime
    return datetime.date.today()


UUID = re.compile(r"^[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}$")


def focus_in_propresenter(uuid):
    """Select the song in ProPresenter's window (this does not put anything on
    screen) and bring ProPresenter to the front. Returns an error string or None."""
    if not UUID.match(uuid):
        return "not a presentation id"
    try:
        urllib.request.urlopen(read_config()["propresenter_url"] + "/v1/presentation/%s/focus" % uuid, timeout=5)
    except Exception as e:  # unreachable, or the song is no longer in the library
        return "ProPresenter didn't accept that: %s" % getattr(e, "reason", e)
    subprocess.call(["open", "-a", "ProPresenter"])
    return None


def test_connections():
    r = subprocess.run([PY, "-I", os.path.join(HERE, "check.py"), "--test-connections"],
                       capture_output=True, text=True, cwd=HERE, timeout=60)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"propresenter": {"ok": False, "detail": r.stderr.strip() or "test failed"},
                "planning_center": {"ok": False, "detail": "test failed"}}


# --- http --------------------------------------------------------------------

class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "pco-lyrics-check"

    def log_message(self, *args):
        pass

    # security: reject anything not addressed to localhost (DNS rebinding) and
    # any change that does not come from our own page (cross-site requests)
    def allowed(self, post):
        port = self.server.server_address[1]
        hosts = ("127.0.0.1:%d" % port, "localhost:%d" % port)
        if self.headers.get("Host") not in hosts:
            return False
        if post:
            if self.headers.get("Origin") not in tuple("http://" + h for h in hosts):
                return False
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return False
        return True

    def send_json(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            return {}
        try:
            data = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def do_GET(self):
        last_request[0] = time.time()
        if not self.allowed(False):
            return self.send_json({"error": "forbidden"}, 403)
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            page = open(os.path.join(HERE, "ui", "index.html"), "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.end_headers()
            return self.wfile.write(page)
        if path == "/api/ping":
            return self.send_json({"ok": True})
        if path == "/api/status":
            return self.send_json(run_status())
        if path == "/api/runs":
            return self.send_json(list_runs())
        m = re.match(r"^/api/runs/([\w-]+)$", path)
        if m:
            r = read_run(m.group(1))
            return self.send_json(r, 200) if r else self.send_json({"error": "not found"}, 404)
        if path == "/api/config":
            return self.send_json(public_config(read_config()))
        if path == "/api/credentials":
            return self.send_json({"app_id": keychain_has("pco-app-id"), "secret": keychain_has("pco-secret")})
        if path == "/api/agent":
            return self.send_json(agent.status())
        if path == "/api/propresenter":
            return self.send_json(pp_status())
        if path == "/api/setup":
            return self.send_json(setup_status())
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        last_request[0] = time.time()
        if not self.allowed(True):
            return self.send_json({"error": "forbidden"}, 403)
        path, data = self.path.split("?")[0], self.body()
        if path == "/api/run":
            date = data.get("date") or None
            if date and not DATE.match(date):
                return self.send_json({"error": "date should look like 2026-12-13"}, 400)
            started = start_run(date)
            return self.send_json({"started": started}, 200 if started else 409)
        if path == "/api/cancel":
            return self.send_json({"cancelled": cancel_run()})
        if path == "/api/config":
            cfg, err = save_config(data)
            if err:
                return self.send_json({"error": err}, 400)
            return self.send_json(public_config(cfg))
        if path == "/api/credentials":
            if data.get("action") == "clear":
                clear_pco_login()
                return self.send_json({"cleared": True})
            app_id, secret = str(data.get("app_id", "")).strip(), str(data.get("secret", "")).strip()
            if not CRED_FIELD.match(app_id) or not CRED_FIELD.match(secret):
                return self.send_json({"error": "Enter both the Application ID and the Secret (no spaces)."}, 400)
            names, err = verify_pco_login(app_id, secret)
            if err:
                return self.send_json({"error": err}, 400)
            err = save_pco_login(app_id, secret)
            if err:
                return self.send_json({"error": err}, 500)
            return self.send_json({"saved": True, "service_types": names})
        if path == "/api/propresenter":
            body, code = propresenter_action(str(data.get("action", "")))
            return self.send_json(body, code)
        if path == "/api/ignore":
            title, kind = data.get("title"), data.get("kind")
            pco, pp = data.get("pco", ""), data.get("pp", "")
            if (not isinstance(title, str) or kind not in ("changed", "missing", "extra")
                    or not isinstance(pco, str) or not isinstance(pp, str) or max(len(title), len(pco), len(pp)) > 5000):
                return self.send_json({"error": "that doesn't look like a difference"}, 400)
            check.set_ignored(check.issue_key(title, {"kind": kind, "pco": pco, "pp": pp}), bool(data.get("ignore", True)))
            return self.send_json({"ok": True})
        if path == "/api/focus":
            err = focus_in_propresenter(str(data.get("uuid", "")))
            return self.send_json({"error": err}, 502) if err else self.send_json({"ok": True})
        if path == "/api/test":
            return self.send_json(test_connections())
        if path == "/api/agent":
            action = data.get("action")
            try:
                if action == "install":
                    agent.install()
                elif action == "remove":
                    agent.remove()
                else:
                    return self.send_json({"error": "unknown action"}, 400)
            except subprocess.CalledProcessError as e:
                return self.send_json({"error": "launchctl failed: %s" % e}, 500)
            return self.send_json(agent.status())
        self.send_json({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--idle-minutes", type=float, default=240, help="exit after this long without a request")
    args = ap.parse_args()

    port = read_config()["ui_port"]
    url = "http://127.0.0.1:%d/" % port
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        try:
            urllib.request.urlopen(url + "api/ping", timeout=2)
        except Exception:
            sys.exit("port %d is in use by something else; change ui_port in config.json" % port)
        print("Already running at " + url)
        if not args.no_open:
            subprocess.call(["open", url])
        return

    def idle_watch():
        while True:
            time.sleep(60)
            if time.time() - last_request[0] > args.idle_minutes * 60 and not run_status()["running"]:
                server.shutdown()
                return

    threading.Thread(target=idle_watch, daemon=True).start()
    print("Serving %s (Ctrl-C to stop)" % url, flush=True)
    if not args.no_open:
        threading.Timer(0.4, lambda: subprocess.call(["open", url])).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
