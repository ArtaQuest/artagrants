#!/usr/bin/env python3
"""Apply the one-by-one human-verified deadlines (2026-06-03 review) to store.json.

Each correction sets `next_deadline` (prose the grants.py parser reads), `deadline_type`,
and provenance fields. CONFIRMED entries use a clean ISO date (no estimate flag); ESTIMATED
entries use date-first prose containing 'approx.'/'estimated' so resolve_date keeps the ≈ flag;
RECLASSIFIED entries (rolling/invitation_only/closed) carry no parseable date so they drop out
of the hard-dated list and become check-ins. Idempotent: re-running just re-asserts the values.
"""
import sys, os, re
sys.path.insert(0, os.path.dirname(__file__))
import grants  # reuse load_store/save_store/eligible_with_slugs/resolve_date

CHECKED = "2026-06-03"

# slug -> (next_deadline_text, deadline_type, source_url, note)
CORR = {
 # ---- CONFIRMED exact (saw the date on the official page / unambiguous current source) ----
 "bell-canada-bell-let-s-talk-bell-let-s-talk-community-fund-now-branded":
   ("2026-06-05 (application closes; confirmed open on official funding page)", "annual_recurring",
    "https://letstalk.bell.ca/get-funding/", "Application closes June 5, 2026; Fund is now open."),
 "jacobs-foundation-switzerland-levante-learning-variability-network-exc":
   ("2026-06-10 (applications 13 Apr-10 Jun 2026; confirmed)", "fixed_date",
    "https://jacobsfoundation.org/levante-opens-2026-call-for-proposals/", "Applications are open from 13 April to 10 June 2026."),
 "sundance-institute-documentary-film-program-documentary-fund-2027-docu":
   ("2026-06-15 (window 18 May-15 Jun 2026, 3:30pm PT, 2027 cycle; confirmed)", "annual_recurring",
    "https://www.sundance.org/documentary-fund/", "Opens May 18, 2026; closes Monday June 15 at 3:30 p.m. Pacific."),
 "open-education-global-oeglobal-oe-global-open-education-awards-for-exc":
   ("2026-06-19 (nominations through 19 Jun 2026; confirmed)", "annual_recurring",
    "https://awards.oeglobal.org/", "Nominations are accepted now through June 19 2026."),
 "essl-foundation-zero-project-zero-project-award-call-for-nominations-2":
   ("2026-06-21 (23:59 CEST; confirmed on #ZeroCall27 page)", "fixed_date",
    "https://zeroproject.org/research/call-for-nominations-2027", "Closes June 21, 2026 [23:59 CEST]. Disability-inclusion award."),
 "world-innovation-summit-for-education-wise-an-initiative-of-qatar-foun":
   ("2026-06-27 (applications 10 May-27 Jun 2026; confirmed)", "fixed_date",
    "https://www.wise-qatar.org/", "Application deadline 27 June 2026; opened 10 May 2026."),
 "td-bank-group-td-ready-commitment-corporate-donations-sponsorships-con":
   ("2026-07-06 (next quarterly review cutoff; also 5 Oct 2026; confirmed)", "annual_recurring",
    "https://www.td.com/ca/en/about-td/ready-commitment/funding", "Quarterly cutoffs Jan 6/Apr 6/Jul 6/Oct 5, 2026; portal open year-round."),
 "vancouver-foundation-transforming-systems-grants":
   ("2026-07-06 (Stage 1 closes 5pm PT, opened 8 Jun 2026; confirmed)", "annual_recurring",
    "https://www.vancouverfoundation.ca/grant-seekers/find-grants/transforming-systems-grants/", "Stage 1 opens Jun 8, closes Jul 6, 2026 5pm PT (Explore & Influence)."),
 "qs-quacquarelli-symonds-in-partnership-with-the-wharton-sei-wharton-sc":
   ("2026-07-31 (submission deadline; confirmed)", "annual_recurring",
    "https://www.qs.com/conferences/reimagine/apply", "Submission deadline 31 July 2026; after which entries are final."),
 "ontario-trillium-foundation-otf-an-agency-of-the-government-of-ontario":
   ("2026-08-19 (Seed Grant closes 5pm ET, window 22 Jul-19 Aug 2026; confirmed)", "annual_recurring",
    "https://otf.ca/our-grants/community-investments-grants/seed-grant", "Seed Grant period Jul 22-Aug 19, 2026 5pm ET (was wrongly the open date)."),
 "ontario-trillium-foundation-government-of-ontario-agency-seed-and-grow":
   ("2026-11-04 (Grow Grant closes 5pm ET, window 7 Oct-4 Nov 2026; confirmed)", "annual_recurring",
    "https://otf.ca/our-grants/community-investments-grants/grow-grant", "OTF Grow Grant closes Nov 4, 2026 5pm ET (de-duplicated from the Seed entry)."),
 "gesawards-global-edtech-startup-awards-global-edtech-competition-co-fo":
   ("2026-09-15 (startup submission deadline on 2026 timeline; confirmed)", "annual_recurring",
    "https://www.globaledtechawards.org/", "2026 timeline: deadline for startup submissions Sept 15 2026."),
 "world-literacy-foundation-wlf-world-literacy-awards-biennial-via-the-w":
   ("2026-12-05 (nominations deadline; winners 7 Apr 2027; confirmed)", "fixed_date",
    "https://worldliteracysummit.org/world-literacy-awards/", "Nominations deadline Dec 5 2026; recognition only, no cash prize."),
 "hundred-hundred-foundation-s-ti-helsinki-finland-hundred-global-collec":
   ("2027-05-01 (submissions 28 May 2026-1 May 2027; confirmed)", "annual_recurring",
    "https://hundred.org/en/collections/hundred-global-collection-2028", "Global Collection 2028 submissions open 28 May 2026 through 1 May 2027."),

 # ---- ESTIMATED (next cycle not yet published; date-first prose keeps the ≈ flag) ----
 "bertha-foundation-bertha-challenge-fellowship-primary-and-bertha-artiv":
   ("approx. 28 July 2026 (annual late-July deadline; 2026 cycle closed 28 Jul 2025; 2027 cycle not yet announced)", "annual_recurring",
    "https://berthafoundation.org/story/bertha-challenge-2026/", "Recorded 06/03/2026 was a parse artifact (today's date). Annual ~late-July."),
 "zayed-sustainability-prize-uae-government-initiative-honouring-the-leg":
   ("approx. June 2026 (official site: 'Submissions Close June 2026', no exact day; 2027 award cycle)", "annual_recurring",
    "https://zayedsustainabilityprize.com/en/how-to-apply", "Official timeline gives only the month."),
 "telus-friendly-future-foundation-community-board-funding":
   ("approx. 30 January 2027 (annual; opens early Jan, deadline ~30 Jan; 2026 deadline was 30 Jan 2026)", "annual_recurring",
    "https://www.friendlyfuture.com/en/foundation/apply-for-funding", "Recorded 07/31/2026 unsupported; official page shows a 30 Jan deadline, now closed."),
 "calgary-foundation-community-grants":
   ("approx. mid-September 2026 (Fall cycle; foundation runs mid-Feb and mid-Sept rounds; exact date not yet published)", "annual_recurring",
    "https://calgaryfoundation.org/charities/grants/community-grants/", "Fall 2026 opens late Jul, closes early Sept."),
 "wikimedia-foundation-wikimedia-community-fund-general-support-fund":
   ("approx. 23 September 2026 (North America Round 1; 2026-27 cycle not yet published; 2025 NA R1 closed 23 Sep)", "annual_recurring",
    "https://meta.wikimedia.org/wiki/Grants:Programs/Wikimedia_Community_Fund/General_Support_Fund", "Roll-forward of the NA Round 1 date."),
 "echoing-green-echoing-green-fellowship":
   ("approximately December 2026 (2027 Fellowship cycle; applications open fall and close late autumn; 2026 cycle now closed)", "annual_recurring",
    "https://echoinggreen.org/fellowship/apply/", "2026 closed; recorded 10/15 was the open, deadline is later."),
 "yidan-prize-foundation-yidan-prize-education-research-education-develo":
   ("approx. 2 March 2027 (nominations late Oct 2026 to first Tuesday of March 2027; nomination-based; 2027 cycle not yet published)", "annual_recurring",
    "https://yidanprize.org/the-prize-and-nominations/the-prize", "Recorded 10/15/2026 was the nomination OPEN; the close is first Tue of March."),
 "ontario-arts-council-oac-conseil-des-arts-de-l-ontario-project-grants":
   ("approx. 17 March 2027 (Media Artists Creation Projects annual mid-March deadline; OAC runs multiple programs with varying dates)", "annual_recurring",
    "https://www.arts.on.ca/grants/general-granting-information/grant-program-deadlines-and-important-dates", "Media Artists Creation Projects closed 17 Mar 2026; next ~Mar 2027."),
 "mit-solve-massachusetts-institute-of-technology-solve-global-challenge":
   ("approx. 21 May 2027 (next annual Global Challenges cycle; 2026 10th-anniversary challenge closed 21 May 2026)", "annual_recurring",
    "https://solve.mit.edu/challenges", "2026 challenge already closed 21 May; next cycle is 2027."),
 "employment-and-social-development-canada-esdc-service-canada-canada-su":
   ("approx. mid-December 2026 (CSJ 2027 employer intake; CSJ 2026 closed 11 Dec 2025)", "annual_recurring",
    "https://www.canada.ca/en/employment-social-development/services/funding/canada-summer-jobs.html", "Employer intake opens ~Nov, closes ~mid-Dec annually."),
 "toronto-foundation-toronto-s-vital-signs-grants":
   ("approx. 7 May 2027 (annual early-May deadline; 2026 cycle closed 8 May 2026)", "annual_recurring",
    "https://torontofoundation.ca/torontos-vital-signs-grants/", "Recorded 06/15/2027 was a bare-year parser fallback."),
 "international-telecommunication-union-itu-un-specialized-agency-on-beh":
   ("approx. 23 March 2027 (WSIS Prizes 2027 submission window ~Dec 2026-Mar 2027; 2026 window closed 23 Mar 2026)", "annual_recurring",
    "https://www.itu.int/net4/wsis/stocktaking/Prizes/Prizes/", "Recorded 06/15/2027 was a bare-year fallback; submission closes ~late March."),
 "unesco-united-nations-educational-scientific-and-cultural-organi-2":
   ("approx. 18 May 2027 (candidate-to-nominator deadline; 2026 cycle was 18 May 2026; via National Commission)", "annual_recurring",
    "https://www.unesco.org/en/prizes/literacy", "Recorded 06/15/2027 was a bare-year fallback; candidate deadline ~18 May, nominator deadline ~1 Jun."),
 "theirworld-small-grants-programme":
   ("approx. 16 February 2027 (annual; 2026 round closed 16 Feb 2026; 2027 round not yet announced)", "annual_recurring",
    "https://theirworld.org/projects/small-grants-programme/", "Applications currently closed; roll-forward of the annual mid-Feb date."),

 # ---- RECLASSIFIED (no real fixed deadline -> drop the bogus hard date, becomes a check-in) ----
 "google-org-google-s-philanthropic-arm-google-org-impact-challenge-ai-f":
   ("Closed - no open cycle; both AI Impact Challenge tracks have ended. Watch for the next announcement.", "closed",
    "https://www.google.org/impact-challenges/", "AI for Science & AI for Government Innovation both closed (Apr-May 2026); 06/15/2026 was unsupported."),
 "national-geographic-society-national-geographic-society-grants-program":
   ("No single open call - grants restructured into themed RFPs with varying deadlines; check the funding-opportunities page.", "rolling",
    "https://www.nationalgeographic.org/funding-opportunities/grants/", "Level I closed 12 Apr 2026, Level II archived; 06/24/2026 matched no real cycle."),
 "international-documentary-association-ida-pare-lorentz-fund-made-possi":
   ("By nomination only - projects are nominated by partner film organisations; not an open public call.", "invitation_only",
    "https://www.documentary.org/parelorentz", "Nomination-based; 06/30/2026 hard date was misleading."),
 "the-sasakawa-peace-foundation-spf-spf-general-grant-international-unde":
   ("Rolling - idea submissions accepted year-round; no fixed deadline (acceptance rate very low).", "rolling",
    "https://www.spf.org/en/about/idea_submission/", "Official: idea submissions can be sent throughout the year; 09/30/2026 unsupported."),
 "bill-melinda-gates-foundation-grand-challenges-open-calls-requests-for":
   ("Periodic themed/regional open calls - check the Grand Challenges grant-opportunities page; the main annual call has ended for this year.", "rolling",
    "https://gcgh.grandchallenges.org/grant-opportunities", "Main annual call closed 28 Apr 2026; current open calls are health-themed; 10/15/2026 was speculative."),

 # ---- CONFIRMED reclass with a real near date (Wikimedia Rapid: rolling but a structured cycle close) ----
 "wikimedia-foundation-wikimedia-community-fund-rapid-fund":
   ("2026-07-29 (Rapid Fund Cycle 1 closes; also rolling year-round; confirmed)", "annual_recurring",
    "https://meta.wikimedia.org/wiki/Grants:Programs/Wikimedia_Community_Fund/Rapid_Fund", "Cycle 1 submission window Jul 2-29, 2026; recorded 07/01 was the open."),
}

def main():
    store = grants.load_store()
    by_slug = {slug: p for slug, p in grants.eligible_with_slugs(store)}
    unmatched = [s for s in CORR if s not in by_slug]
    if unmatched:
        print("!! UNMATCHED SLUGS (skipped):")
        for s in unmatched:
            print("   ", s)
    applied = 0
    print(f"\n{'PROGRAM':54} {'OLD':>12}  ->  {'NEW':>12}  flag")
    for slug, (text, dtype, src, note) in CORR.items():
        p = by_slug.get(slug)
        if not p:
            continue
        old_d, _ = grants.resolve_date(p)
        p["next_deadline"] = text
        p["deadline_type"] = dtype
        p["_date_source"] = src
        p["_date_note"] = note[:200]
        p["_date_checked"] = CHECKED
        new_d, new_est = grants.resolve_date(p)
        flag = "~est" if new_est else ("date" if new_d else "check-in")
        name = (p.get("funder") or "")[:52]
        od = old_d.isoformat() if old_d else "(none)"
        nd = new_d.isoformat() if new_d else "(check-in)"
        mark = "  CHANGED" if od != nd else ""
        print(f"{name:54} {od:>12}  ->  {nd:>12}  {flag}{mark}")
        applied += 1
    grants.save_store(store)
    print(f"\napplied {applied} verified corrections; store saved ({len(store)} programs).")

if __name__ == "__main__":
    main()
