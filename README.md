# pco-lyrics-check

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
- **Run check now:** re-check after you fix something in ProPresenter, optionally
  for a specific plan date.
- **History:** the last 60 checks.
- **Settings:** service type, ProPresenter address, wait time, notifications;
  a "Test connections" button; whether the Planning Center login is saved; and
  install/remove for the login job.

When the login job finds problems it opens this page for you automatically. If
everything matches you only get a notification. The page shuts itself down after
four hours without use.

The Planning Center login can't be typed into the page on purpose; set it with
`./install.sh` or the two `security` commands shown in Settings.

## What happens at login

1. Waits (up to `wait_minutes`) for the network and for ProPresenter's API.
2. Picks today's plan in Planning Center, or the next upcoming one.
3. Waits for ProPresenter to have a playlist with the plan's date as its name,
   which is what ProPresenter's Planning Center sync creates. If your sync needs
   a manual click, do it and the check carries on.
4. Compares, saves the result, and shows a notification. If anything differs it
   also opens the status page.

If it can't run (no network, ProPresenter closed, wrong login) you get a
notification saying why, and the reason is recorded in History.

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
