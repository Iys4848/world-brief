# World Brief

Twice-daily, fact-checked world-news carousels for Instagram (@snip.oftheday).
Runs entirely on a Claude Pro plan plus free GitHub services. No laptop needed.

## How it works

1. **Research (Claude Pro scheduled task).** At 06:40 and 18:40 India time a
   scheduled Claude Code cloud session follows [ROUTINE.md](ROUTINE.md): collects
   headlines from vetted feeds, verifies stories on allowed sites only, writes
   `editions/<date>-<slot>.json`, validates it, and pushes it to `main`.
2. **Posting (GitHub Actions, `edition.yml`).** The push triggers a re-check in code
   (vetted domains, two outlets per confirmed story, one developing story at most,
   3+ regions, no repeats, live links, text fits), draws 1080×1350 slides, puts them
   on the public `media` branch, waits for the slot (08:00 / 19:30) and posts through
   Meta's Instagram API. Until `BRIEF_LIVE` is `true`, it is a dry run.
3. **Watchdog (`watchdog.yml`).** 90 minutes after each slot, alerts your phone if
   nothing was handled (e.g. the Claude task was delayed or hit the Pro usage limit).
4. **Alerts.** ntfy push notifications for every post, skip and failure.

If anything fails a check, that slot is skipped. Nothing unchecked is ever posted.

## Controls (GitHub app on your phone works too)

| To do this | Do this |
| --- | --- |
| Go live | Settings → Secrets and variables → Actions → Variables → `BRIEF_LIVE` = `true` |
| Pause posting | Variable `BRIEF_PAUSED` = `true` (set `false` to resume) |
| Test Instagram + alerts | Actions → Tools → Run workflow → `check` |
| Clear auto-pause after 3 failures | Actions → Tools → `reset-failures` |
| Re-post an edition by hand | Actions → Post edition → Run workflow → file name |
| Change page name on slides | Variable `BRIEF_BRAND` |

Slides and captions from every run are kept 14 days under the run's **Artifacts**.
`state/history.json` records every run.

## Secrets

| Name | What |
| --- | --- |
| `IG_ACCESS_TOKEN` | Instagram API token (Instagram Login, renewed weekly automatically) |
| `SECRETS_PAT` | Fine-grained GitHub token allowed to update this repo's secrets, so the renewed Instagram token can be saved |
| `NTFY_TOPIC` | Private ntfy topic for phone alerts |
| `IG_USER_ID` | Optional; discovered from the token |

## Schedule

Posting times: `SLOTS` in `brief/config.py`. Research start times: the scheduled
task on claude.ai/code. Watchdog: `watchdog.yml`. Change them together.

## Local tests

```
python -m pip install -r requirements.txt
python -m tests.test_offline
```

Fonts: Archivo, Inter and JetBrains Mono (SIL Open Font License, see `fonts/`).
