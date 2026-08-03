#!/usr/bin/env python3
import json, os, sys
from collections import Counter

src = sys.argv[1]
label = sys.argv[2] if len(sys.argv) > 2 else "wave"
raw = open(src, encoding="utf-8", errors="replace").read()
dec = json.JSONDecoder()
k = raw.find('"generated_for"')
if k == -1:
    k = raw.find('"programs"')
if k == -1:
    print("Could not locate result object. File head:")
    print(raw[:1500])
    sys.exit(1)
start = raw.rfind('{', 0, k)
data, _ = dec.raw_decode(raw[start:])
progs = data.get("programs", [])
print(f"{label} reported count: {data.get('count')}  parsed programs: {len(progs)}")

outdir = os.path.expanduser("~/.artaquest-dev/grants")
os.makedirs(outdir, exist_ok=True)
json.dump(progs, open(os.path.join(outdir, f"{label}_programs.json"), "w"),
          ensure_ascii=False, indent=0)

def eligible(p):
    ca = p.get("eligibility_canadian_charity")
    intl = p.get("eligibility_international")
    return (ca in ("yes", "via_equivalency_or_sponsor")) or (intl == "yes")

dt = Counter(p.get("deadline_type") for p in progs)
elig = [p for p in progs if eligible(p)]
fixed = [p for p in progs if p.get("deadline_type") in ("fixed_date", "annual_recurring")]
elig_fixed = [p for p in elig if p.get("deadline_type") in ("fixed_date", "annual_recurring")]
print("deadline_type:", dict(dt))
print(f"eligible-ish: {len(elig)} | fixed/annual: {len(fixed)} | eligible & fixed/annual: {len(elig_fixed)}")
print("=" * 110)
for idx, p in enumerate(progs):
    print(" | ".join([
        f"{idx:>2}",
        (p.get("funder") or "")[:26].ljust(26),
        (p.get("program") or "")[:34].ljust(34),
        "CA:" + str(p.get("eligibility_canadian_charity"))[:4].ljust(4),
        "INT:" + str(p.get("eligibility_international"))[:4].ljust(4),
        "rg:" + str(p.get("allows_bursaries_regranting"))[:4].ljust(4),
        str(p.get("deadline_type"))[:10].ljust(10),
        ("fit" + str(p.get("fit_score"))),
        "cf:" + str(p.get("final_confidence") or p.get("overall_confidence"))[:3],
        ("dl:" + str(p.get("next_deadline") or "").replace("\n", " "))[:46],
    ]))
