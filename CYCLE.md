# ArtaQuest Grant-Discovery — Indefinite Dev Cycle

**Goal:** keep growing a verified, year-round grant-deadline calendar for **ArtaQuest Foundation**
(a **Canadian registered charity** running a free open-education platform + global learner
**bursary funds**), until there is a deadline almost every week of the year (~52+).

Everything lives in `~/.artaquest-dev/grants/`:

| File | Role |
|------|------|
| `store.json` | canonical, deduped list of all researched programs (source of truth) |
| `grants.py` | pipeline: `ingest <file> <label>` · `build` · `stats` · `seen` |
| `incremental_wf.js` | sequential research+verify workflow (rate-limit-safe, one program at a time) |
| `artaquest_grants.ics` | **the deliverable** — import into Google Calendar |
| `report.md` / `schedule.csv` | ranked human report + CSV |
| `CYCLE.md` | this runbook |

## One iteration (what the scheduled job does, cold-start safe)

1. **See what's already covered** so we never re-research a funder:
   ```bash
   cd ~/.artaquest-dev/grants && python3 grants.py seen
   ```
2. **Brainstorm ~12 NEW funders/prizes/fellowships** not in that list. Rotate the angle each
   round so coverage stays broad — pick a *different* lens than last time, e.g.:
   - a country/region not yet mined (Nordic, NL/BE, UK, Italy, Brazil, India, Africa, AUS/NZ, Gulf, Korea, SE-Asia…)
   - a *type*: prizes & competitions · fellowships/accelerators · corporate CSR · community foundations · open-source/digital-public-goods · UN/multilateral · faith-based · DAF sponsors
   - search in the **local language** for non-English regions
   - **bias toward FIXED annual deadlines** (they fill calendar weeks; rolling/invite ones don't)
   - **bias toward internationally-eligible** or Canadian funders, and toward **unrestricted
     prize/fellowship cash** (the only clean route to bursary money — see caveat below)
3. **Edit `incremental_wf.js`** → replace the `DEFAULT_TARGETS` array with the ~12 new ones
   (`{ funder, program?, hint }`).
4. **Run it:** `Workflow({scriptPath: "~/.artaquest-dev/grants/incremental_wf.js"})` (it auto-runs
   in background; wait for the completion notification). It profiles each, then independently
   verifies eligibility/deadline/amount.
5. **Ingest + rebuild + export** from the task output file the notification names:
   ```bash
   cd ~/.artaquest-dev/grants
   python3 grants.py ingest "<task-output-file>" inc-<date>
   python3 grants.py build      # refresh the standalone .ics + report.md
   python3 grants.py export     # refresh the SITE catalogue (theme includes/data/outreach-grants.json)
   python3 grants.py stats
   ```
   The LIVE site (artaquest.org /outreach/) only reflects the new catalogue after a **theme push**
   (`studio push --options themes --remote-site https://artaquest.org`). Do NOT auto-deploy every
   round — batch deploys, and only when the user asks (a push ships the whole theme). After a push the
   site re-imports the catalogue automatically on the first request (filemtime-gated).
6. **Append a line** to `LOG.md`: date · targets tried · new programs added · current dated-deadline count.
7. Stop. The next scheduled fire repeats with a fresh angle.

## Hard rules (accuracy first — the user demanded triple-checked facts)
- **Never invent** a deadline, amount, or acceptance rate. Unknown ⇒ mark unclear/low-confidence.
- Every program must cite the **official page + one independent source** (done inside the workflow).
- A US/foreign funder that funds only its own country ⇒ `eligibility_canadian_charity: "no"`
  unless it offers **equivalency determination / fiscal sponsorship** (then `via_equivalency_or_sponsor`).
- **Framing (important):** ArtaQuest has THREE fundable programmes — (a) the open-education
  **platform**, (b) it **funds/commissions content creators to PRODUCE educational material**
  (an OER-production programme = **direct charitable activity**, broadly fundable: target OER,
  edtech, media-for-good, digital-public-goods, journalism/creator-support, education-innovation
  funders), and (c) learner **bursaries**. Lead with (a)/(b). Bursary caveat: almost all funders
  **prohibit re-granting cash to individuals**, so fund (c) from **unrestricted prize cash** ArtaQuest
  controls. Content-commissioning (b) is NOT subject to the regranting restriction.
- Keep `DEFAULT_TARGETS` to ~12/iteration so a sequential run stays well under rate limits.

## Re-running / renewing
- The scheduled job is a **durable cron** (survives restarts) but **recurring crons auto-expire
  after 7 days** — ask the user to say "keep the grant cycle going" to renew, or re-create it.
- To pause: delete the cron (CronList → CronDelete). To run one round manually: do steps 1-6 by hand.
