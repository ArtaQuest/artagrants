# artagrants

The funding research behind **[ArtaQuest](https://artaquest.com)** — a Canadian registered charity
running a free, multilingual platform for citable, reproducible work.

This repository is the **source of record** for the funder catalogue the site serves at
[artaquest.com/sponsors](https://artaquest.com/sponsors). The platform repository does not author
it; it syncs `catalogue/outreach-grants.json` from here.

Two kinds of thing live in it:

| | |
|---|---|
| **The data** | `store.json` — 266 funding programmes, each with eligibility, deadline, amount, application route and the evidence that was read to establish them. `EXCLUDED.md` — every funder checked and **rejected**, with the reason. |
| **The toolchain** | `grants.py` — ingest, verify, re-check, build a calendar, export the catalogue. Dependency-free Python 3, no packages to install. |

## Why the rejections are the valuable half

`EXCLUDED.md` is longer than the catalogue, and deliberately so. Most funding research dies by
re-discovery: the same dead end is found, investigated and abandoned every few months because
nobody wrote down that it was already checked. Every entry there names what was read and why it
failed, so it is never researched twice.

The single most common failure is not a dead link — it is **direction of money**. A page headed
"partnerships" is very often an advertising-sales, licensing, affiliate or subscription desk: the
company *sells* sponsorship rather than giving it. A triple-check of all 52 corporate prospects on
2026-08-02 found this in 45 of them. Not one of the 52 survived unchanged.

The line the catalogue holds:

> A **donation** — free or granted seats, licences, compute — or a real application for money
> stays. A **discount on a purchase**, an **affiliate scheme**, an **ad-sales desk**, or a **cold
> email to a company with no programme** goes.

## Use

```bash
python3 grants.py stats                 # what is in the store
python3 grants.py build                 # → artaquest_grants.ics, report.md, schedule.csv
python3 grants.py export                # → catalogue/outreach-grants.json (what the site serves)
python3 grants.py stale 10              # the re-verification queue, soonest first
python3 grants.py checked <slug> "note" # record that you re-verified one
python3 grants.py ingest waves/x.json label   # add a research wave
python3 grants.py urls                  # link-rot sweep
```

Everything resolves from the directory `grants.py` sits in. `ARTAGRANTS_DIR` overrides where the
data lives; `AQ_CATALOGUE` overrides where `export` writes.

`artaquest_grants.ics` is importable into any calendar — one event per dated deadline, plus
check-ins spread across the quiet weeks, with staged reminders at 60/30/14/7/1 days.

## Reading a record

`store.json` entries carry `eligibility_canadian_charity` and `eligibility_international` as
enums, an `amount_notes` that is honest about cash versus in-kind, and `verification_notes` saying
what was actually read and when. `exclude: true` with an `exclude_reason` drops an entry from the
exported catalogue while keeping its research — that is how a rejection is recorded, so restoring
one is a single flag.

Dates are the thing most likely to be wrong. `estimated: true` means a cycle was rolled forward,
not confirmed; treat it as a prompt to check, never as a deadline. A funder's own page is the only
authority, and `grants.py stale` exists to keep pushing you back to it.

## Scope, honestly

This is one charity's working research, not a general funding database. Eligibility is judged for
a **Canadian registered charity, not a US 501(c)(3)**, running an online-only global platform —
which is exactly the profile that most US-locked and geography-locked programmes exclude. If your
organisation differs, entries marked ineligible here may well be open to you, and the recorded
reason will usually tell you.

Nothing here is financial or legal advice.

## Licence

Code (`*.py`, `*.js`) — **MIT**. Data (`store.json`, `catalogue/`, `waves/`, `EXCLUDED.md`,
`report.md`, `schedule.csv`, `*.ics`) — **CC0 1.0**, public domain. Take it.

Funder names, contact addresses and programme descriptions are facts about public programmes,
recorded from those programmes' own public pages.
