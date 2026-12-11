# Arash Job Radar — operational runbook

## Live vs validation

| Pipeline | GitHub workflow | Schedule | Telegram job alerts |
|---|---|---|---|
| BMW | `job-radar.yml` | External hourly dispatcher at minute 02 | Yes, for eligible matches |
| LinkedIn | `linkedin-radar.yml` | External dispatcher every 30 minutes; each dispatch scans | Yes, for eligible matches |
| StepStone | `market-radar.yml` | Mondays 06:00 UTC, or safe manual dry run | **No** — dry run only |
| XING (Indeed manual only) | `job-boards.yml` | External hourly dispatcher at minute 09 | Yes, one scan with validated descriptions |
| ALTEN | `alten-pilot.yml` | Every four hours at minute 17 UTC | Yes, for eligible matches |
| FERCHAU | `ferchau-radar.yml` | Every four hours at minute 27 UTC | Yes, for eligible matches |
| Regression & independent source health | `quality-gates.yml` | Every relevant code change and daily 05:45 UTC | Only on daily failure |
| Second-stage review | `review-digest.yml` | Supabase dispatcher hourly at minute 13 | Only never-notified opportunities, through permanent reservations |

The legacy `public_sources_monitor.py` is deliberately absent from the BMW workflow and is also disabled by default. Do **not** re-enable it as a shortcut: it is an obsolete second implementation.

## Safe validation and release procedure

1. Run `python -m unittest discover -s tests -v` before proposing or merging matching changes. The initial offline baseline contains **45 explicitly synthetic scenarios** plus **two reviewed actual vacancies**. This is not an accuracy benchmark.
2. Check the GitHub Actions quality-gate result for the exact commit. No live APIs, Supabase writes, or Telegram job notifications occur in these regression tests.
3. The independent weekly StepStone workflow always uses `MARKET_DRY_RUN=1`. It archives `market_scan.log`, `market_health.json`, and `market_audit.jsonl`. It fails if it cannot extract any actual job descriptions. The simulated `sent` count means **potential matches, never notifications delivered**.
4. Manually label a diverse set of **40–50 real advertisements**, spanning relevant, adjacent, clearly unrelated and missing-information jobs. Evaluate false positives and false negatives separately. The repository does not yet contain that completed real-world benchmark.
5. Keep the legacy `market-radar.yml` StepStone validation in dry-run mode. Indeed production uses the separately tested `job-boards.yml`, authorized on 26 November 2026.
6. Second-stage review fetches a fresh description, retries section extraction, and persists `apply`, `reject`, or `manual` with a specific reason. Unclassified requirements remain manual; a retry does not invent CV evidence.

Second-stage review handles up to 25 jobs per run within a five-minute processing
budget, spacing description requests by 2.5 seconds. Twenty slots prioritize
never-notified vacancies and five reserve progress for already-notified reviews.
Within the twenty, eighteen rank existing matcher evidence and two guarantee
progress for the longest-waiting vacancies. Priority is not a match percentage:
verified core fit contributes up to 25 points, task fit 35, requirement fit 15,
and classification coverage 10. Core/requirement scores are discounted by
coverage. Publication freshness adds up to 15 points (24h: 15; 72h: 10; seven
days: 5), and waiting adds up to ten points. Unknown/future publication dates
get no freshness boost, not a rejection. There is no new age-based exclusion.
Priority is stored inside existing decision evidence in the same write, with
no extra source request. The queue reads compact metadata for at most 100
ranked, 25 oldest, and 25 historical candidates; no full descriptions are
downloaded for sorting. Unused slots are shared. Jobs outside the batch or
time budget stay queued for the next hourly run. There is no daily review cap.
After deploying the workflow, run `scripts/review_schedule.sql` in the existing
Supabase project to install/update its named dispatcher. GitHub workflow
concurrency prevents overlapping review workers; notification reservations are
unchanged.

## Release prerequisite: database migration

Before merging/deploying this change, pause the external dispatchers and wait for
existing BMW, LinkedIn, and review runs to finish. Execute
`migrations/20261011_decisions_and_notifications.sql` in the existing Supabase
SQL Editor, then deploy and resume dispatchers. The migration is idempotent and
imports all tracked `sent`, `sent_to_telegram=true`, and `review_digest_sent*`
records into permanent notification history. Do not clear this table on matcher
updates, reposts, or job-table cleanup. Code fails closed if reservation RPCs or
evidence columns are missing; it will not fall back to unprotected sending.

Historical Telegram posts whose database delivery marker was already lost
cannot be reconstructed automatically. Reconcile known missing markers before
deploying if such posts exist. No live Supabase migration is performed by CI.

Every job producer, including the disabled legacy collector, now reserves the
job before a single Telegram message. A second-stage `APPLY` decision for an
already-digested job changes the database decision only. Reposts may be matched
again, but they never reset the original job's notification reservation.

Reservations use a PostgreSQL transaction lock across sources and permanent
source/job-ID history, canonical URLs, and normalized company/title/location
identity. Conservative identity matching may suppress a distinct vacancy with
the same role at the same employer and place. Arbitrarily renamed duplicates
cannot be guaranteed detectable without a shared employer requisition ID.

Telegram has no idempotency key. This is **at-most-once attempted delivery**, not
guaranteed delivery: timeouts, interrupted runs, or an unavailable outcome write
leave the reservation intact and may lose an alert. Never automatically release
or retry those reservations. `notification_status` distinguishes `claimed`,
`delivered`, `uncertain`, and `suppressed`; it is independent of matching decisions.

The quality workflow includes a disposable PostgreSQL 16 database and exercises
the actual migration/RPCs, including competing concurrent claims. For local DB
tests, set `RADAR_TEST_DATABASE_URL` to an **empty disposable database** and install
`psycopg[binary]`. The tests refuse to overwrite an existing `arash_jobs` table.

## Health, reliability and known limits

- Required native/fluent/C1/C2 German is a hard rejection in initial and second-stage review. Optional/preferred German does not trigger it. English fluency and English CEFR levels are not assigned to German. B2 and unspecified "very good German" retain the existing warning policy. Notification reservations are unchanged.

- BMW and LinkedIn workflows now fail when actual source activity is missing or their evidence of a successful scan is absent. The separate daily quality workflow checks recent production runs and issues at most one scheduled health alert per day.
- LinkedIn local discovery is scoped to Munich with a 100-mile (~161 km) radius so Germany-wide first-page results do not crowd local vacancies out. A separate Germany-wide remote-filter sample runs once per hour.
- LinkedIn HTTP 429 handling now honors `Retry-After` when numeric, retries once with a capped wait, and stops the local scan after two persistent 429 responses. A single persistent 429 remains degraded-but-usable; broader blocking is a hard failure reported by the consolidated daily health check.
- Supabase stores matching decisions and evidence independently of delivery history. All job producers use a permanent transactional notification reservation.
- Every tracked job ID is reserved before Telegram is contacted; matching updates never erase notification history. Long job messages are compacted to one message with a vacancy link, avoiding repeat multipart posts after partial failure.
- Real websites may change markup, apply rate limits, or restrict automated access. A green workflow means the health gate passed; it does not establish that matching recommendations are perfect.
- Python dependencies: `pip install -r requirements.txt`. StepStone dry runs also require Playwright's Chromium runtime. The shared matcher revision lives in `profile.py`.

## Credentials

GitHub Actions secrets used by the live/dry-run workflows: `BOT_TOKEN`, `CHAT_ID`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`. GitHub provides the daily status check with its normal `GITHUB_TOKEN`. Never store credentials in the repository or its public Actions artifacts.

## ALTEN website radar

The independent `alten-pilot.yml` workflow checks the English ALTEN job board
every four hours at minute 17 UTC, using Munich coordinates and a 25 km radius. It also runs
on deployment and can be started manually. Existing LinkedIn/BMW collectors
continue independently.

The CLI now directly uses ALTEN's
documented public SmartRecruiters Posting API (`destination=PUBLIC`, Germany).
Coordinates enforce the same 25 km radius; missing coordinates are excluded.
Pagination must complete, and full task/qualification sections are required.
The public feed provides exact release timestamps and the same posting/reference
IDs as website jobs. `--website-first` retains the old website-first path for an intentional manual diagnostic. No login, private postings or challenge bypass is used.

`python alten_monitor.py` remains a read-only preview. `--post` enables production
with live Supabase history and the fixed 24-hour cutoff. Historical snapshots or
an extended age limit cannot be combined with posting. ALTEN publishes dates
without times; UTC midnight is used conservatively. Full task and requirement
sections feed the existing CV matcher. Eligible matches are sent through the
permanent notification reservation; uncertain matches enter second-stage review.
That review fetches the description again and rejects stale ALTEN vacancies.

Duplicates and possible title/location overlaps are held. The shared notifier
rechecks permanent history in both directions, including uncertain sends. The
SQL reservation holds the existing global transaction lock and additionally
compares ALTEN company aliases, title suffixes/token overlap and requisition IDs.
This also protects concurrent LinkedIn and website notifications. Reservations
are never reset and Telegram attempts are never retried. Differently worded
adverts without shared identifiers can still require manual identification.

Deploy `supabase/migrations/20261021084241_alten_cross_source_notifications.sql`
before enabling `--post`. The collector's audit records listing coverage,
parsing errors, decisions, duplicate evidence and confirmed sends. Default runs
make no writes; production uses the configured Supabase and Telegram secrets.

## Offline Munich-area locations

All location filters use the bundled GeoNames-derived place lookup in
`data/german_places.json.gz`. Membership in the 150 km straight-line Munich
radius is calculated when building the list, never during job scans. Nuremberg
remains an exception. Unknown or geographically ambiguous names enter review;
known distant cities are rejected. Prechecks and final checks use the same
policy, including Oberding. See `data/README.md` for source, attribution,
coverage, disambiguation and the explicit rebuild command.

Unknown or ambiguous locations are retained internally for verification and
are never sent as Telegram manual-review messages. Every notification source
uses a final title/location guard, including queued jobs and missing-detail
fallbacks. `Greater <city> Area` and metropolitan labels resolve to the named
city. Generic hybrid/home-working language does not establish fully remote work.
Geislingen an der Steige and Leonberg are explicit onsite exclusions requested
by the user; the underlying radius remains 150 km straight-line distance.

Titles containing the separate term `IT`, `Electrical Engineer` or `Mechanical
Engineer` (including Elektroingenieur/Maschinenbauingenieur) are excluded.
These rules inspect titles, not degrees or tools mentioned in descriptions.
Student thesis titles such as Bachelorand and Masterand are also excluded.
# FERCHAU direct source

`python ferchau_monitor.py` performs a read-only scan. `--post` enables its separate
Telegram feed; `.github/workflows/ferchau-radar.yml` runs it hourly at minute 27.
It uses FERCHAU's public job portal (the recruiting homepage is an open application
form), structured task/requirement lists, and the existing title, language,
employment and Munich-area delivery policies. Publication dates come from each
vacancy's JobPosting metadata; recently edited old adverts are excluded. The cutoff
is 24 hours, conservatively using UTC midnight for date-only publication dates.
Missing data, incomplete pagination and failed history lookups stop publication.
Manual matches are explicitly labelled and sent directly after the structured
assessment. They do not enter the LinkedIn second-review queue.

Permanent notification reservations, FERCHAU title/location comparisons and FE/LI
reference aliases prevent cross-source repeats. Matching uncertain titles may be
held conservatively. Database reservations share the existing global transaction
lock, including simultaneous LinkedIn/website runs. `--existing-jobs snapshot.json`
is available for dry-runs only. Full original requirements remain in the audit;
optional clauses are excluded from mandatory skill scoring.

## Indeed and XING (26 November 2026)

`job_boards_monitor.py --source indeed|xing` reads public search cards and full
JobPosting descriptions. It is read-only by default; `--post` uses the existing
Arash matcher, final delivery guard and atomic notification reservation.
`job-boards.yml` validates each board separately before production, so a blocked
board does not prevent the other from running. No login, CAPTCHA bypass, paid
provider or new secret is required. Access may differ between local and GitHub
runners; inspect the live workflow, not just local tests.

Each hourly run rotates three of the existing twelve engineering search terms
through Munich, Nuremberg and Germany-wide remote searches. Search-radius
support depends on the board; final eligibility always uses the shared Munich
area/fully-remote policy. Discovery is a bounded sample, not exhaustive market
coverage. Up to twenty new descriptions per board are assessed; known assessed
cards do not consume that budget. A verified publication timestamp within the
last 24 hours is required; unknown, future, expired and older adverts are held
out of Telegram. No timestamp reset or arbitrary historical reposting occurs.

APPLY and uncertain MANUAL REVIEW matches are labelled and delivered through the
same permanent claims as other sources, after all hard filters and the final
location guard. Unknown cities stay internal. Same source ID/link stays blocked;
cross-source title/company/location and ALTEN/FERCHAU reference guards continue.
`scripts/board_url_keys.sql` preserves Indeed's `jk` identity while discarding
tracking fields; deploy it before enabling Indeed production. It changes no
claim, delivery outcome, or LinkedIn repost rule.

`scripts/website_schedule.sql` installs a private invoker dispatcher and three
hourly jobs for Indeed/XING, ALTEN and FERCHAU using the existing Arash Vault
credential. The GitHub-only ALTEN/FERCHAU cron schedules were replaced because
observed runs were many hours apart. Existing LinkedIn, BMW, review and Maryam
schedules are untouched. Daily independent health checks now include these
website workflows (90-minute freshness limit). Source audits and metrics are
retained for 30 days; access failures fail the workflow, individual unavailable
vacancies are counted as degraded when other descriptions remain readable.

Rollback: stop the three named website cron jobs and revert this release commit.
Keep all job and notification history. The URL normalizer can safely remain:
it preserves identity and does not allow retrying any attempted notification.

Initial deployment verification: XING passed the GitHub live-description gate
and entered production assessment. Indeed's GitHub runner was blocked, despite
successful local access, so its production step stayed off. Automatic Indeed requests are now paused after repeated GitHub-runner HTTP 403 responses.
An intentional manual run may select `indeed` (use `post=false` for an access check);
it stops after the first HTTP 403/429 and does not attempt a challenge bypass. Indeed cannot be described as a working live feed
until a server run passes. An approved alternative input such as the user's
Indeed email alerts would require a separately configured server mail connection.

## Engineering roles that apply AI (26 November 2026)

The existing twenty LinkedIn queries are retained, with one additional query in
each rotating group: AI Integration Engineer, Engineering Automation Engineer,
AI Application Engineer Automotive, and Vehicle Engineering Automation. This is
six local searches per 30-minute scan, all four groups covered every two hours, with the
same Germany/Munich discovery scope and source rate-limit policy. First-page
searches are still a bounded sample; this does not promise complete coverage.
The health gate now expects six local search responses.

Technical preferences such as "is an advantage", "preferred", "nice-to-have",
"von Vorteil" and "wünschenswert" are recorded separately. They cannot count as
mandatory gaps, verified core competence, or positive mandatory-fit evidence.
Sentence boundaries keep a preferred tool separate from a required programming
qualification; coordinated optional skills keep their shared qualifier. Explicit
mandatory wording wins in an ambiguous mixed clause. Required unsupported ML
skills remain gaps. Existing description-wide FPGA/PCB exclusions and all other
hard filters still apply even when a forbidden term is marked optional.

LinkedIn extraction now includes paragraph responsibilities, avoids duplicate
nested headings, and excludes privacy/benefit sections from requirements.
The matcher revision is bumped so fresh never-notified records can be
reassessed; notification reservations are never reset. Engineering application
roles with compatible domains and insufficient CV evidence enter review rather
than receiving an invented automatic pass. No new AI/ML skills were added to
the candidate profile. Synthetic regressions cover the role pattern; the actual
Xiaomi advertisement was additionally assessed locally without posting.

## Daily full-description document (29 November 2026)

At 23:30 Europe/Berlin, `daily-job-export.yml` prepares a UTF-8 text file for the
existing Arash Telegram chat. Each numbered job contains title, company,
location, recorded publication date, application link, and the complete text
currently stored in decision evidence. Missing or short descriptions are
explicitly flagged; the export does not claim website completeness. Partial
saved tasks/requirements are labelled separately when full text is unavailable.
The file also includes a reusable CV-ranking prompt.

Selection uses confirmed Telegram notification history during the last completed
23:30-to-23:30 Berlin window, not publication dates or discovery dates. The
window is start-inclusive/end-exclusive, and each source/job ID occurs once.
New posting IDs stay distinct; cross-source notification protection is unchanged.
The normal daily window is 24 hours. At daylight-saving transitions it follows
consecutive local boundaries (23 or 25 actual hours) to avoid gaps/overlaps.

This is a separate once-daily worker: it reads paginated compact delivery history
and batches saved descriptions by source in groups of 100. It makes no source
website calls, no AI/model calls, and no changes to job matching or individual
notification histories. There is no new provider/API credential. The ledger in
`scripts/daily_export_storage.sql` atomically reserves each daily document before
one Telegram sendDocument attempt; claimed/delivered/uncertain periods are never
automatically retried. A network interruption can lose that day's file, so this
is at-most-once attempted delivery. No CV or job list is uploaded as a public
Actions artifact.

Deploy `scripts/daily_export_storage.sql` before posting. Then install
`scripts/daily_export_schedule.sql`: its private invoker dispatcher checks
Berlin time at minute 30 of each UTC hour and dispatches only at local 23:30.
Existing scan schedules and Maryam's bot are untouched. The workflow has its own
non-cancelling concurrency group and uses the existing Arash secrets. GitHub
startup can add delivery delay after 23:30. The dispatcher pins the intended
cutoff in the workflow input, so a delayed worker keeps its original window. Manual workflow runs default to a
read-only preview of the latest completed window; posting needs input `post=true`.
`python -m scripts.daily_job_export` is also a read-only preview; `--post` uses
the durable document ledger. The first scheduled file covers the previous day
through tonight's 23:30 cutoff; deployment does not backfill older daily files.

Rollback: disable cron job `arash-daily-job-export` and revert this release.
Retain the document ledger and all job notification history.

## Saved-evidence retention and cost constraints (29 November 2026)

A failed second-review source fetch now reads the previous decision evidence
on demand, since the compact queue intentionally omits descriptions. The worker
preserves the saved text/tasks/requirements and labels the result as unverified
manual review. Cached FPGA/PCB exclusions are still checked. A failed database
fallback read stops processing instead of overwriting evidence. Successful fresh
fetches require no additional database read. Previously missing descriptions
remain marked missing unless a subsequent legitimate source fetch recovers them.

Public-board jobs with explicit non-German countries are recorded as geographic
rejections rather than repeated parsing errors. They cannot notify Telegram.
Incomplete/unreadable descriptions still remain genuine source errors, and
Indeed's HTTP 403 remains visible without a paid access workaround.

The user's no-additional-cost rule is recorded in AGENTS.md. Use existing
accounts and included/free allowances only; no paid model APIs, credits,
scraping services, larger runners, upgrades or paid fallbacks are authorized.
The daily export continues to use only stored text and the existing bot.

## Context screening (30 November 2026)

`data/arash_screening.json` adapts the user's reviewed rules; `screening_policy.py`
adds sentence-aware formal exclusions, core-field screening and review flags.
Positive title terms never bypass existing hard filters or approve a job.
Broad adjacent titles (application, requirements, safety, consulting, software)
remain reviewable. Specific unrelated fields are rejected from role titles or
consistent core duties, not a company's list of industries. Optional/negated
citizenship or PhD conditions do not exclude; uncertain clearance is flagged.
Existing geography/full-remote, language, experience, contract, CAD, FPGA, PCB,
source identity, repost and cross-source duplicate policies remain authoritative.
PCB design detection also recognises designing PCBs and German layout terms.
Queue flags add at most five technical-signal points and reduce priority for
adjacent fields; existing recency/waiting bonuses remain in place.

Per-job description buttons are disabled. The notifier no longer uploads or
signs files, and sends one plain alert after its permanent reservation. Existing
private files can expire and be pruned by the daily export; old Telegram posts
are not edited or reposted. The separate daily text export remains at 23:30
Europe/Berlin for the preceding completed 24-hour calendar window.

Rollback: revert this release without clearing either notification ledger.

## Twice-daily exports (1 December 2026)

The saved-description export now covers consecutive 12-hour Berlin windows ending
at 11:30 and 23:30, with a separate filename and permanent delivery claim for each.
DST overnight windows contain 11 or 13 actual hours without overlap or gaps.
No job matching, source, notification history or paid service changes.

Internship exclusions (2 December): standalone Intern/Internship role titles,
structured internship employment types and explicit internship offers in text
are rejected before any manual Telegram notification. Incidental past experience,
international/internal wording and six-month durations alone do not trigger this rule.


## Repository ownership and scheduler

The repository moved to `kiarashjay/arash-job-radar` on 11 December 2026. The existing Supabase project, job records, saved descriptions, Telegram bot, and permanent notification reservations remain in place.

Supabase dispatchers now use the dedicated Vault secret `github_kiarashjay_radar_token`. Its fine-grained GitHub token must belong to `kiarashjay`, include this repository, and grant **Actions: read and write**. Keep the token out of code, logs, chat and SQL history; add or update it using the Vault interface. The old Arash token and Maryam's separate scheduler credential are retained.

`scripts/owner_transfer_schedule.sql` contains the four dispatcher definitions and checks that the new secret exists first. It does not enable cron jobs. After applying it, verify HTTP 204 for a non-posting daily export preview and confirm the resulting workflow succeeds before resuming the existing Arash cron jobs. Keep the original schedules, Berlin 11:30/23:30 export windows, notification history and duplicate protection.

Rollback of a scheduler change: pause only the seven `arash-` cron jobs and restore the previous dispatcher definitions from migration history. After ownership transfer, the old token may lack access; verify the destination and token before resuming. Do not clear job history or delivery reservations, and do not pause or change Maryam's schedules.

## Source usage review — 11 December 2026

The routine dispatch budget is **134 Actions runs/day**, down from 746 (about
82% fewer), excluding CI, manual checks and the weekly StepStone dry run.
The report cron wakes hourly in Supabase but dispatches only two GitHub runs,
at 11:30 and 23:30 Europe/Berlin; DST handling is unchanged.

Deploy these workflows, then apply `scripts/source_schedule.sql` to the existing
scheduler project. Revert this commit and apply `scripts/source_schedule_rollback.sql`
to restore the former cadence. Neither script changes active states, credentials,
Maryam's schedules, job filters, saved evidence or permanent delivery claims.

| Source | Evidence checked | Routine policy |
|---|---|---|
| LinkedIn | Recent real scan stopped after persistent 429s; 1,514 confirmed deliveries in history | 30-minute scans; existing capped retry and in-scan circuit breaker retained; failure stays visible in Actions and daily health |
| XING | Latest sample: nine successful searches, 146 cards; 52 confirmed deliveries in history | Hourly; scan once instead of a separate validation pass plus a second production scan |
| Indeed | Repeated GitHub HTTP 403; zero descriptions in latest sample | No automatic requests; explicit manual access check only |
| BMW | Latest sample read 45 cards, bridge/sync passed; no new cards; zero direct confirmed deliveries | Hourly; retain discovery and existing filters |
| ALTEN | Public recruitment feed works: 16 cards, all rejected; two confirmed direct deliveries | Every four hours; use the working public feed directly and include decision reasons in summary |
| FERCHAU | Latest listing accessible, no details needed in current window; ten confirmed direct deliveries (latest 8 December) | Every four hours; count listing skips in summary |
| StepStone | Weekly validation workflow remains dry run | Weekly diagnostic only; not a current production Telegram source |

These delivery counts cover retained history, not jobs found today. LinkedIn/XING
can already deliver the same employer vacancy, so direct feeds may correctly hold
a duplicate. No alert does not itself mean a source is blocked. No filters were
relaxed and no old vacancies were reposted.

The job-board worker evaluates readable candidates even if another query fails;
its existing incomplete-scan exit still marks the workflow failed. This preserves
partial coverage without turning failures green. Indeed's manual access failure
cannot block the independently running XING worker.

Standard hosted runners on this public repository remain free. There is no daily
free-compute counter to exhaust. Artifact/cache storage is separate; new diagnostic
artifacts are retained seven days instead of 14/30. Existing artifacts are not
removed. No paid runners, proxies, AI calls or services are enabled. Billing rules:
https://docs.github.com/en/billing/concepts/product-billing/github-actions

All health freshness limits match the new cadence. Repeated LinkedIn failures
remain visible, while the existing consolidated daily health message replaces the
per-scan Telegram failure message. Job notifications and the half-day TXT reports
are unaffected by that reporting change. Continued 429s would warrant a longer
LinkedIn interval; reduced cadence cannot guarantee the source will accept requests.
