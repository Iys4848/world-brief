# World Brief

Twice-daily, fact-checked world-news carousels for Instagram, posted automatically
from GitHub Actions. No laptop or phone needs to be on.

## How a run works

1. `collect.py` pulls the last 14 hours of headlines from ~20 vetted feeds.
2. `research.py` (call A) has Claude pick up to 8 stories and verify them with web
   search and web fetch, which are limited to the vetted domains in `config.py`.
3. `research.py` (call B) writes the edition as structured data.
4. `qa.py` checks it in code: every cited URL must have been opened during research,
   confirmed stories need two independent outlets, at most one developing story,
   3+ regions, at least one non-conflict story, no repeats, no dead links, text fits.
5. `render.py` draws 1080×1350 JPEG slides with the bundled OFL fonts.
6. `publish.py` uploads the slides to Cloudflare R2 and publishes through Meta's
   Instagram API, then reads back the permalink to confirm.
7. `notify.py` pushes the result or the error to your phone with ntfy.

Anything that fails a check means no post that slot, never an unchecked post.

## Controls (all from the GitHub app on your phone)

| To do this | Do this |
| --- | --- |
| Turn the twice-daily schedule on | Variable `BRIEF_LIVE` = `true` (off until set) |
| Pause all posting | Settings → Secrets and variables → Actions → Variables → `BRIEF_PAUSED` = `true` |
| Resume | Set `BRIEF_PAUSED` to `false` |
| Test without posting | Actions → World Brief → Run workflow → mode `dry-run` |
| Post now by hand | Run workflow → mode `publish`, publish_now ticked |
| Clear the auto-pause after 3 failures | Run workflow → tick `reset_failures` |
| Change model | Variable `BRIEF_MODEL` = `claude-sonnet-5-5` (default `claude-opus-5-5`) |
| Change page name on slides | Variable `BRIEF_BRAND` |

Slides, caption and the verification report for every run are kept 14 days under
each run's **Artifacts**. `state/history.json` records every run.

## Secrets (Settings → Secrets and variables → Actions → Secrets)

| Name | What |
| --- | --- |
| `ANTHROPIC_API_KEY` | Claude API key (set a monthly spend limit in the Console) |
| `IG_ACCESS_TOKEN` | Meta system-user token (never expires) |
| `IG_USER_ID` | Optional. Found automatically if only one Instagram account is linked |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, `R2_PUBLIC_BASE_URL` | Cloudflare R2 storage for slide images |
| `NTFY_TOPIC` | Private ntfy topic for phone alerts |

## Changing the schedule

Times live in two places: `SLOTS` in `brief/config.py` (local time) and the four
`cron` lines in `.github/workflows/brief.yml` (UTC, 45 and 25 minutes before each
slot). Change both together.

## Local tests

```
python -m pip install -r requirements.txt
python -m tests.test_offline
```

Fonts: Archivo, Inter and JetBrains Mono from Google Fonts, under the SIL Open
Font License (see `fonts/OFL-*.txt`).
