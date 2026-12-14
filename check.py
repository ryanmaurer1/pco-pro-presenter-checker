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
            "launch_propresenter": False}
CONFIG_PATH = os.path.join(HERE, "config.json")
CONFIG = dict(DEFAULTS)
if os.path.exists(CONFIG_PATH):
    CONFIG.update(json.load(open(CONFIG_PATH)))
REPORT_DIR = os.path.join(HERE, "reports")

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
    pass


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
        {"name": "%s %d" % (b["label"], b["number"]), "words": words(" ".join(b["lines"]))}
        for b in picks
    ], warnings, notes


# --- ProPresenter ------------------------------------------------------------

class ProPresenter:
    def __init__(self):
        self.base = CONFIG["propresenter_url"]

    def get(self, path):
        return retry(lambda: http_json(self.base + path, timeout=10), "ProPresenter", CONFIG["wait_minutes"])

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
                raise CannotRun("ProPresenter has no playlist named '%s'" % name)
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
        out = []
        for gid in order:
            g = groups[gid]
            slides = [s for s in g["slides"] if s.get("enabled", True)]
            w = words(" ".join(s.get("text") or "" for s in slides))
            if w:
                out.append({"name": g["name"], "words": w})
        return out, notes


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


def compare(pco_secs, pp_secs):
    """Compare the words ProPresenter will show, in playback order, with the
    words Planning Center's arrangement calls for. How the words are grouped
    into sections or slides is irrelevant; section names only say where a
    difference falls. Returns (issues, notes)."""
    a, a_at = flatten(pco_secs)
    b, b_at = flatten(pp_secs)
    notes = []
    if len(pp_secs) <= 1 or not any(s["name"].strip() for s in pp_secs):
        notes.append("ProPresenter has no section names for this song; checked as continuous text")

    issues = []
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and cosmetic(a[i1:i2], b[j1:j2])):
            continue
        k = min(max(i1 if tag != "insert" else i1 - 1, 0), len(a) - 1)
        loc = "%s (PCO position %d)" % (pco_secs[a_at[k]]["name"], a_at[k] + 1) if a else "start"
        before = " ".join(a[max(0, i1 - 3):i1])
        after = " ".join(a[i2:i2 + 3])
        if tag == "replace":
            what = "PCO says [%s] but ProPresenter has [%s]" % (clip(a[i1:i2]), clip(b[j1:j2]))
        elif tag == "delete":
            what = "missing from ProPresenter: [%s]" % clip(a[i1:i2])
        else:
            what = "extra in ProPresenter: [%s]" % clip(b[j1:j2])
        issues.append("%s: %s%s" % (loc, what, "   (around: ...%s | %s...)" % (before, after) if before or after else ""))
    return issues, notes


# --- main --------------------------------------------------------------------

def notify(title, body):
    if not CONFIG.get("notify", True):
        return
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.call(["osascript", "-e", 'display notification "%s" with title "%s"' % (esc(body), esc(title))])


def run(target):
    pco, pp = PCO(), ProPresenter()
    if CONFIG.get("launch_propresenter"):
        subprocess.call(["open", "-a", "ProPresenter"])
    plan = pco.pick_plan(target)
    plan_name = plan["attributes"]["dates"]
    log("Planning Center plan: %s (id %s)" % (plan_name, plan["id"]))
    pp_playlist = pp.playlist(plan_name)
    pp_items = [i for i in pp_playlist["items"] if i["type"] == "presentation"]
    log("ProPresenter playlist '%s': %d presentations" % (plan_name, len(pp_items)))

    lines, bad, checked = ["Lyrics check: %s" % plan_name, ""], 0, 0
    used = set()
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
        head = "%s  (PCO arrangement: %s)" % (song["title"], arr_name)
        checked += 1
        if best is None or ratio < 0.6:
            bad += 1
            lines += ["[FAIL] " + head, "   not found in the ProPresenter playlist", ""]
            continue
        used.add(best)
        item = pp_items[best]
        pco_secs, warns, pco_notes = expected_sections(song["arrangement"])
        pp_secs, pnotes = pp.sections(item)
        issues, notes = compare(pco_secs, pp_secs)
        issues = warns + issues
        notes = pco_notes + pnotes + notes
        pp_arr = item["presentation_info"].get("arrangement_name") or ""
        if canon(re.sub(r"\(pco\)", "", pp_arr, flags=re.I)) != canon(arr_name or ""):
            notes.append("ProPresenter arrangement is '%s', PCO is '%s'" % (pp_arr, arr_name))
        if issues:
            bad += 1
            lines.append("[FAIL] " + head)
            lines += ["   - " + i for i in issues]
        else:
            lines.append("[ OK ] " + head)
        lines += ["   note: " + n for n in notes]
        lines.append("")

    extra = [i["id"]["name"] for k, i in enumerate(pp_items) if k not in used]
    if extra:
        lines += ["In ProPresenter but not matched to a PCO song (not checked): " + "; ".join(extra), ""]
    return plan_name, checked, bad, "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", help="check the plan on/after this date (YYYY-MM-DD); default today")
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--test-credentials", action="store_true",
                    help="verify the Planning Center login and service type, then exit")
    args = ap.parse_args()
    if not os.path.exists(CONFIG_PATH):
        sys.exit("config.json not found; run ./install.sh first (or copy config.example.json)")
    if args.test_credentials:
        try:
            pco = PCO()
            pco.get("service_types")
            print("Planning Center login OK; service type id %s" % pco.sid)
            return 0
        except CannotRun as e:
            print("FAILED: %s" % e)
            return 2
    if args.no_notify:
        CONFIG["notify"] = False
    target = datetime.date.fromisoformat(args.date) if args.date else datetime.date.today()

    try:
        plan_name, checked, bad, report = run(target)
    except CannotRun as e:
        log("could not run: %s" % e)
        notify("Lyrics check could not run", str(e))
        return 2

    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, "%s.txt" % target.isoformat())
    with open(path, "w") as f:
        f.write(report + "\n")
    print(report)
    log("report saved: %s" % path)
    if bad:
        notify("Lyrics check: %d of %d songs need attention" % (bad, checked), "See %s" % path)
        return 1
    notify("Lyrics check passed", "All %d songs match Planning Center (%s)" % (checked, plan_name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
