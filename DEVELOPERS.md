# Lyrics Check: developer notes

(For the plain-English guide, see [README.md](README.md).)

Checks that the slides ProPresenter pulled from Planning Center contain the
lyrics and the song sequence Planning Center says they should.

ProPresenter's own Planning Center integration stays the starting point. This
tool runs afterwards, read-only, and reports anything that differs. It never
changes ProPresenter or Planning Center.

## What it checks

For each song in the service plan it takes the arrangement chosen in Planning
Center (its lyrics and its sequence, e.g. Verse 1, Chorus, Verse 2, Chorus) and
compares the words, in playback order, with the words ProPresenter will
actually show for that arrangement.

- Planning Center is treated as correct.
- Compared: the words and their order, including repeats.
- Ignored: capitalisation, punctuation, line breaks, how words are split across
  slides or groups, apostrophe spellings (`myst'ry` = `mystery`) and hyphenation
  (`a-live` = `alive`).
- Not lyrics, so ignored: performance directions in Planning Center lyrics such
  as `<i>(repeat last line 2x)</i>`, and sequence entries with no lyrics.

Each difference is printed with the Planning Center section it falls in and a
few words of context, and saved to `reports/YYYY-MM-DD.txt`. A macOS
notification says whether everything matched.

## Install on a Mac

Requirements: macOS, ProPresenter 7 or later with the network API turned on
(Settings > Network), and Apple's command line tools (`xcode-select --install`).

```
git clone <this repo> pco-lyrics-check
cd pco-lyrics-check
./install.sh
```

The installer asks for:

1. the ProPresenter network API port,
2. your Planning Center service type name (for example `Worship Service`),
3. a Planning Center Personal Access Token: an Application ID and a Secret,
   created at https://api.planningcenteronline.com/oauth/applications.

The token goes into your login Keychain (`pco-app-id`, `pco-secret`). It is
never written to a file in this folder.

It then installs a LaunchAgent so the check runs every time you log in. Remove
it with `./uninstall.sh`.

## Status page

```
./ui.sh
```

Opens a page in your browser (it only listens on this computer) with:

- **Results:** each song with a ✓ or ✕, and for every difference the words
  Planning Center has next to the words ProPresenter has, highlighted.
- **Fixing a song:** ProPresenter's network API cannot edit slide text (the spec
  has no endpoint for it), so fixes are guided, not automatic. For each song the
  page has **Show in ProPresenter** (selects the song in ProPresenter's window;
  nothing goes on screen), **Copy correct text** for each difference (the
  original Planning Center wording and line breaks), **Copy all correct lyrics**,
  and **I fixed it, re-check**.
- **Check again:** re-check after you fix something in ProPresenter. The
  *Which plan* date next to it is blank by default, meaning the next upcoming
  plan in Planning Center (any day of the week); pick a date to check the first
  plan on or after it. Past runs are still saved in `runs/` (last 60) but the
  page only shows the latest.
- **Settings:** service type, ProPresenter address, wait time, notifications;
  a "Test connections" button; the Planning Center login (paste the Application
  ID and Secret, replace or remove them); and install/remove for the login job.

When the login job finds problems it opens this page for you automatically. If
everything matches you only get a notification. The page shuts itself down after
four hours without use.

**Planning Center login in the page.** Pasted values are first tried against
Planning Center, and are only saved if it accepts them, so a typo can't replace
a working login. They are stored in your login Keychain through macOS's
`security` tool (the same as `./install.sh`), and the page never shows the Secret
again. While `security` runs, the values are briefly visible to other programs
running as you. You can also set the login in Terminal:
`security add-generic-password -U -a "$USER" -s pco-app-id -w` (and `pco-secret`).

## What happens at login

1. Waits (up to `wait_minutes`) for the network and for ProPresenter's API.
2. Picks today's plan in Planning Center, or the next upcoming one.
3. Waits for ProPresenter to have a playlist with the plan's date as its name,
   which is what ProPresenter's Planning Center sync creates. If your sync needs
   a manual click, do it and the check carries on.
4. Compares, saves the result, and shows a notification. If anything differs it
   also opens the status page.

If it can't run (no network, ProPresenter closed, wrong login) you get a
notification saying why, and the reason is shown on the page.

## Run it by hand

```
python3 -I check.py                    # today's plan, or the next one
python3 -I check.py --date 2026-12-13  # a specific plan
python3 -I check.py --no-notify
python3 -I check.py --test-credentials
python3 -I check.py --test-connections   # JSON: is ProPresenter / Planning Center reachable
```

Exit code: 0 all songs match, 1 mismatches found, 2 could not run.

## Configuration (`config.json`)

| key | meaning |
|---|---|
| `service_type_name` | Planning Center service type, matched by name |
| `service_type_id` | optional; use instead of the name if you prefer |
| `propresenter_url` | ProPresenter network API, e.g. `http://localhost:1025` |
| `wait_minutes` | how long to wait for the network, ProPresenter and the playlist |
| `notify` | show macOS notifications |
| `launch_propresenter` | open ProPresenter if it isn't running |
| `ui_port` | port for the status page (default 8765) |

## Files

- Log: `~/Library/Logs/pco-lyrics-check.log` (status page: `pco-lyrics-check-ui.log`)
- Reports: `reports/` (text) and `runs/` (the same results as JSON, which the page reads)
- `check.py` the checker, `ui.py` + `ui/index.html` the status page, `agent.py` the login job
- Tests: `python3 -I -m unittest discover -s tests`

## Limits

- Section headers in Planning Center lyrics are recognised when they are one of
  Intro, Verse, Chorus, Pre-Chorus, Bridge, Tag, Turn, Interlude, Instrumental,
  Ending, Outro, Refrain, Coda, Vamp, Hook, Channel, Solo, Breakdown (optionally
  numbered). A song using other header names may produce false differences.
- Songs in the plan are matched to ProPresenter presentations by title, so a
  song whose title differs a lot between the two systems will be reported as not
  found.
- It reports differences; it does not decide which side contains the typo.

## What I learned about ProPresenter 22 (so you don't have to)

- **Its network API cannot edit songs.** The official spec (`openapi.propresenter.com/swagger.json`) has no endpoint
  that creates, edits or deletes a presentation; every `/v1/presentation/...` path reads or triggers. The page can
  only select a song in ProPresenter's window (`GET /v1/presentation/{uuid}/focus`).
- **The library is a private database**, not `.pro` files (`Workspaces/<id>/DocumentStore/workspace-v1.sqlite3`).
- **The Planning Center sync links, it doesn't build.** It links each plan item to an existing presentation (library
  match by name, a `.pro` attachment, or SongSelect). Planning Center's lyric text never becomes slides, so the two
  copies of a song's words can drift apart. This tool exists to catch that.
- **ProPresenter picks groups by name.** A sequence entry "Verse 3" plays whichever group is called "Verse 3". That is
  why a song can be right and still play the wrong verse; `locate_elsewhere()` finds the group that really has the words.
- **Preferences** (`defaults read com.renewedvision.propresenter`): `networkEnabled`, `networkPort`,
  `networkAutoReselectPort` (the port can change between launches), `RVPCOPlanShouldAutoMatchItems`,
  `automaticallyDownloadDocumentsAndMedia`. The running app does not re-read `networkEnabled` live.
- **[pro-crud](https://github.com/davbeck/pro-crud)** (Swift, unofficial) can read and edit ProPresenter documents.
  It exports songs from the native database and edits `.pro` files well, but refuses to write to any workspace that has a
  cloud ID, and ProPresenter 22 support is partial. Fixing songs through export/import was judged too clumsy.

## Layout

| file | role |
|---|---|
| `check.py` | the checker and everything it needs (Planning Center, ProPresenter, comparison); also the CLI |
| `ui.py`, `ui/index.html` | the local status page (stdlib server, one HTML file, no dependencies) |
| `agent.py` | installs / removes the macOS login job |
| `Lyrics Check.command` | the double-click launcher for non-technical users |
| `install.sh`, `uninstall.sh`, `ui.sh` | terminal equivalents |
| `ignored.json` (not in git) | differences a person kept as ProPresenter's version ("ProPresenter is right"); keyed by song + both sides' words |
| `tests/` | `python3 -I -m unittest discover -s tests` |
