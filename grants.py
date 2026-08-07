#!/usr/bin/env python3
"""ArtaQuest grant pipeline: ingest researched programs -> canonical store -> .ics + report.

Usage:
  grants.py ingest <file> [label]   # merge a workflow task-output (or programs array) into store.json
  grants.py build                   # (re)generate artaquest_grants.ics + report.md + schedule.csv from store.json
  grants.py stats                   # quick counts
"""
import json, os, sys, re, hashlib
from datetime import date, datetime, timedelta

# Everything resolves from the directory this file sits in, so a clone works anywhere and the
# operator's long-running copy at ~/.artaquest-dev/grants keeps behaving exactly as before —
# same file, same answer, no fork between the checkout and the machine that runs the cycle.
# $ARTAGRANTS_DIR overrides it when the data lives somewhere other than beside the script.
DIR = os.environ.get("ARTAGRANTS_DIR") or os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(DIR, "store.json")
ICS = os.path.join(DIR, "artaquest_grants.ics")
REPORT = os.path.join(DIR, "report.md")
CSV = os.path.join(DIR, "schedule.csv")
TODAY = date.today()
WINDOW_END = TODAY + timedelta(days=395)  # sliding ~13-month ICS/report window

os.makedirs(DIR, exist_ok=True)

# ----------------------------------------------------------------- store io
def load_store():
    if not os.path.exists(STORE):
        return []
    return json.load(open(STORE, encoding="utf-8"))

def save_store(progs):
    json.dump(progs, open(STORE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

def key_of(p):
    return norm(p.get("funder")) + "::" + norm(p.get("program"))

CONF_RANK = {"high": 3, "medium": 2, "low": 1, None: 0, "": 0}

def completeness(p):
    score = 0
    if p.get("next_deadline"): score += 1
    if p.get("official_url"): score += 1
    if p.get("amount_max") or p.get("amount_min") or p.get("amount_notes"): score += 1
    if p.get("verified"): score += 2
    score += CONF_RANK.get(p.get("final_confidence") or p.get("overall_confidence"), 0)
    return score

# ----------------------------------------------------------------- ingest
def extract_programs(path):
    raw = open(path, encoding="utf-8", errors="replace").read()
    raw = raw.strip()
    dec = json.JSONDecoder()
    # plain array?
    if raw.startswith("["):
        return dec.raw_decode(raw)[0]
    k = raw.find('"generated_for"')
    if k == -1:
        k = raw.find('"programs"')
    if k == -1:
        # maybe whole file is the result object
        try:
            obj = dec.raw_decode(raw[raw.find('{'):])[0]
            return obj.get("programs", [])
        except Exception:
            return []
    start = raw.rfind("{", 0, k)
    obj, _ = dec.raw_decode(raw[start:])
    return obj.get("programs", [])

def ingest(path, label="wave"):
    incoming = extract_programs(path)
    for p in incoming:
        p.setdefault("_source", label)
        normalize_program(p)
    store = load_store()
    by_key = {key_of(p): p for p in store if key_of(p).strip(": ")}
    added = updated = 0
    for p in incoming:
        k = key_of(p)
        if not k.strip(": "):
            continue
        if k in by_key:
            if completeness(p) > completeness(by_key[k]):
                p["_source"] = by_key[k].get("_source", label) + "+" + label
                by_key[k] = p
                updated += 1
        else:
            by_key[k] = p
            added += 1
    save_store(list(by_key.values()))
    print(f"ingest[{label}] from {os.path.basename(path)}: {len(incoming)} incoming -> +{added} new, {updated} upgraded. store now {len(by_key)}.")

# ----------------------------------------------------------------- date parsing
MONTHS = {m.lower(): i for i, m in enumerate(
    ["January","February","March","April","May","June","July","August",
     "September","October","November","December"], start=1)}
for ab, full in [("jan",1),("feb",2),("mar",3),("apr",4),("jun",6),("jul",7),
                 ("aug",8),("sep",9),("sept",9),("oct",10),("nov",11),("dec",12)]:
    MONTHS[ab] = full
MONTH_RE = "(" + "|".join(sorted(MONTHS.keys(), key=len, reverse=True)) + ")"

def _mk(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return date(y, m, 28)

def parse_deadline(text, dtype):
    """Return (date|None, estimated:bool)."""
    if not text:
        return None, False
    t = text.strip()
    est = bool(re.search(r"estimat|expected|approx|likely|~|tbc|tbd|anticipat", t, re.I))
    # 1. ISO full date
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", t)
    if m:
        return _mk(int(m[1]), int(m[2]), int(m[3])), est
    # 2. "Month DD, YYYY"
    m = re.search(MONTH_RE + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})", t, re.I)
    if m:
        return _mk(int(m[3]), MONTHS[m[1].lower()], int(m[2])), est
    # 3. "DD Month YYYY"
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + MONTH_RE + r"\.?\s+(20\d{2})", t, re.I)
    if m:
        return _mk(int(m[3]), MONTHS[m[2].lower()], int(m[1])), est
    # 4. ISO year-month
    m = re.search(r"\b(20\d{2})-(\d{1,2})\b", t)
    if m:
        return _mk(int(m[1]), int(m[2]), 15), True
    # 5. "Month YYYY"
    m = re.search(MONTH_RE + r"\.?\s+(20\d{2})", t, re.I)
    if m:
        return _mk(int(m[2]), MONTHS[m[1].lower()], 15), True
    # 6. season/qualifier + year
    m = re.search(r"(early|mid|late|spring|summer|fall|autumn|winter|q1|q2|q3|q4)\s*(?:[-\s]\w+)?\s*(20\d{2})", t, re.I)
    if m:
        q = m[1].lower(); y = int(m[2])
        mm = {"early":3,"mid":6,"late":10,"spring":4,"summer":7,"fall":10,"autumn":10,
              "winter":1,"q1":2,"q2":5,"q3":8,"q4":11}[q]
        return _mk(y, mm, 15), True
    # 7. bare year
    m = re.search(r"\b(20\d{2})\b", t)
    if m:
        return _mk(int(m[1]), 6, 15), True
    return None, est

def clean_for_parse(text):
    """Isolate the operative deadline from explanatory prose.

    Profiler notes often mention *other* dates: '(today is 2026-06-03)', past
    cycles ('the 2025 cycle closed Feb 7, 2025'), etc. The real next date is
    almost always stated first, before any '('. Strip the noise, prefer the head."""
    if not text:
        return text
    t = re.sub(r"today is\s*20\d{2}-\d{1,2}-\d{1,2}", "", text, flags=re.I)
    t = re.sub(r"\b(?:was|were|closed|passed|previous(?:ly)?|last (?:year|cycle)|"
               r"in 20(?:1\d|2[0-5])|20(?:1\d|2[0-5]) cycle)\b.*", "", t, flags=re.I)
    head = re.split(r"\(", t, maxsplit=1)[0]
    # negative phrases => there is no real fixed date, ignore any number that follows
    if re.search(r"\b(no (?:open|single|fixed|public|standing|scheduled|set|specific)\b|"
                 r"unknown|none announced|none\b|not yet (?:announced|published|set)|"
                 r"no future|no deadline|year-round|anytime|ongoing)", head, re.I):
        return ""
    return head if re.search(r"20\d{2}", head) else t

def resolve_date(p):
    """Return (date|None, estimated). Roll past annual/fixed/closed dates forward a year."""
    dtype = p.get("deadline_type")
    # rolling & invitation-only never carry a trustworthy hard date -> handled as check-ins
    if dtype in ("rolling", "invitation_only"):
        return None, False
    d, est = parse_deadline(clean_for_parse(p.get("next_deadline")), dtype)
    if d is None:
        return None, est
    # A resolved date equal to "today" from a non-fixed cycle is almost always a parse
    # artifact (e.g. an embedded "as of June 2026"); don't surface it as a real deadline.
    if d == TODAY and dtype not in ("fixed_date", "annual_recurring"):
        return None, est
    if d < TODAY:
        if dtype in ("annual_recurring", "fixed_date", "closed", "unknown"):
            for _ in range(3):
                d = _mk(d.year + 1, d.month, d.day)
                est = True
                if d >= TODAY:
                    break
        if d < TODAY:
            return None, est
    return d, est

# ----------------------------------------------------------------- eligibility
ENUM_CA = {"yes", "no", "unclear", "via_equivalency_or_sponsor"}
ENUM_INT = {"yes", "no", "unclear"}

def coerce_ca(v):
    """Map a (possibly prose) eligibility value back to the enum. Verifiers sometimes
    return a full sentence as the corrected value; normalize it so logic stays sound.
    Negation is checked FIRST so 'NOT via equivalency/sponsor' resolves to 'no'."""
    s = (v or "").strip().lower()
    if s in ENUM_CA:
        return s
    if ("not via" in s or s.startswith("no") or "cannot" in s or "ineligible" in s
            or "not eligible" in s or "funds individual" in s or "individuals, not org" in s
            or "does not fund organi" in s or "us-only" in s or "u.s.-only" in s or "only us" in s):
        return "no"
    if "equivalen" in s or "fiscal spons" in s or "donor advised" in s or "kbfus" in s:
        return "via_equivalency_or_sponsor"
    if s.startswith("yes") or "fully eligible" in s or "is eligible" in s or "can apply" in s or "eligible" in s:
        return "yes"
    return "unclear"

def coerce_int(v):
    s = (v or "").strip().lower()
    if s in ENUM_INT:
        return s
    if s.startswith("no") or "domestic only" in s or ("only" in s and "country" in s):
        return "no"
    if s.startswith("yes") or "worldwide" in s or "global" in s or "international" in s or "any country" in s:
        return "yes"
    return "unclear"

def normalize_program(p):
    # Re-derive from the preserved prose note if we stored one, so this is idempotent
    # and a later logic fix re-corrects an earlier mis-coercion.
    raw_ca = p.get("_elig_ca_note") or p.get("eligibility_canadian_charity")
    raw_int = p.get("_elig_int_note") or p.get("eligibility_international")
    if raw_ca and raw_ca not in ENUM_CA:
        p["_elig_ca_note"] = raw_ca       # preserve the verifier's prose
    p["eligibility_canadian_charity"] = coerce_ca(raw_ca)
    if raw_int and raw_int not in ENUM_INT:
        p["_elig_int_note"] = raw_int
    p["eligibility_international"] = coerce_int(raw_int)
    return p

def is_ineligible(p):
    # Manual exclusion: a funder verified as not-pursuable for ArtaQuest specifically (wrong
    # category, affiliate-only, etc.) — keeps the real eligibility fields honest while dropping it
    # from the site catalogue. See exclude_reason for the justification.
    if p.get("exclude"):
        return True
    ca = p.get("eligibility_canadian_charity")
    intl = p.get("eligibility_international")
    return ca == "no" and intl == "no"

def elig_short(p):
    ca = {"yes":"CA✓","no":"CA✗","unclear":"CA?","via_equivalency_or_sponsor":"CA~equiv"}.get(
        p.get("eligibility_canadian_charity"), "CA?")
    intl = {"yes":"Intl✓","no":"Intl✗","unclear":"Intl?"}.get(p.get("eligibility_international"), "Intl?")
    return ca + "/" + intl

# The catalogue is READ BY PEOPLE, and it lands in fixed-width DB columns
# (aq_grants: title/funder VARCHAR(255), country VARCHAR(128), amount_display VARCHAR(128);
# summary/red_flags are TEXT). Slicing a string at a byte count cuts it mid-word — every one of
# the 52 industry-sponsor rows shipped an amount_display ending "...no fixed figure invent" and
# a summary ending mid-sentence, and the DB then silently cut title/funder/country again on top.
# Cut on a boundary a reader recognises, and only mark the cut when one actually happened.
def _fit(s, n):
    """Longest prefix of s whose UTF-8 encoding fits in n BYTES, never splitting a character."""
    return s.encode("utf-8")[:n].decode("utf-8", "ignore")

def clip(s, n):
    # MEASURE IN BYTES, NOT CHARACTERS. The limits are MySQL VARCHAR(n) widths, which count bytes,
    # and this catalogue is full of em dashes and ellipses at 3 bytes each — so a 128-CHARACTER
    # amount_display was 129 bytes, the row was rejected outright ("the supplied value may be too
    # long or contains invalid data"), and five entries vanished from the catalogue with no error
    # surfaced anywhere. Worse, the PHP importer's substr() cut at a byte offset and could split a
    # character in half, producing invalid UTF-8. Budget 3 bytes for the ellipsis when we add one.
    s = " ".join(str(s or "").split())
    if len(s.encode("utf-8")) <= n:
        return s
    head = _fit(s, n)
    # Prefer ending on a completed sentence.
    for end in (". ", "! ", "? "):
        i = head.rfind(end)
        if i >= n * 0.55:
            return head[: i + 1].strip()
    # A clause boundary is the next best thing, but ending on a bare ";" reads as a glitch — mark it.
    i = head.rfind("; ")
    if i >= n * 0.55:
        return _fit(head[:i].strip(), n - 3) + "…"
    i = head.rfind(" ")
    out = (head[:i] if i > 0 else head).rstrip(" ,;:—-")
    return _fit(out, n - 3) + "…"   # the ellipsis itself is 3 bytes — leave room for it

def amount_str(p):
    cur = p.get("amount_currency") or ""
    lo, hi = p.get("amount_min"), p.get("amount_max")
    cor = p.get("amount_corrected")
    if cor:
        return cor
    def fmt(x):
        try:
            return f"{int(float(str(x).replace(',',''))):,}"
        except Exception:
            return str(x)
    if lo and hi:
        if fmt(lo) == fmt(hi):
            return f"{cur} {fmt(hi)}".strip()
        return f"{cur} {fmt(lo)}–{fmt(hi)}".strip()
    if hi:
        return f"up to {cur} {fmt(hi)}".strip()
    if lo:
        return f"from {cur} {fmt(lo)}".strip()
    return clip(p.get("amount_notes") or "not specified", 128)

# ----------------------------------------------------------------- ICS helpers
def esc(s):
    s = str(s or "")
    s = s.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")
    return s

def fold(line):
    out = []
    b = line.encode("utf-8")
    while len(b) > 73:
        cut = 73
        while (b[cut] & 0xC0) == 0x80:  # don't split a utf-8 multibyte char
            cut -= 1
        out.append(b[:cut].decode("utf-8"))
        b = b" " + b[cut:]
    out.append(b.decode("utf-8"))
    return "\r\n".join(out)

def uid_of(p):
    h = hashlib.sha1(key_of(p).encode("utf-8")).hexdigest()[:16]
    return f"aq-{h}@artaquest.org"

DTSTAMP = TODAY.strftime("%Y%m%dT000000Z")

def vevent(p, d, kind, estimated):
    lines = ["BEGIN:VEVENT", f"UID:{uid_of(p)}", f"DTSTAMP:{DTSTAMP}"]
    end = d + timedelta(days=1)
    lines.append(f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}")
    lines.append(f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}")
    if kind == "deadline":
        icon = "📅" + ("≈" if estimated else "")
        summ = f"{icon} Grant deadline: {p.get('program')} ({p.get('funder')})"
        alarms = [60, 30, 14, 7, 1]
    else:
        summ = f"🔁 Grant check-in: {p.get('program')} ({p.get('funder')})"
        alarms = [3]
    lines.append("SUMMARY:" + esc(summ))
    # description
    parts = [
        f"Funder: {p.get('funder')}",
        f"Program: {p.get('program')}",
        f"Eligibility — Canadian charity: {p.get('eligibility_canadian_charity')}; International: {p.get('eligibility_international')}",
        f"Bursary regranting allowed: {p.get('allows_bursaries_regranting')}",
        f"Amount: {amount_str(p)}",
        f"Acceptance rate: {p.get('acceptance_rate') or 'not published'}",
        f"Fit: {p.get('fit_score')}/5   Confidence: {p.get('final_confidence') or p.get('overall_confidence')}",
        f"Deadline type: {p.get('deadline_type')}",
        f"Stated timing: {p.get('next_deadline')}",
    ]
    if estimated:
        parts.append("⚠ DATE IS ESTIMATED from prior cycles — confirm the exact date on the official site.")
    if kind == "checkin":
        parts.append("No fixed annual deadline (rolling / invitation / watch). This is a periodic prompt to apply, check status, or build the relationship.")
    if p.get("who_can_apply"):
        parts.append("Who can apply: " + p["who_can_apply"][:300])
    if p.get("application_process"):
        parts.append("Process: " + p["application_process"][:300])
    if p.get("red_flags"):
        parts.append("⚠ Flags: " + p["red_flags"][:300])
    if p.get("verify_discrepancies"):
        parts.append("Verify notes: " + p["verify_discrepancies"][:200])
    if p.get("official_url"):
        parts.append("Apply: " + p["official_url"])
    parts.append("— Always confirm eligibility, deadline & amount on the funder's official page before applying.")
    desc = "  •  ".join(x for x in parts if x and "None" not in x[:8])
    lines.append("DESCRIPTION:" + esc(desc[:1800]))
    if p.get("official_url"):
        lines.append("URL:" + esc(p["official_url"]))
    lines.append("CATEGORIES:ArtaQuest Grants")
    lines.append("TRANSP:TRANSPARENT")
    lines.append("STATUS:CONFIRMED")
    for a in alarms:
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY",
                  f"DESCRIPTION:{esc(('T-%dd: ' % a) + summ)}",
                  f"TRIGGER:-P{a}D", "END:VALARM"]
    lines.append("END:VEVENT")
    return "\r\n".join(fold(l) for l in lines)

# ----------------------------------------------------------------- build
def build():
    store = load_store()
    elig = [p for p in store if not is_ineligible(p)]
    ineligible = [p for p in store if is_ineligible(p)]

    dated, undated = [], []
    for p in elig:
        d, est = resolve_date(p)
        if d is not None and d <= WINDOW_END + timedelta(days=400):
            dated.append((d, est, p))
        else:
            undated.append(p)

    dated.sort(key=lambda x: x[0])
    occupied = {d.isocalendar()[:2] for d, _, _ in dated if d <= WINDOW_END}

    # empty weeks to spread the no-fixed-date programs across, for weekly cadence
    empty_weeks = []
    w = TODAY + timedelta(days=(1 - TODAY.weekday()) % 7 or 7)  # next Tuesday
    while w <= WINDOW_END:
        if w.isocalendar()[:2] not in occupied:
            empty_weeks.append(w)
        w += timedelta(days=7)

    undated.sort(key=lambda p: (
        0 if p.get("eligibility_international") == "yes" or
             p.get("eligibility_canadian_charity") in ("yes", "via_equivalency_or_sponsor") else 1,
        -(p.get("fit_score") or 0)))

    events = []
    for d, est, p in dated:
        events.append((d, vevent(p, d, "deadline", est)))
    for i, p in enumerate(undated):
        if i < len(empty_weeks):
            d = empty_weeks[i]
        else:
            d = (empty_weeks[-1] if empty_weeks else TODAY) + timedelta(days=7 * (i - len(empty_weeks) + 1))
        events.append((d, vevent(p, d, "checkin", False)))

    events.sort(key=lambda x: x[0])
    cal = ["BEGIN:VCALENDAR", "VERSION:2.0",
           "PRODID:-//ArtaQuest Foundation//Grant Schedule//EN",
           "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
           "X-WR-CALNAME:ArtaQuest Grant Deadlines",
           "X-WR-CALDESC:Year-round grant application deadlines & check-ins for ArtaQuest Foundation",
           "X-WR-TIMEZONE:America/Toronto"]
    cal = [fold(l) for l in cal]
    cal += [ev for _, ev in events]
    cal.append("END:VCALENDAR")
    open(ICS, "w", encoding="utf-8").write("\r\n".join(cal) + "\r\n")

    write_report(dated, undated, ineligible)
    write_csv(events_meta(dated, undated))
    print(f"BUILD OK -> {ICS}")
    print(f"  store={len(store)}  eligible={len(elig)}  ineligible={len(ineligible)}")
    print(f"  calendar events: {len(events)}  (dated deadlines={len(dated)}, check-ins={len(undated)})")
    print(f"  report -> {REPORT}")
    print(f"  csv    -> {CSV}")

def events_meta(dated, undated):
    rows = []
    for d, est, p in dated:
        rows.append((d, "deadline", est, p))
    return rows

def write_csv(rows):
    import csv as csvmod
    with open(CSV, "w", newline="", encoding="utf-8") as f:
        wri = csvmod.writer(f)
        wri.writerow(["Subject", "Start Date", "All Day Event", "Description"])
        for d, kind, est, p in sorted(rows, key=lambda r: r[0]):
            subj = f"Grant deadline: {p.get('program')} ({p.get('funder')})"
            wri.writerow([subj, d.strftime("%m/%d/%Y"), "True",
                          f"{elig_short(p)} | {amount_str(p)} | fit {p.get('fit_score')}/5 | {p.get('official_url')}"])

def md_table(progs_with_dates):
    out = ["| Deadline | Program | Funder | Eligibility | Amount | Fit | Conf | Apply |",
           "|---|---|---|---|---|---|---|---|"]
    for d, est, p in progs_with_dates:
        ds = d.strftime("%Y-%m-%d") + ("≈" if est else "")
        url = p.get("official_url") or ""
        out.append(f"| {ds} | {p.get('program')} | {p.get('funder')} | {elig_short(p)} | "
                   f"{amount_str(p)} | {p.get('fit_score')}/5 | "
                   f"{p.get('final_confidence') or p.get('overall_confidence')} | "
                   f"{'['+'link'+']('+url+')' if url else ''} |")
    return "\n".join(out)

def write_report(dated, undated, ineligible):
    rolling = [p for p in undated if p.get("deadline_type") == "rolling"]
    invite = [p for p in undated if p.get("deadline_type") == "invitation_only"]
    other = [p for p in undated if p not in rolling and p not in invite]
    lines = []
    lines.append(f"# ArtaQuest Foundation — Global Funding Schedule\n")
    lines.append(f"_Generated {TODAY.isoformat()} · window through {WINDOW_END.isoformat()} · "
                 f"{len(load_store())} programs researched and independently verified._\n")
    lines.append("> **Profile assumed:** Canadian registered charity, three fundable programmes — **(a)** free open-education platform (aggregates the best free learning content); **(b)** **funds/commissions content creators directly to produce educational material** (an OER-production / content-commissioning programme — *direct* charitable activity); **(c)** global learner bursary funds.\n")
    lines.append("## ⚠ Read first — how to frame the ask\n")
    lines.append("1. **Lead with content-creation and the platform — not bursaries.** Paying/commissioning creators to **produce** open educational material the charity publishes is **direct charitable program activity** (you own the output), so it is **broadly fundable** — OER, edtech, media-for-good, digital-public-goods and creator-support funders all fit. The **bursary leg is the hard part**: almost every funder **prohibits re-granting cash to individuals** (a CRA \"direction & control\" issue), so fund bursaries from **unrestricted prize/fellowship cash you control**. The `Bursary regranting allowed` field flags the restriction per funder; content-commissioning is not subject to it.\n")
    lines.append("2. **Dates marked ≈ are estimated** from prior cycles — the funder hasn't published the next date yet. **Confirm every deadline on the official page before relying on it.** This list is a research aid, not a guarantee.\n")
    lines.append(f"## A. Fixed & annual deadlines — ranked by date ({len(dated)})\n")
    lines.append(md_table(dated))
    lines.append(f"\n## B. Rolling / apply-anytime ({len(rolling)})\n")
    lines.append(md_table([(TODAY, False, p) for p in rolling]).replace("| Deadline |", "| (rolling) |"))
    lines.append(f"\n## C. Invitation-only / relationship-building ({len(invite)})\n")
    lines.append(md_table([(TODAY, False, p) for p in invite]).replace("| Deadline |", "| (by invite) |"))
    if other:
        lines.append(f"\n## D. Other / status unconfirmed ({len(other)})\n")
        lines.append(md_table([(TODAY, False, p) for p in other]).replace("| Deadline |", "| (TBC) |"))
    if ineligible:
        lines.append(f"\n## E. Researched but likely ineligible ({len(ineligible)})\n")
        lines.append("_Funds only its own country's organisations, with no equivalency/fiscal-sponsor route for a Canadian charity._\n")
        for p in ineligible:
            lines.append(f"- **{p.get('program')}** ({p.get('funder')}) — {p.get('red_flags') or 'domestic-only'}".replace("\n", " ")[:300])
    open(REPORT, "w", encoding="utf-8").write("\n".join(lines) + "\n")

# ----------------------------------------------------------------- export catalog (for the site)
# THE CATALOGUE IS PUBLISHED INTO THIS REPOSITORY, not written into a site checkout. This used to
# point straight at ~/Studio/artaquest/wp-content/..., which meant `export` only worked on one
# laptop and the site's copy had no traceable origin. Now the export lands in catalogue/ here and
# the site SYNCS it (tools/grants-sync.mjs in the platform repo), so the data has one source and
# the copy downstream can be checked against it. $AQ_CATALOGUE still overrides the destination.
THEME_DATA = os.environ.get("AQ_CATALOGUE") or os.path.join(DIR, "catalogue", "outreach-grants.json")

# Approximate FX → CAD (mid-2026). Points/capacity only need ballpark sizing, not trading precision.
FX_CAD = {
    "CAD": 1.0, "USD": 1.37, "EUR": 1.48, "GBP": 1.74, "CHF": 1.53, "AUD": 0.91, "NZD": 0.84,
    "HKD": 0.175, "JPY": 0.0094, "CNY": 0.19, "INR": 0.0164, "AED": 0.373, "QAR": 0.376,
    "SAR": 0.365, "SGD": 1.02, "ZAR": 0.075, "BRL": 0.25, "MXN": 0.080, "SEK": 0.13,
    "DKK": 0.198, "NOK": 0.125, "KRW": 0.00099, "PHP": 0.024, "PKR": 0.0049, "NGN": 0.00090,
}

def _num(s):
    s = re.sub(r"[, ]", "", str(s or ""))
    m = re.search(r"\d+(?:\.\d+)?", s)
    return float(m.group()) if m else None

def grant_value_cad(p):
    """Representative grant size in CAD (prefer the max award)."""
    cur = (p.get("amount_currency") or "CAD").strip().upper()[:3]
    fx = FX_CAD.get(cur, 1.0)
    val = _num(p.get("amount_max")) or _num(p.get("amount_min"))
    if val is None:
        val = _num(p.get("amount_corrected")) or _num(p.get("amount_notes"))
    if val is None:
        return 0
    return int(round(val * fx))

def eligible_with_slugs(store):
    """The exported (eligible, actionable) grants paired with their stable catalogue slug.
    Single source of truth for slugs so export / verify / apply all agree."""
    out, slugs = [], set()
    for p in store:
        if is_ineligible(p):
            continue
        d, _ = resolve_date(p)
        if d is None and p.get("deadline_type") == "closed":
            continue  # closed with no resolvable next cycle → not actionable
        base = (norm(p.get("funder")) + "-" + norm(p.get("program"))).replace(" ", "-")[:70].strip("-")
        slug = base or ("grant-" + str(len(out)))
        i = 2
        while slug in slugs:
            # rstrip the hyphen before appending the counter. Without it a base that happens to be
            # cut at a word boundary yields "...innovation--2", and WordPress's sanitize_title()
            # collapses the double hyphen on import — so the slug in this file was never the slug
            # in the database, and anything comparing the two saw a phantom mismatch.
            slug = (base[:64].rstrip("-") + "-" + str(i)); i += 1
        slugs.add(slug)
        out.append((slug, p))
    return out

def export_catalog(path=None):
    path = path or THEME_DATA
    store = load_store()
    out = []
    for slug, p in eligible_with_slugs(store):
        d, est = resolve_date(p)
        cad = grant_value_cad(p)
        summary = clip(p.get("who_can_apply") or p.get("application_process") or p.get("verification_notes") or "", 2000)
        out.append({
            "slug": slug,
            "title": clip(p.get("program") or p.get("funder"), 255),
            "funder": clip(p.get("funder"), 255),
            "url": p.get("official_url") or "",
            "country": clip(p.get("country") or "", 128),
            "category": clip(p.get("category") or "", 64),
            "currency": (p.get("amount_currency") or "").upper()[:8],
            "amount_cad": cad,
            "amount_display": clip(amount_str(p), 128),
            "deadline": d.isoformat() if d else "",
            "deadline_type": p.get("deadline_type") or "",
            "estimated": bool(est),
            "eligibility_ca": p.get("eligibility_canadian_charity") or "",
            "eligibility_intl": p.get("eligibility_international") or "",
            "allows_regranting": p.get("allows_bursaries_regranting") or "",
            "fit": int(p.get("fit_score") or 0),
            "confidence": p.get("final_confidence") or p.get("overall_confidence") or "",
            "capacity": max(1, round(cad / 10000)) if cad else 1,
            "points": cad,
            "summary": summary,
            "red_flags": clip(p.get("red_flags") or "", 2000),
        })
    out.sort(key=lambda g: (g["deadline"] or "9999-99-99", -g["fit"]))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    tot_pts = sum(g["points"] for g in out)
    tot_slots = sum(g["capacity"] for g in out)
    dated = sum(1 for g in out if g["deadline"])
    print(f"exported {len(out)} grants → {path}")
    print(f"  dated={dated}  total capacity slots={tot_slots}  total points pool={tot_pts:,}")

VERIFY_WF_TEMPLATE = r'''export const meta = {
  name: 'aq-verify-dates',
  description: 'Confirm each grant deadline by visiting its official page',
  phases: [{ title: 'Verify' }],
}
const GRANTS = /*__GRANTS__*/;
const TODAY = '2026-06-03';
const WINDOW_END = '2027-06-30';
const SCHEMA = {
  type: 'object',
  properties: {
    confirmed_deadline: { type: 'string' },
    deadline_type: { type: 'string', enum: ['fixed_date', 'annual_recurring', 'rolling', 'invitation_only', 'closed', 'unknown'] },
    changed: { type: 'boolean' },
    confidence: { type: 'string', enum: ['high', 'medium', 'low'] },
    source_url: { type: 'string' },
    page_loaded: { type: 'boolean' },
    note: { type: 'string' },
  },
  required: ['confirmed_deadline', 'deadline_type', 'confidence', 'source_url'],
};
const CHUNK = 5;
const out = [];
for (let i = 0; i < GRANTS.length; i += CHUNK) {
  const batch = GRANTS.slice(i, i + CHUNK);
  const res = await parallel(batch.map(g => () => agent(
    `Confirm the NEXT application deadline for this grant, by VISITING ITS OFFICIAL PAGE.\n` +
    `Funder: ${g.funder}\nProgram: ${g.program}\nOfficial URL: ${g.url}\nCurrently recorded: "${g.current}" (type ${g.type})\n\n` +
    `Use WebFetch on the official URL FIRST (load WebFetch/WebSearch via ToolSearch if needed). If it is blocked / JS-only / has no date, use WebSearch ("${g.funder} ${g.program} deadline 2026 2027 apply") and read a reputable current result. Today is ${TODAY}; we want the NEXT cycle between ${TODAY} and ${WINDOW_END} (roll a past annual date forward to its next edition).\n` +
    `Return: confirmed_deadline = the next deadline as YYYY-MM-DD when there is a fixed/annual date, else "" (for rolling / invitation_only / closed / unknown); deadline_type; changed = true if it differs from what was recorded; confidence (use "high" ONLY if you saw an explicit date on the official page or an unambiguous current reputable source, "medium" if estimated from prior cycles, "low" if you could not confirm); source_url = the exact page you confirmed from; page_loaded = whether the official page actually loaded; note = the literal date text you saw. NEVER invent a date — if you cannot confirm, confidence "low" and confirmed_deadline "".`,
    { label: `date:${g.funder}`.slice(0, 50), phase: 'Verify', schema: SCHEMA }
  )));
  res.forEach((r, j) => { if (r) { r.slug = batch[j].slug; out.push(r); } });
  log(`verified ${out.length}/${GRANTS.length} deadlines`);
}
return { corrections: out, count: out.length };
'''

def emit_verify_wf(path=None):
    path = path or os.path.join(DIR, "verify_dates_wf.js")
    store = load_store()
    grants = [{
        "slug": slug,
        "funder": (p.get("funder") or "")[:90],
        "program": (p.get("program") or "")[:120],
        "url": p.get("official_url") or "",
        "current": (p.get("next_deadline") or "")[:140],
        "type": p.get("deadline_type") or "",
    } for slug, p in eligible_with_slugs(store)]
    js = VERIFY_WF_TEMPLATE.replace("/*__GRANTS__*/", json.dumps(grants, ensure_ascii=False))
    open(path, "w", encoding="utf-8").write(js)
    print(f"emitted verify workflow for {len(grants)} grants → {path}")

def apply_dates(corr_path):
    data = json.load(open(corr_path, encoding="utf-8"))
    corr = data.get("corrections", data) if isinstance(data, dict) else data
    store = load_store()
    by_slug = {slug: p for slug, p in eligible_with_slugs(store)}
    changed = confirmed = skipped = 0
    for c in corr:
        p = by_slug.get(c.get("slug"))
        if not p:
            continue
        if c.get("confidence") == "low" or not c.get("source_url"):
            skipped += 1
            continue
        ntype = c.get("deadline_type") or p.get("deadline_type")
        ndate = (c.get("confirmed_deadline") or "").strip()
        if ndate and re.match(r"^\d{4}-\d{2}-\d{2}$", ndate):
            nd = ndate
        elif ntype == "rolling":
            nd = "Rolling — applications accepted year-round"
        elif ntype == "invitation_only":
            nd = "By invitation only — no public deadline"
        elif ntype == "closed":
            nd = "Closed — no current round"
        else:
            nd = p.get("next_deadline")
        prev = p.get("next_deadline")
        p["next_deadline"], p["deadline_type"] = nd, ntype
        p["_date_source"] = c.get("source_url")
        p["_date_note"] = (c.get("note") or "")[:200]
        p["_date_checked"] = TODAY.isoformat()
        if c.get("changed") or nd != prev:
            changed += 1
        else:
            confirmed += 1
    save_store(store)
    print(f"apply-dates: {changed} updated, {confirmed} confirmed-unchanged, {skipped} low-confidence/unsourced skipped (of {len(corr)})")

def stats():
    store = load_store()
    from collections import Counter
    print(f"store: {len(store)} programs")
    print("deadline_type:", dict(Counter(p.get("deadline_type") for p in store)))
    print("ineligible (CA✗&Intl✗):", sum(1 for p in store if is_ineligible(p)))
    dated = sum(1 for p in store if resolve_date(p)[0])
    print(f"hard-dated deadlines: {dated}  (target: ~52 for weekly cadence)")

def seen():
    """Print distinct funders already in the store, so the cycle avoids duplicates."""
    store = load_store()
    funders = sorted({(p.get("funder") or "").strip() for p in store if p.get("funder")})
    for f in funders:
        print(f)
    print(f"\n# {len(funders)} distinct funders, {len(store)} programs in store")

def _recheck_threshold(days_out, est):
    """How many days before an entry is worth re-verifying — urgency-tiered so we don't
    burn fetches re-confirming a far-future estimated date weekly. Imminent deadlines get
    firmed up often; far estimates rarely; firm far dates rarest."""
    if days_out <= 45:
        return 7            # near deadline — keep it firmed up
    if est:
        return 21           # far estimate — occasional firm-up
    return 45               # far + already firm — rare re-check

def stale(limit=10):
    """Re-verification queue: eligible dated entries, soonest deadline first, whose last
    confirmation is older than an urgency-tiered threshold. The loop verifies the top one
    each round. An empty queue means everything is fresh → SKIP the maintenance fetch."""
    store = load_store()
    rows = []
    for slug, p in eligible_with_slugs(store):
        d, est = resolve_date(p)
        if not d:
            continue
        checked = p.get("_date_checked") or ""
        try:
            age = (TODAY - date.fromisoformat(checked)).days
        except ValueError:
            age = 10**6
        if age <= _recheck_threshold((d - TODAY).days, est):
            continue
        rows.append((d, slug, est, checked or "never", (p.get("official_url") or "")[:90]))
    rows.sort()
    for d, slug, est, checked, url in rows[:limit]:
        print(f"{d} ({(d - TODAY).days:>4}d) {'≈est' if est else 'firm'} checked:{checked:<10} {slug}  {url}")
    print(f"\n# {len(rows)} entries due re-verification (urgency-tiered: ≤45d→7d, far-est→21d, far-firm→45d); empty → skip the maintenance fetch")

def checked(slug_arg, note=""):
    store = load_store()
    for slug, p in eligible_with_slugs(store):
        if slug == slug_arg:
            p["_date_checked"] = TODAY.isoformat()
            if note:
                p["_date_note"] = note[:200]
            save_store(store)
            print(f"checked: {slug} @ {TODAY.isoformat()}")
            return
    sys.exit(f"no eligible entry with slug {slug_arg!r}")

def urls():
    """slug<TAB>official_url for every exported grant — for link-rot batch checks."""
    for slug, p in eligible_with_slugs(load_store()):
        if p.get("official_url"):
            print(f"{slug}\t{p['official_url']}")

# ----------------------------------------------------------------- watch throttle
# A WATCH item (e.g. Humanity AI's pending $10M open call) changes on a multi-week
# timescale, so re-fetching it every ~hourly round wastes AI credit. watch-due reports
# only the items whose last check is older than their interval; the round fetches just
# those, and stamps them with watch-checked. Source of truth = watch_state.json.
WATCH_STATE = os.path.join(DIR, "watch_state.json")
WATCHES = [
    {"key": "humanity_ai", "url": "https://humanityai.ai", "interval_h": 24,
     "note": "Humanity AI $10M open call — primary AI-literacy/education trigger; add on open"},
]

def _watch_load():
    try:
        return json.load(open(WATCH_STATE, encoding="utf-8"))
    except Exception:
        return {}

def watch_due():
    st = _watch_load()
    now = datetime.now()
    due = 0
    for w in WATCHES:
        last = st.get(w["key"])
        try:
            age_h = (now - datetime.fromisoformat(last)).total_seconds() / 3600 if last else 1e9
        except Exception:
            age_h = 1e9
        if age_h >= w["interval_h"]:
            due += 1
            print(f'{w["key"]}\t{w["url"]}\t{w["note"]}')
    print(f"# {due}/{len(WATCHES)} watch items due (≥ interval) — fetch only these; 0 due → SKIP the watch fetch (saves credit)")

def watch_checked(key):
    st = _watch_load()
    st[key] = datetime.now().isoformat(timespec="seconds")
    json.dump(st, open(WATCH_STATE, "w", encoding="utf-8"), indent=1)
    print(f"watch-checked: {key} @ {st[key]}")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "ingest":
        ingest(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "wave")
    elif cmd == "build":
        build()
    elif cmd == "stats":
        stats()
    elif cmd == "seen":
        seen()
    elif cmd == "export":
        export_catalog(sys.argv[2] if len(sys.argv) > 2 else None)
    elif cmd == "emit-verify":
        emit_verify_wf(sys.argv[2] if len(sys.argv) > 2 else None)
    elif cmd == "apply-dates":
        apply_dates(sys.argv[2])
    elif cmd == "stale":
        stale(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    elif cmd == "checked":
        checked(sys.argv[2], " ".join(sys.argv[3:]))
    elif cmd == "urls":
        urls()
    elif cmd == "watch-due":
        watch_due()
    elif cmd == "watch-checked":
        watch_checked(sys.argv[2])
    elif cmd == "normalize":
        st = load_store()
        for p in st:
            normalize_program(p)
        save_store(st)
        print(f"normalized {len(st)} programs")
    else:
        print(__doc__)
