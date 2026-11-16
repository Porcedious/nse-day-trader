# Schedules: what runs, where, and how any agent runs them

Set up on 2026-10-26 at Utkarsh's request: "run all things in cloud ... so that it works even when my laptop is off",
and "save all the data so that I can even run these schedulers with the master agent, and keep a log for it".

## The daily cycle (Monday to Friday, NSE holidays skip themselves)

Times below are the GitHub schedule as written; the runs actually start from cron-job.org (next section).

| IST | Job | Main runner | Command every runner uses |
|---|---|---|---|
| 09:20 | First forecasts of the day (EXP-18) and holdings check | GitHub Actions `live` (cron `50 3 * * 1-5` UTC) | `python3 tools/cloud.py run open` |
| 10:00-15:00 hourly | Forecasts and holdings check | GitHub Actions `live` (`30 4-9 * * 1-5`) | `python3 tools/cloud.py run hourly` |
| 15:45 | Grade the day, rebuild LEARNING.md | GitHub Actions `live` (`15 10 * * 1-5`) | `python3 tools/cloud.py run close` |
| about 16:30 | The day's market reason with a dated source | Claude cloud routine (prompt: `schedules/claude-cloud-reason.md`) | `python3 tools/live.py note ... --commit` |
| 20:00 | Sync NSE end-of-day files, rebuild the Under Rs 150 list | GitHub Actions `evening` (`30 14 * * 1-5`) | `python3 tools/cloud.py run evening` |

## The trigger: cron-job.org (since 2026-10-26)

GitHub's own schedule proved unreliable for this repository: on 2026-10-26 it skipped the 09:20 and 10:00 IST runs,
and its scheduled runs then arrived 6-7 hours late (22:19 to 02:06 IST). Utkarsh set up an account on cron-job.org
(a free web cron service, works with every laptop off) that starts the workflows through GitHub's API
(workflow_dispatch) at these IST times, Monday to Friday:

| IST | Workflow | What it does there (`job: auto` picks by the clock) |
|---|---|---|
| 08:50 (add this trigger: job `premarket`) | `live` | the invest-today check before the open (tools/newsmood.py) |
| 09:20, 10:20, 11:20, 12:20, 13:20, 14:20 | `live` | forecasts and the holdings check (one sealed file per hour) |
| 15:20 and 15:50 | `live` | grade the day (the second is a backup; it finds nothing new) |
| 20:00 | `evening` | NSE sync and the Under list |

So the day's forecasts are at :20 past each hour, 09:20 to 14:20 (15:20 is past the 15:15 target, so it grades
instead). GitHub's own crons stay in the workflows as a slow backup: a late run finds the hour sealed, the day
graded or the list built, and changes nothing. The cron-job.org jobs hold a GitHub token Utkarsh made; it should be a
fine-grained token for this repository only, with only "Actions: read and write", and an expiry date. It is never
stored in the repo or shown to an agent. If the runs stop (cloud/runs.md has no line for a slot), check the
cron-job.org dashboard first (failed calls, an expired token), then GitHub > Actions.

The tools handle late or missing runs: one forecast file per hour, nothing is forecast after 15:15, and grading
catches up on any missed day (up to 55 days).

## Where the results are (read them on the phone in the GitHub app)

- `cloud/STATUS.md`: "Should I invest today?" at the top, then the latest forecasts, holdings check, Under list and
  learning, in plain words. `cloud/newsmood/latest.json` is the latest check; `cloud/newsmood/<date>.json` the day's
  first check (the forward record for EXP-19); `cloud/trend.json` the trend rule's state from the evening run.
- `cloud/daily/README.md` and `cloud/daily/<date>.md`: one permanent report per market day (the market and its
  reason, every forecast run, the scores, the paper buys in rupees, the lists built that evening, every run's log
  line), rewritten by the close and evening runs as the record grows. STATUS.md shows only the latest run.
- `cloud/runs.md`: the run log, one line per run from ANY runner (GitHub Actions, the Mac, the master agent's
  account, a Claude cloud routine): time, runner, job, result.
- `LEARNING.md`: the EXP-18 scoreboard and day log. `forward/`: the sealed forecasts and grades.
- `cloud/under100/<date>.json`: each evening's Under list. `cloud/holdings.json`: holdings, the one shared copy.
- `cloud/allprices/<date>.json`: each evening's All-prices list (the 500 most traded shares, no price cap), with
  each pick's latest news (NSE filings, Google News) as context.
- `cloud/events.json`: results and board meetings due within 7 days for every share the runs follow (NSE event
  calendar); the status page and the Today card flag those within 3 days, the Under list cards within a week.

To run a job by hand from the phone: GitHub app > the repository > Actions > `live` or `evening` > Run workflow
(the `job` box takes auto, open, hourly or close).

## Telegram messages (since 2026-11-10)
tools/telegram.py runs at the end of every live and evening workflow run and sends at most two messages a trading
day: one after the 09:20 forecasts (about 09:30 IST) and one after the 20:00 evening job. It needs two repository
secrets that only Utkarsh sets (GitHub > Settings > Secrets and variables > Actions): TELEGRAM_BOT_TOKEN (from
@BotFather) and TELEGRAM_CHAT_ID. Without them it sends nothing. `python3 tools/telegram.py preview` prints both
messages without sending. cloud/telegram.json remembers what was sent, so back-up triggers do not repeat it.

## The phone page

https://nse-day-trader.pages.dev (Cloudflare Pages, free; project nse-day-trader, production branch master, output
directory site, no build command). It asks for the username and password Utkarsh set as SITE_USER / SITE_PASSWORD
(encrypted) in the Pages project; without them everyone gets 401 (checked 2026-10-30: /, /index.html and a wrong
password all 401). Every cloud run rebuilds site/index.html when its content changes, and each push redeploys.

## Running the same schedules from another account (the master agent) or the Mac

GitHub Actions does not depend on any Claude account: it runs while every laptop is off. A Claude account (the
master agent's, or Utkarsh's on the Mac) can ALSO run the jobs as a backup or by hand:

1. Work in `~/nse-day-trader` on the Mac (NSE answers the Mac and GitHub's servers; Anthropic's Cowork sandbox was
   blocked in October 2026).
2. Create a scheduled task per job with the prompt in `schedules/claude-app-<job>.md`, set the runner name in the
   prompt's step 2 (`NDT_RUNNER=master` in the master agent's account), and use these LOCAL (IST) crons:
   open `20 9 * * 1-5`, hourly `0 10-15 * * 1-5`, close `45 15 * * 1-5`, evening `0 20 * * 1-5`.
3. A backup run and a GitHub run in the same hour do not double-count: every run pulls first, and the forecast
   step skips an hour that already has a sealed file. Two runs at the same minute could both seal: keep the
   backups OFF while GitHub Actions is running normally (`cloud/runs.md` shows whether it is).
4. The daily market reason: one Claude routine only (`schedules/claude-cloud-reason.md`), so the note is not
   written twice.

Utkarsh's account has the four Claude-app tasks (nse-live-open, nse-live-hourly, nse-live-close,
nse-evening-refresh) saved with these prompts and switched OFF while GitHub Actions runs; switch them on in the
Claude app (Scheduled) if GitHub stops.

## The data (data/ is never committed)

- The private GitHub release `data-snapshot` holds the data/ folder: `history-nse.tar` (NSE bhavcopy 2002 onward,
  corporate actions, index files, sync status), `history-bse.tar` (BSE bhavcopy 2006 onward), `data-rest.tar.gz`
  (everything else: journal, research results, IPO files, caches). Rebuildable pickles are left out.
- Restore on any machine: `gh release download data-snapshot` in `~/nse-day-trader`, then `tar -xf history-nse.tar`,
  `tar -xf history-bse.tar`, `tar -xzf data-rest.tar.gz`.
- The GitHub jobs keep their working copy in the Actions cache (seeded from the release the first time); the
  evening job refreshes `history-nse.tar` in the release every Friday. From the Mac, `python3 tools/cloud.py backup`
  replaces all three files; `python3 tools/cloud.py pull` brings the cloud's work (forecasts, Under lists, holdings)
  into the Mac's data/ and journal for the dashboard.

## Limits and costs

- GitHub's free plan gives a private repository 2,000 Actions minutes a month; this cycle needs roughly 300-600
  (more when there are holdings, because the hourly check then loads the price history).
- GitHub turns off scheduled workflows after 60 days without a commit; the jobs commit every market day.
- Prices come from Yahoo (free, can lag) until the Upstox token is saved; a token would live only on the Mac
  (secrets/), so the cloud keeps using Yahoo.


## Added 2026-11-16 (EXP-23 to EXP-25, long archive)
- live.yml, every market hour and after the close: a new step `python3 tools/adaptive.py run` (EXP-24 adaptive layer:
  pull, seal this hour's forecasts, grade, update the state, rebuild ADAPTIVE.md; its own folder forward-adaptive/ and
  its own commit). It runs after EXP-18's step and the movers step; Kronos's file (Modal, a minute or two later) is used
  only when it is there and its slot matches.
- evening.yml, 20:00 IST: also extends cloud/intraday/ (the long intraday archive, tools/intraday.py append), saves the
  day's dated headlines to cloud/headlines/<date>.json, and rebuilds the profit league (LEAGUE.md).
- Telegram: short morning and evening messages (tools/telegram.py); `python3 tools/telegram.py note --day <date>` sends
  cloud/note.txt (workflow `telegram`, input what=note) for a hand-written update.
- Mac only, monthly (EXP-25): after `python3 tools/history.py sync`, on the first trading day after a month end run
  `python3 tools/rankpaper.py record` (first cohort: 30 Nov 2026 close), then `python3 tools/rankpaper.py mark`.
- Modal (EXP-20b live) is unchanged. The Kronos weights pin is in run_kronos.py and modal_app.py but NOT deployed: a
  `modal deploy` after market hours picks it up (check the first live run prints "pinned revisions").
