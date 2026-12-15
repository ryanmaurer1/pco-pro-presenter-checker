#!/usr/bin/env python3
"""Check the plan ProPresenter pulled from Planning Center against the
lyrics and sequence stored in Planning Center. Read-only: nothing in
ProPresenter or Planning Center is modified.

Exit codes: 0 all songs match, 1 mismatches found, 2 could not run.
"""
import argparse
import base64
import datetime
import difflib
import getpass
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = {"propresenter_url": "http://localhost:1025", "wait_minutes": 15, "notify": True,
            "launch_propresenter": False, "ui_port": 8765, "setup_done": False}
CONFIG_PATH = os.path.join(HERE, "config.json")
CONFIG = dict(DEFAULTS)
if os.path.exists(CONFIG_PATH):
    CONFIG.update(json.load(open(CONFIG_PATH)))
REPORT_DIR = os.path.join(HERE, "reports")
RUNS_DIR = os.path.join(HERE, "runs")
IGNORE_PATH = os.path.join(HERE, "ignored.json")
KEEP_RUNS = 60

HEADER = re.compile(
    r"^\s*(intro|verse|chorus|pre[- ]?chorus|post[- ]?chorus|bridge|tag|turn|"
    r"interlude|instrumental|ending|outro|refrain|coda|vamp|hook|channel|solo|"
    r"breakdown)\s*(\d+)?\s*:?\s*$",
    re.I,
)
TAGS = re.compile(r"</?[a-z][^>]*>", re.I)
# Lines in PCO lyrics that are instructions for the band, not words to sing:
# anything wrapped in <i>..</i>, or "(repeat ...)"-style directions.
DIRECTION = re.compile(
    r"^\s*(<i>.*</i>|\(\s*(repeat|x\d|\d+\s*x|last|first|2nd|tag|instrumental|optional)\b.*\))\s*$", re.I
)


def log(msg):
    print("[%s] %s" % (datetime.datetime.now().strftime("%H:%M:%S"), msg), flush=True)


class CannotRun(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code  # lets the page show the right help for the right problem
        self.plan = None  # which service it was about, when known


def plan_day(name):
    """'December 20, 2026' -> 'Sunday, December 20'. None for anything else
    (for example a multi-day plan), so the page falls back to the plain name."""
    try:
        return datetime.datetime.strptime(name, "%B %d, %Y").strftime("%A, %B %-d")
    except ValueError:
        return None


# --- credentials / http ------------------------------------------------------

def keychain(service):
    try:
        out = subprocess.check_output(
            ["security", "find-generic-password", "-a", getpass.getuser(), "-s", service, "-w"],
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        raise CannotRun("Keychain item '%s' is missing" % service)
    return out.decode().strip()


def pco_auth():
    pair = "%s:%s" % (keychain("pco-app-id"), keychain("pco-secret"))
    return "Basic " + base64.b64encode(pair.encode()).decode()


def http_json(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers=headers or {})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def retry(fn, what, minutes, interval=15):
    """Call fn until it succeeds; used because the job runs at login, before
    Wi-Fi or ProPresenter may be ready."""
    deadline = time.time() + minutes * 60
    while True:
        try:
            return fn()
        except (urllib.error.URLError, OSError, ValueError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403):
                raise CannotRun("%s rejected our credentials (HTTP %s)" % (what, e.code))
            if time.time() >= deadline:
                raise CannotRun("%s not reachable after %d minutes (%s)" % (what, minutes, e))
            log("waiting for %s (%s)" % (what, e))
            time.sleep(interval)


# --- text normalisation ------------------------------------------------------

def words(text):
    """Lower-case words only: case, punctuation, curly quotes and line breaks
    are ignored; spelling and word order are not."""
    t = text.casefold().replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"[^\w']+", " ", t).replace("_", " ").split()


def canon(label):
    return re.sub(r"[\s-]", "", label.lower())


def title_key(title):
    t = re.sub(r"\s+-\s+\[.*?\]\s*$", "", title)
    t = re.sub(r"\(.*?\)", "", t)
    return " ".join(words(t))


# --- Planning Center ---------------------------------------------------------

class PCO:
    base = "https://api.planningcenteronline.com/services/v2/"

    def __init__(self):
        self.headers = {"Authorization": pco_auth()}
        self._sid = CONFIG.get("service_type_id")

    @property
    def sid(self):
        if not self._sid:
            name = CONFIG.get("service_type_name")
            if not name:
                raise CannotRun("Choose your Planning Center service in the Setup tab of the status page")
            types = self.get("service_types")["data"]
            hits = [t for t in types if t["attributes"]["name"].casefold() == (name or "").casefold()]
            if not hits:
                raise CannotRun("no Planning Center service type named '%s' (have: %s)"
                                % (name, ", ".join(t["attributes"]["name"] for t in types)))
            self._sid = hits[0]["id"]
        return self._sid

    def get(self, path):
        return retry(lambda: http_json(self.base + path, self.headers), "Planning Center", CONFIG["wait_minutes"])

    def pick_plan(self, target):
        after = (target - datetime.timedelta(days=1)).isoformat()
        data = self.get(
            "service_types/%s/plans?filter=after&after=%s&order=sort_date&per_page=10"
            % (self.sid, after)
        )["data"]
        for p in data:
            if p["attributes"]["sort_date"][:10] >= target.isoformat():
                return p
        raise CannotRun("no Planning Center plan on or after %s" % target)

    def songs(self, plan_id):
        res = self.get(
            "service_types/%s/plans/%s/items?include=song,arrangement&per_page=100"
            % (self.sid, plan_id)
        )
        arrs = {a["id"]: a for a in res.get("included", []) if a["type"] == "Arrangement"}
        out = []
        for it in res["data"]:
            if it["attributes"]["item_type"] != "song":
                continue
            rel = it["relationships"]
            song_id = (rel["song"]["data"] or {}).get("id")
            arr_id = (rel["arrangement"]["data"] or {}).get("id")
            arr = arrs.get(arr_id)
            if arr is None or "sequence_full" not in arr["attributes"]:
                arr = self.get("songs/%s/arrangements/%s" % (song_id, arr_id))["data"]
            out.append({"title": it["attributes"]["title"], "arrangement": arr["attributes"]})
        return out


def expected_sections(arr):
    """Expand a PCO arrangement into the ordered list of sections that should be
    shown, each with its words. Returns (sections, warnings)."""
    blocks, cur, notes = [], None, []
    for line in (arr.get("lyrics") or "").splitlines():
        m = HEADER.match(line)
        if m:
            cur = {"label": m.group(1).title(), "number": int(m.group(2) or 1), "lines": []}
            cur["key"] = (canon(cur["label"]), cur["number"])
            blocks.append(cur)
        elif cur is not None and line.strip():
            if DIRECTION.match(line):
                notes.append("ignored performance direction in PCO lyrics: %s" % TAGS.sub("", line).strip())
                continue
            cur["lines"].append(TAGS.sub("", line).strip())

    warnings, by_key = [], {}
    for b in blocks:
        if not b["lines"]:
            by_key.setdefault(b["key"], None)
            continue
        if by_key.get(b["key"]) is None:
            by_key[b["key"]] = b
        elif words(" ".join(by_key[b["key"]]["lines"])) != words(" ".join(b["lines"])):
            warnings.append("PCO defines '%s %d' twice with different text" % (b["label"], b["number"]))

    seq = arr.get("sequence_full") or []
    if seq:
        picks, dangling = [], []
        for s in seq:
            key = (canon(s["label"]), s.get("number") or 1)
            if key not in by_key:
                dangling.append("%s %s" % (s["label"], key[1]))
            elif by_key[key] is not None:
                picks.append(by_key[key])
        if dangling:
            notes.append("PCO sequence lists sections that have no lyrics, so nothing is shown for them: %s"
                         % ", ".join(sorted(set(dangling))))
    else:
        picks = [b for b in blocks if b["lines"]]

    return [
        {"name": "%s %d" % (b["label"], b["number"]), "words": words(" ".join(b["lines"])), "lines": b["lines"]}
        for b in picks
    ], warnings, notes


# --- ProPresenter ------------------------------------------------------------

PP_DOMAIN = "com.renewedvision.propresenter"
LOCAL_URL = re.compile(r"^(https?://(?:localhost|127\.0\.0\.1)):(\d+)$")


def prefs_network():
    """ProPresenter's own network settings, from its macOS preferences."""
    def read(key):
        r = subprocess.run(["defaults", "read", PP_DOMAIN, key], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None
    enabled, port = read("networkEnabled"), read("networkPort")
    return {"enabled": None if enabled is None else enabled == "1",
            "port": int(port) if port and port.isdigit() and int(port) > 0 else None}


def is_running():
    return subprocess.run(["pgrep", "-f", "/ProPresenter.app/Contents/MacOS/ProPresenter$"],
                          capture_output=True).returncode == 0


def answers(url, timeout=2):
    try:
        http_json(url + "/version", timeout=timeout)
        return True
    except Exception:  # anything at all means "not answering"
        return False


def propresenter_status(url=None, probe=answers, running=is_running, prefs=prefs_network):
    """Why can or can't we talk to ProPresenter? state is one of:
    on, port_changed, not_running, off, not_answering, unreachable."""
    url = url or CONFIG["propresenter_url"]
    m = LOCAL_URL.match(url)
    if probe(url):
        return {"state": "on", "url": url, "message": "ProPresenter's network is on (%s)." % url}
    if not m:
        return {"state": "unreachable", "url": url, "message": "Can't reach ProPresenter at %s." % url}
    pref, run = prefs(), running()
    out = {"url": url, "running": run, "pref_enabled": pref["enabled"], "pref_port": pref["port"]}
    if pref["port"] and str(pref["port"]) != m.group(2):
        alt = "%s:%d" % (m.group(1), pref["port"])
        if probe(alt):
            return dict(out, state="port_changed", alt_url=alt, message=(
                "ProPresenter is now using port %d, but this tool is set to port %s." % (pref["port"], m.group(2))))
    if not run:
        return dict(out, state="not_running", message="ProPresenter isn't running.")
    if pref["enabled"] is False:
        return dict(out, state="off", message=(
            "ProPresenter is running but its network setting is off. Turn it on in ProPresenter: "
            "Settings > Network > Enable Network."))
    return dict(out, state="not_answering", message=(
        "ProPresenter is running but isn't answering at %s. It may still be starting, or the port may be wrong." % url))

class ProPresenter:
    def __init__(self):
        self.base = CONFIG["propresenter_url"]

    def get(self, path):
        def attempt():
            try:
                return http_json(self.base + path, timeout=10)
            except (urllib.error.URLError, OSError):
                st = propresenter_status(self.base)  # ProPresenter may have picked a new port
                if st["state"] == "port_changed":
                    log("ProPresenter moved to %s" % st["alt_url"])
                    self.base = st["alt_url"]
                    return http_json(self.base + path, timeout=10)
                raise
        try:
            return retry(attempt, "ProPresenter", CONFIG["wait_minutes"])
        except CannotRun as e:
            st = propresenter_status(self.base)
            raise CannotRun(st["message"] if st["state"] != "on" else str(e))

    def playlist(self, name):
        def find(nodes):
            for n in nodes:
                if n["id"]["name"] == name:
                    return n["id"]["uuid"]
                hit = find(n.get("children") or [])
                if hit:
                    return hit
        deadline = time.time() + CONFIG["wait_minutes"] * 60
        while True:
            tree = self.get("/v1/playlists")
            uuid = find(tree)
            if uuid:
                return self.get("/v1/playlist/" + uuid)
            if time.time() >= deadline:
                raise CannotRun("ProPresenter doesn't have the plan for %s yet." % (plan_day(name) or name), code="no_playlist")
            log("waiting for playlist '%s' to be pulled from Planning Center" % name)
            time.sleep(15)

    def sections(self, item):
        """The sections ProPresenter will actually play for a playlist item."""
        info = item["presentation_info"]
        pres = self.get("/v1/presentation/" + info["presentation_uuid"])["presentation"]
        groups = {g["uuid"]: g for g in pres["groups"]}
        notes = []
        order = None
        for a in pres.get("arrangements", []):
            if a["id"]["uuid"] == info["arrangement_uuid"]:
                order = a["groups"]
        if order is None:
            order = [g["uuid"] for g in pres["groups"]]
            notes.append("arrangement not found in ProPresenter; compared all groups in library order")
        def group_words(g):
            return words(" ".join(s.get("text") or "" for s in g["slides"] if s.get("enabled", True)))

        out = []
        for gid in order:
            w = group_words(groups[gid])
            if w:
                out.append({"name": groups[gid]["name"], "words": w})
        library = [{"name": g["name"], "words": group_words(g)} for g in pres["groups"]]
        return out, notes, [g for g in library if g["words"]]


# --- comparison --------------------------------------------------------------

def clip(ws, n=14):
    return " ".join(ws if len(ws) <= n else ws[:n] + ["..."])


def word_diff(a, b):
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    parts = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            seg = a[i1:i2]
            parts.append(" ".join(seg) if len(seg) <= 6 else "%s ... %s" % (" ".join(seg[:3]), " ".join(seg[-3:])))
        elif tag == "replace":
            parts.append("[PCO: %s -> PP: %s]" % (" ".join(a[i1:i2]), " ".join(b[j1:j2])))
        elif tag == "delete":
            parts.append("[PCO only: %s]" % " ".join(a[i1:i2]))
        else:
            parts.append("[PP only: %s]" % " ".join(b[j1:j2]))
    return " ".join(parts)


def elision_match(x, y):
    """True for spellings that differ only by an apostrophe elision, e.g.
    myst'ry / mystery, ev'ry / every, heav'n / heaven."""
    if x == y:
        return True
    if "'" not in x and "'" not in y:
        return False
    x, y = x.replace("'", ""), y.replace("'", "")
    short, long_ = sorted((x, y), key=len)
    if not short or len(long_) - len(short) > 3 or short[0] != long_[0] or short[-1] != long_[-1]:
        return False
    it = iter(long_)
    return all(c in it for c in short)


def cosmetic(a_seg, b_seg):
    """A difference that is only apostrophes or hyphenation, not wording."""
    if "".join(a_seg).replace("'", "") == "".join(b_seg).replace("'", ""):
        return True
    return len(a_seg) == len(b_seg) and all(elision_match(p, q) for p, q in zip(a_seg, b_seg))


def flatten(secs):
    ws, at = [], []
    for n, s in enumerate(secs):
        ws += s["words"]
        at += [n] * len(s["words"])
    return ws, at


KINDS = {"replace": "changed", "delete": "missing", "insert": "extra"}
MERGE_GAP = 2


def compare(pco_secs, pp_secs):
    """Compare the words ProPresenter will show, in playback order, with the
    words Planning Center's arrangement calls for. How the words are grouped
    into sections or slides is irrelevant; section names only say where a
    difference falls. Returns (issues, notes); each issue is a dict with
    section, position, kind (changed|missing|extra), pco, pp, before, after."""
    a, a_at = flatten(pco_secs)
    b, b_at = flatten(pp_secs)
    notes = []
    if len(pp_secs) <= 1 or not any(s["name"].strip() for s in pp_secs):
        notes.append("ProPresenter has no section names for this song; checked as continuous text")

    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ops = [op for op in sm.get_opcodes()
           if op[0] != "equal" and not (op[0] == "replace" and cosmetic(a[op[1]:op[2]], b[op[3]:op[4]]))]
    # A rewritten verse shares a few small words ("the", "in") with the original;
    # treat differences separated by only a few matching words as one.
    merged = []
    for op in ops:
        if merged and op[1] - merged[-1][2] <= MERGE_GAP:
            merged[-1] = ("replace", merged[-1][1], op[2], merged[-1][3], op[4])
        else:
            merged.append(op)

    # where each Planning Center section starts and ends in the word list, so an
    # issue can say whether it covers whole sections or just part of one
    sec_start, sec_end = {}, {}
    for pos, n in enumerate(a_at):
        sec_start.setdefault(n, pos)
        sec_end[n] = pos

    issues = []
    for _, i1, i2, j1, j2 in merged:
        tag = "replace" if i2 > i1 and j2 > j1 else "delete" if i2 > i1 else "insert"
        k = min(max(i1 if tag != "insert" else i1 - 1, 0), len(a) - 1)
        last = a_at[min(max(i2 - 1, k), len(a) - 1)] if a else 0
        issues.append({
            "section": pco_secs[a_at[k]]["name"] if a else "",
            "position": a_at[k] + 1 if a else 0,
            "first": a_at[k] if a else 0,
            "last": last,
            "kind": KINDS[tag],
            "pco": " ".join(a[i1:i2]),
            "pp": " ".join(b[j1:j2]),
            "before": " ".join(a[max(0, i1 - 3):i1]),
            "after": " ".join(a[i2:i2 + 3]),
            "whole": bool(a) and i2 > i1 and i1 == sec_start[a_at[i1]] and i2 - 1 == sec_end[a_at[i2 - 1]],
        })
    return issues, notes


def norm_name(name):
    """'Chorus 1' and 'Chorus' are the same group name; 'Verse 3' and 'Verse 5' are not."""
    n = re.sub(r"[^a-z0-9]", "", name.lower())
    return n[:-1] if len(n) > 1 and n.endswith("1") and n[-2].isalpha() else n


def best_group(section_words, library, threshold=0.85):
    """The ProPresenter group whose words are (nearly) this Planning Center section, if any."""
    best = None
    for g in library:
        r = difflib.SequenceMatcher(None, section_words, g["words"], autojunk=False).ratio()
        if r >= threshold and (best is None or r > best[0]):
            best = (r, g)
    return best


def locate_elsewhere(issues, pco_secs, library):
    """Mark issues whose Planning Center words exist in ProPresenter under a different
    group name, e.g. PCO's 'Verse 3' is ProPresenter's 'Verse 5'."""
    for i in issues:
        if i["kind"] == "extra" or not pco_secs:
            continue
        found, seen = [], set()
        for n in range(i["first"], i["last"] + 1):
            sec = pco_secs[n]
            if sec["name"] in seen:
                continue
            seen.add(sec["name"])
            hit = best_group(sec["words"], library)
            if hit and norm_name(hit[1]["name"]) != norm_name(sec["name"]):
                found.append({"section": sec["name"], "group": hit[1]["name"]})
        if found:
            i["elsewhere"] = found


def suggest_groups(pco_secs, library):
    """If every Planning Center section is somewhere in the ProPresenter song, the
    group names to play, in order. None when some section isn't there at all."""
    names = []
    for sec in pco_secs:
        hit = best_group(sec["words"], library)
        if not hit:
            return None
        names.append(hit[1]["name"])
    return names


def issue_key(title, issue):
    """Names one specific difference in one song. If the words on either side
    change later it is a different difference, so it is flagged again."""
    return "|".join([title.casefold().strip(), issue["kind"], issue["pco"], issue["pp"]])


def load_ignored():
    try:
        with open(IGNORE_PATH) as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return set()


def set_ignored(key, ignore):
    keys = load_ignored()
    (keys.add if ignore else keys.discard)(key)
    tmp = IGNORE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(sorted(keys), f, indent=1)
    os.replace(tmp, IGNORE_PATH)


def similarity(pco_secs, pp_secs):
    """0 to 1: how alike the words ProPresenter plays are to Planning Center's."""
    a, _ = flatten(pco_secs)
    b, _ = flatten(pp_secs)
    return round(difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 2)


def needs_fresh_start(similarity_, issue_count):
    """Too far off to fix line by line: recommend re-importing the song."""
    return issue_count > 0 and (similarity_ < 0.8 or issue_count >= 4)


def describe(issue):
    where = "%s (PCO position %d)" % (issue["section"], issue["position"]) if issue["section"] else "start"
    pco, pp = clip(issue["pco"].split()), clip(issue["pp"].split())
    if issue["kind"] == "changed":
        what = "PCO says [%s] but ProPresenter has [%s]" % (pco, pp)
    elif issue["kind"] == "missing":
        what = "missing from ProPresenter: [%s]" % pco
    else:
        what = "extra in ProPresenter: [%s]" % pp
    around = "   (around: ...%s | %s...)" % (issue["before"], issue["after"]) if issue["before"] or issue["after"] else ""
    return "%s: %s%s" % (where, what, around)


# --- running -----------------------------------------------------------------

def notify(title, body):
    if not CONFIG.get("notify", True):
        return
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.call(["osascript", "-e", 'display notification "%s" with title "%s"' % (esc(body), esc(title))])


def now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def run(target):
    """Returns a result dict (see README) describing every song checked."""
    pco, pp = PCO(), ProPresenter()
    if CONFIG.get("launch_propresenter"):
        subprocess.call(["open", "-a", "ProPresenter"])
    plan = pco.pick_plan(target)
    plan_name = plan["attributes"]["dates"]
    log("Planning Center plan: %s (id %s)" % (plan_name, plan["id"]))
    try:
        pp_playlist = pp.playlist(plan_name)
    except CannotRun as e:
        e.plan = plan_name
        raise
    pp_items = [i for i in pp_playlist["items"] if i["type"] == "presentation"]
    log("ProPresenter playlist '%s': %d presentations" % (plan_name, len(pp_items)))

    songs, used = [], set()
    for song in pco.songs(plan["id"]):
        want = title_key(song["title"])
        best = max(
            (i for i in range(len(pp_items)) if i not in used),
            key=lambda i: difflib.SequenceMatcher(None, want, title_key(pp_items[i]["id"]["name"])).ratio(),
            default=None,
        )
        ratio = 0
        if best is not None:
            ratio = difflib.SequenceMatcher(None, want, title_key(pp_items[best]["id"]["name"])).ratio()
        arr_name = song["arrangement"].get("name")
        entry = {"title": song["title"], "pco_arrangement": arr_name, "pp_arrangement": None,
                 "status": "ok", "issues": [], "warnings": [], "notes": []}
        songs.append(entry)
        if best is None or ratio < 0.6:
            entry["status"] = "notfound"
            entry["notes"].append("not found in the ProPresenter playlist")
            continue
        used.add(best)
        item = pp_items[best]
        pco_secs, warns, pco_notes = expected_sections(song["arrangement"])
        pp_secs, pnotes, library = pp.sections(item)
        issues, notes = compare(pco_secs, pp_secs)
        marked_ok = load_ignored()
        entry["ignored"] = [i for i in issues if issue_key(song["title"], i) in marked_ok]
        issues = [i for i in issues if issue_key(song["title"], i) not in marked_ok]
        locate_elsewhere(issues, pco_secs, library)
        entry["similarity"] = similarity(pco_secs, pp_secs)
        entry["start_fresh"] = needs_fresh_start(entry["similarity"], len(issues))
        if issues:
            suggestion = suggest_groups(pco_secs, library)
            if suggestion and suggestion != [g["name"] for g in pp_secs]:
                entry["suggested_groups"] = suggestion
        pp_arr = item["presentation_info"].get("arrangement_name") or ""
        entry["pp_arrangement"] = pp_arr
        entry["pp_uuid"] = item["presentation_info"]["presentation_uuid"]
        entry["pco_sections"] = [{"name": x["name"], "lines": x["lines"]} for x in pco_secs]
        entry["issues"], entry["warnings"] = issues, warns
        entry["notes"] = pco_notes + pnotes + notes
        if canon(re.sub(r"\(pco\)", "", pp_arr, flags=re.I)) != canon(arr_name or ""):
            entry["notes"].append("ProPresenter arrangement is '%s', PCO is '%s'" % (pp_arr, arr_name))
        if issues:
            entry["status"] = "fail"

    failed = sum(1 for s in songs if s["status"] != "ok")
    return {
        "version": 1, "ran_at": now_iso(), "target_date": target.isoformat(),
        "plan": plan_name, "plan_day": plan_day(plan_name), "plan_id": plan["id"],
        "status": "issues" if failed else "ok", "checked": len(songs), "failed": failed,
        "songs": songs, "error": None,
        "unmatched": [i["id"]["name"] for k, i in enumerate(pp_items) if k not in used],
    }


def error_result(target, message, code=None, plan=None):
    return {"version": 1, "error_code": code, "ran_at": now_iso(), "target_date": target.isoformat(), "plan": plan,
            "plan_day": plan_day(plan) if plan else None,
            "plan_id": None, "status": "error", "checked": 0, "failed": 0, "songs": [],
            "unmatched": [], "error": message}


def render_report(r):
    if r["status"] == "error":
        return "Lyrics check could not run: %s\n" % r["error"]
    lines = ["Lyrics check: %s" % r["plan"], ""]
    for s in r["songs"]:
        head = "%s  (PCO arrangement: %s)" % (s["title"], s["pco_arrangement"])
        lines.append(("[ OK ] " if s["status"] == "ok" else "[FAIL] ") + head)
        lines += ["   - " + describe(i) for i in s["issues"]]
        lines += ["   warning: " + w for w in s["warnings"]]
        lines += ["   note: " + n for n in s["notes"]]
        lines.append("")
    if r["unmatched"]:
        lines += ["In ProPresenter but not matched to a PCO song (not checked): " + "; ".join(r["unmatched"]), ""]
    return "\n".join(lines)


def save_result(r):
    """Writes runs/<stamp>.json, runs/latest.json and reports/<plan date>.txt."""
    os.makedirs(RUNS_DIR, exist_ok=True)
    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    payload = json.dumps(r, indent=1)
    for name in (stamp + ".json", "latest.json"):
        with open(os.path.join(RUNS_DIR, name), "w") as f:
            f.write(payload)
    old = sorted(f for f in os.listdir(RUNS_DIR) if re.match(r"^\d{8}-\d{6}\.json$", f))[:-KEEP_RUNS]
    for f in old:
        os.remove(os.path.join(RUNS_DIR, f))
    path = os.path.join(REPORT_DIR, "%s.txt" % r["target_date"])
    with open(path, "w") as f:
        f.write(render_report(r))
    return path


def test_connections():
    out = {}
    st = propresenter_status()
    out["propresenter"] = {"ok": st["state"] == "on", "detail": st["message"], "state": st["state"]}
    try:
        pco = PCO()
        pco.get("service_types")
        out["planning_center"] = {"ok": True, "detail": "service type id %s" % pco.sid}
    except CannotRun as e:
        out["planning_center"] = {"ok": False, "detail": str(e)}
    return out


def open_ui():
    """Open the status page, starting its server first if needed. The server is
    left running (the login job sets AbandonProcessGroup)."""
    port = CONFIG["ui_port"]
    url = "http://127.0.0.1:%d/" % port
    try:
        urllib.request.urlopen(url + "api/ping", timeout=1)
    except Exception:
        out = open(os.path.expanduser("~/Library/Logs/pco-lyrics-check-ui.log"), "a")
        subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "ui.py"), "--no-open"],
                         stdout=out, stderr=out, start_new_session=True)
        time.sleep(1.5)
    subprocess.call(["open", url])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", help="check the plan on/after this date (YYYY-MM-DD); default today")
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--wait-minutes", type=float, help="override how long to wait for ProPresenter/Planning Center")
    ap.add_argument("--auto", action="store_true",
                    help="unattended run (used by the login job): open the status page with the result")
    ap.add_argument("--test-credentials", action="store_true",
                    help="verify the Planning Center login and service type, then exit")
    ap.add_argument("--test-connections", action="store_true",
                    help="print JSON saying whether ProPresenter and Planning Center are reachable")
    args = ap.parse_args()
    if args.no_notify:
        CONFIG["notify"] = False
    if args.wait_minutes is not None:
        CONFIG["wait_minutes"] = args.wait_minutes
    if args.test_connections:
        CONFIG["wait_minutes"] = 0
        print(json.dumps(test_connections()))
        return 0
    if args.test_credentials:
        CONFIG["wait_minutes"] = 0
        try:
            pco = PCO()
            pco.get("service_types")
            print("Planning Center login OK; service type id %s" % pco.sid)
            return 0
        except CannotRun as e:
            print("FAILED: %s" % e)
            return 2
    target = datetime.date.fromisoformat(args.date) if args.date else datetime.date.today()

    try:
        result = run(target)
    except CannotRun as e:
        log("could not run: %s" % e)
        save_result(error_result(target, str(e), getattr(e, "code", None), getattr(e, "plan", None)))
        notify("Lyrics check could not run", str(e))
        if args.auto:
            open_ui()
        return 2

    path = save_result(result)
    print(render_report(result))
    log("report saved: %s" % path)
    if result["failed"]:
        notify("Lyrics check: %d of %d songs need attention" % (result["failed"], result["checked"]),
               "Open the status page or see %s" % path)
        if args.auto:
            open_ui()
        return 1
    notify("Lyrics check passed", "All %d songs match Planning Center (%s)" % (result["checked"], result["plan"]))
    if args.auto:
        open_ui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
