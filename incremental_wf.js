export const meta = {
  name: 'artaquest-grant-incremental',
  description: 'Sequentially research + triple-verify a batch of grant programs for ArtaQuest (rate-limit-safe, one at a time)',
  phases: [
    { title: 'Research', detail: 'profile each target from its official source' },
    { title: 'Verify', detail: 'independently re-derive eligibility, deadline, amount' },
  ],
}

let A = args
if (typeof A === 'string') { try { A = JSON.parse(A) } catch (e) { A = {} } }
A = A || {}

// Default batch — used when no targets are passed via args. The indefinite cycle
// edits THIS list each iteration with fresh, not-yet-researched funders.
const DEFAULT_TARGETS = [
  { funder: 'Commonwealth of Learning (COL)', hint: 'Vancouver-based intergovernmental org (Canada is a member); open & distance learning, OER; partnerships/grants; eligibility for Canadian charity' },
  { funder: 'UNICEF Innovation Fund', hint: 'invests in open-source/edtech solutions for children; open calls; global; for-profit & nonprofit; deadlines' },
  { funder: 'UNESCO', program: 'Participation Programme', hint: 'small grants channelled via National Commissions (Canada); biennial cycle; education/communication projects' },
  { funder: 'Organisation internationale de la Francophonie (OIF)', hint: 'francophone digital/education funding; Canada is a member state; appels à projets + dates' },
  { funder: 'Agence universitaire de la Francophonie (AUF)', hint: 'francophone education/digital calls (appels à projets); Canadian member institutions; deadlines' },
  { funder: 'Digital Public Goods Alliance (DPGA)', hint: 'pathways & partner funding for open-source digital public goods incl. education (OER); how to get funded' },
  { funder: 'Patrick J. McGovern Foundation', hint: 'AI & data for good / digital public goods; grants; mostly invitation — confirm if open calls; eligibility' },
  { funder: 'Sovereign Tech Fund / Sovereign Tech Agency', hint: 'Germany; funds open-source digital infrastructure; open application; international maintainers; eligibility' },
  { funder: 'Alfred P. Sloan Foundation', program: 'Technology / Public Understanding of Science', hint: 'US; funds open-source software, science communication & education content; proposal process + eligibility' },
  { funder: 'Open Source Collective / Open Collective Foundation', hint: 'fiscal hosting + funds for open-source/open-knowledge projects; global; how to apply' },
  { funder: 'Fondation Botnar', hint: 'Switzerland; digital tech for youth wellbeing & education in LMICs; calls/initiatives; eligibility + deadlines' },
  { funder: 'Wellcome Trust', program: 'Public Engagement / education', hint: 'UK; global; funds science education, public engagement & learning content; schemes + deadlines; eligibility' },
]

const TODAY = A.today || '2026-06-03'
const WINDOW_END = A.windowEnd || '2027-06-30'
const TARGETS = (Array.isArray(A.targets) && A.targets.length) ? A.targets : DEFAULT_TARGETS
log(`incremental start: ${TARGETS.length} targets; today=${TODAY}`)

const PROFILE_BLURB = `ArtaQuest Foundation is a CANADIAN registered charity running a free online education platform. Three programmes it seeks grants for: (a) its open-education PLATFORM (aggregates the best free learning content; OER, digital/online learning, access & equity); (b) it FUNDS / COMMISSIONS CONTENT CREATORS DIRECTLY to PRODUCE educational material for their cause — i.e. it is an OPEN EDUCATIONAL RESOURCES (OER) PRODUCER / content-commissioning programme that pays creators to make learning content the platform publishes (this is DIRECT charitable activity — commissioning/producing content the charity owns — NOT a gift to individuals, so it is broadly fundable); (c) global learner BURSARY funds (financial aid). Focus: access to education, education equity, OER, edtech, digital learning, creator-supported content, global youth & adult learning. Small/early-stage. FIT GUIDANCE: funders for OER/content production, edtech, media-for-good, digital public goods, journalism/creator support, and education innovation are STRONG fits via leg (b)/(a). For the bursary leg (c) note that most funders prohibit re-granting cash to individuals, so unrestricted prize/fellowship cash ArtaQuest itself controls is especially valuable; content-commissioning (b) does NOT have that restriction.`

const PROFILE_SCHEMA = {
  type: 'object',
  properties: {
    program: { type: 'string' }, funder: { type: 'string' }, official_url: { type: 'string' }, country: { type: 'string' },
    eligibility_canadian_charity: { type: 'string', enum: ['yes', 'no', 'unclear', 'via_equivalency_or_sponsor'] },
    eligibility_international: { type: 'string', enum: ['yes', 'no', 'unclear'] },
    who_can_apply: { type: 'string' },
    funds_education: { type: 'boolean' },
    allows_bursaries_regranting: { type: 'string', enum: ['yes', 'no', 'unclear'] },
    deadline_type: { type: 'string', enum: ['fixed_date', 'rolling', 'annual_recurring', 'invitation_only', 'closed', 'unknown'] },
    next_deadline: { type: 'string' }, deadline_confidence: { type: 'string', enum: ['high', 'medium', 'low'] },
    amount_min: { type: 'string' }, amount_max: { type: 'string' }, amount_currency: { type: 'string' }, amount_notes: { type: 'string' },
    acceptance_rate: { type: 'string' }, acceptance_rate_source: { type: 'string' },
    application_process: { type: 'string' }, fit_score: { type: 'integer', minimum: 1, maximum: 5 },
    overall_confidence: { type: 'string', enum: ['high', 'medium', 'low'] },
    sources: { type: 'array', items: { type: 'string' } }, red_flags: { type: 'string' }, verification_notes: { type: 'string' },
  },
  required: ['program', 'funder', 'official_url', 'eligibility_canadian_charity', 'eligibility_international', 'funds_education', 'allows_bursaries_regranting', 'deadline_type', 'next_deadline', 'fit_score', 'overall_confidence', 'sources'],
}

const VERIFY_SCHEMA = {
  type: 'object',
  properties: {
    confirmed: { type: 'boolean' },
    eligibility_canadian_charity_confirmed: { type: 'string', enum: ['confirmed', 'corrected', 'could_not_verify'] },
    eligibility_canadian_charity_value: { type: 'string' }, eligibility_international_value: { type: 'string' },
    next_deadline_confirmed: { type: 'string', enum: ['confirmed', 'corrected', 'could_not_verify'] }, next_deadline_value: { type: 'string' },
    amount_confirmed: { type: 'string', enum: ['confirmed', 'corrected', 'could_not_verify'] }, amount_value: { type: 'string' },
    discrepancies: { type: 'string' }, final_confidence: { type: 'string', enum: ['high', 'medium', 'low'] },
    sources_checked: { type: 'array', items: { type: 'string' } },
  },
  required: ['confirmed', 'next_deadline_value', 'final_confidence'],
}

function mergeVerify(p, v) {
  const out = { ...p, verified: true }
  if (!v) { out.verify_failed = true; out.final_confidence = p.overall_confidence; return out }
  if (v.eligibility_canadian_charity_confirmed === 'corrected' && v.eligibility_canadian_charity_value) {
    out.eligibility_canadian_charity_original = p.eligibility_canadian_charity
    out.eligibility_canadian_charity = v.eligibility_canadian_charity_value
  }
  if (v.eligibility_international_value) out.eligibility_international_check = v.eligibility_international_value
  if (v.next_deadline_confirmed === 'corrected' && v.next_deadline_value) { out.next_deadline_original = p.next_deadline; out.next_deadline = v.next_deadline_value }
  if (v.amount_confirmed === 'corrected' && v.amount_value) out.amount_corrected = v.amount_value
  out.final_confidence = v.final_confidence || p.overall_confidence
  out.deadline_verified = v.next_deadline_confirmed
  out.eligibility_verified = v.eligibility_canadian_charity_confirmed
  out.amount_verified = v.amount_confirmed
  out.verify_discrepancies = v.discrepancies || ''
  out.verify_sources = v.sources_checked || []
  return out
}

const out = []
for (let i = 0; i < TARGETS.length; i++) {
  const t = TARGETS[i]
  const name = typeof t === 'string' ? t : (t.funder + (t.program ? ' — ' + t.program : ''))
  try {
    const profile = await agent(
      `${PROFILE_BLURB}\n\nResearch & PROFILE this funder for ArtaQuest: ${name}${(t.hint ? '\nHint: ' + t.hint : '')}\n\nToday is ${TODAY}; find the next cycle/deadline for ${TODAY} through ${WINDOW_END}. Use WebSearch/WebFetch (load via ToolSearch if needed); open the OFFICIAL page. TRIPLE-CHECK the four critical fields — (1) eligibility for a CANADIAN REGISTERED CHARITY, (2) eligibility for international/non-domestic orgs, (3) next deadline, (4) amount — by corroborating the official page AND one independent source (annual report / IRS 990 / CRA filing / Candid / Instrumentl / GrantStation / fundsforNGOs). A US/foreign funder that funds only its own country = eligibility_canadian_charity "no" unless it offers equivalency determination / fiscal sponsorship (then "via_equivalency_or_sponsor"). Set allows_bursaries_regranting honestly. "No unsolicited proposals" = invitation_only. Unverifiable fields => unclear/unknown + low confidence. Acceptance rate only with a source, else "not published". Record all URLs in sources. Never invent dates/amounts. Return the structured profile.`,
      { label: `profile:${name}`.slice(0, 56), phase: 'Research', schema: PROFILE_SCHEMA }
    )
    if (!profile) { log(`(${i + 1}/${TARGETS.length}) no profile: ${name}`); continue }
    const elig = profile.eligibility_canadian_charity, intl = profile.eligibility_international
    let merged
    if (profile.fit_score >= 3 && profile.deadline_type !== 'closed' && !(elig === 'no' && intl === 'no')) {
      let v = null
      try {
        v = await agent(
          `Independently VERIFY these facts about a grant for ArtaQuest Foundation (CANADIAN registered charity; global learner bursaries + open-education platform). Do NOT trust the values — re-derive each from primary sources via WebSearch/WebFetch.\n- Program: ${profile.program} (${profile.funder})\n- Official URL: ${profile.official_url}\n- Canadian-charity eligible: ${profile.eligibility_canadian_charity}\n- International eligible: ${profile.eligibility_international}\n- Next deadline: ${profile.next_deadline} (type ${profile.deadline_type})\n- Amount: ${profile.amount_min || '?'}-${profile.amount_max || '?'} ${profile.amount_currency || ''}\nToday is ${TODAY}; cycle ${TODAY}-${WINDOW_END}. Open the official page PLUS one independent source. For each of Canadian-charity eligibility, international eligibility, next deadline, amount: mark confirmed/corrected/could_not_verify with the value you actually found; if the site shows an expired date, CORRECT it to the next real cycle. Note discrepancies. Return the structured verdict.`,
          { label: `verify:${profile.funder}`.slice(0, 56), phase: 'Verify', schema: VERIFY_SCHEMA }
        )
      } catch (e) { log(`verify error ${name}: ${String(e).slice(0, 70)}`) }
      merged = mergeVerify(profile, v)
    } else {
      merged = { ...profile, verified: false, final_confidence: profile.overall_confidence }
    }
    out.push(merged)
    log(`(${i + 1}/${TARGETS.length}) done: ${profile.funder} — ${profile.deadline_type} — fit ${profile.fit_score} — ${merged.final_confidence}`)
  } catch (e) {
    log(`(${i + 1}/${TARGETS.length}) FAILED ${name}: ${String(e).slice(0, 80)}`)
  }
}

return { batch: true, generated_for: 'ArtaQuest Foundation (Canadian registered charity)', today: TODAY, window_end: WINDOW_END, count: out.length, programs: out }
