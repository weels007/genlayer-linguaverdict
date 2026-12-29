# LinguaVerdict — submission pack

Paste-ready fields for the GenLayer Portal "Submit a contribution" form
(Intelligent Contracts). The repo is public; final evidence is filled below. Nothing here has
been submitted to the Portal yet.

**Title**
LinguaVerdict — Intelligent Contract that judges translation fidelity on-chain

**Description**
LinguaVerdict is an Intelligent Contract that acts as a localization QA
gate for businesses and agencies paying translators. Anyone submits a
source text and a proposed translation (inline, or by URL for both
pages), the source/target languages, and a domain (legal, medical,
marketing, technical, financial, literary, general). GenLayer validators
independently judge the same fingerprinted evidence — fidelity,
completeness (omissions/additions), terminology, and tone/register, each
PASS/ISSUE/FAIL, with special weight on critical errors: flipped
negation, changed numbers or dates, wrong names, and obligations turned
into options. A custom validator requires exact agreement on every
consequential field before anything is stored: verdict band
(ACCEPT/REVISE/REJECT), critical-error flag, all four criteria, the exact
issue-category set (fixed enum), the derived score, and the sha256
evidence fingerprints. The LLM never supplies a score — the contract
derives it deterministically from the criteria (100 − 10 per ISSUE − 30
per FAIL, capped at 49 for a critical error) — and malformed or
contradictory model output is rejected deterministically, never silently
rewritten. The free-text summary and issue list are advisory only and are
labelled as such in every record. URL mode fetches both pages
contract-side and binds the original URLs and fetched fingerprints;
empty, short, or over-cap (would-be-truncated) fetches are rejected with
state unchanged. Each evaluation is indexed by its returned
evaluation_id, records the actual submitter, and can be appealed only by
that submitter against identical evidence, creating a new linked record
while the original is preserved.

Why this needs GenLayer: agencies and businesses commission translations
every delivery cycle, but human LQA is priced per word and usually only
sampled, a single LLM check is one provider's unaccountable opinion that
either party can screenshot, and reference metrics need a reference
translation and miss meaning flips. A fluent translation that quietly
turns "must not sublet" into "may sublet" or "30 days" into "3 days"
must REJECT, while a literal translation that preserves every obligation
and number must ACCEPT — no deterministic rule separates those cases,
only semantic judgment does, and multi-validator exact agreement makes
the verdict a neutral record translator, agency, and client can all
reference for acceptance/payment decisions instead of trusting either
side's private tool. Submitted texts are delimiter-escaped and treated
strictly as evidence, so instructions embedded in a translation cannot
steer the verdict. This contract holds no funds: it escrows nothing and
pays nobody; it produces the verdict record only.

Reviewer test (full pairs in the repo README): a faithful Indonesian →
English lease clause ACCEPTs; the same clause with the prohibition and
date flipped REJECTs with a critical error; a marketing translation that
drops the "online store only" condition REVISEs. Four explicit test
suites: direct (25 tests, core behaviour) and adversarial (85 tests —
injection, malformed/contradictory model output, validator replay per
consensus-bound field, URL hardening, appeal authorization) in direct
mode with validator replay; integration (method-level live StudioNet)
and e2e (full journey: flawed REJECT → appeal → corrected ACCEPT)
exercising live consensus with every transaction finalized.

**Contribution date**
2026-12-29

**Evidence links**
- Public repo: https://github.com/weels007/genlayer-linguaverdict
- Contract source: https://github.com/weels007/genlayer-linguaverdict/blob/main/contracts/LinguaVerdict.py
- Repo layout (contract-only, no frontend): `contracts/LinguaVerdict.py`, `tests/direct/` (25 core tests), `tests/adversarial/` (85 hostile-input tests), `tests/integration/` (live StudioNet), `tests/e2e/` (live user journey), `tests/helpers.py` + `tests/live_helpers.py` + `tests/conftest.py` (shared), `deployment.json`, `scripts/verify_deployment.py`, `gltest.config.yaml`, `requirements.txt`, `LICENSE`, `README.md`, `SUBMISSION.md`
- Test deployment (throwaway account, 2026-12-29, live consensus proof): `0x907EEEA1FE8a0fECDbdED5c178d2F52a539A162C` — recorded in `deployment.json` with source revision `2033b4ff78cc`
- Deployed contract address (Studio, owner's wallet): <address after deploy — then update deployment.json>
- Example evaluation tx: https://explorer-studio.genlayer.com/tx/0xfab92dccc063750fb204f056fb50cbac448c9914b3f75690e89c11cb2982cdbf (evaluation #3, ACCEPT 100, read back by ID)

**Extra notes**
This is a standalone Intelligent Contract in a different type/domain from
my Project submission this week (Termsigil, a terms/privacy-policy
change monitor): LinguaVerdict is about translation-fidelity judgment,
with no policy monitoring, change detection, or page-vs-baseline
comparison. It also does not duplicate my earlier contributions
(attestation, bounty, escrow/adjudication, quorum, proof-of-reserves,
sanctions screening, authenticity/provenance, registries, pledge,
parametric claim, moderation, delivery, lending). Trust-model limit,
stated in the README: the submitter supplies both texts (or both URLs),
so consensus judges fidelity to the submitted source and fingerprints
make substitution detectable, but the contract does not authenticate
that the source is the genuine original document.

## Pre-submit checklist

- [ ] Bolt approves using the second weekly builder slot for LinguaVerdict
- [x] Public repo `weels007/genlayer-linguaverdict` created and pushed (contract-only: contracts/LinguaVerdict.py, README, SUBMISSION.md, tests/direct, tests/integration, deployment.json, LICENSE)
- [ ] Contract deployed in GenLayer Studio with Bolt's wallet signature; deployment.json + README address/revision updated to that deployment (test deployment replaced)
- [ ] One real `submit_evaluation` cycle run; verdict JSON matches `get_evaluation`
- [ ] Ideally all three README sample pairs run (ACCEPT / REJECT / REVISE)
- [x] Four suites restructured and proven 2026-12-29: direct 25 + adversarial 85 = 110 offline passed (each standalone), genvm-lint clean
- [x] Integration suite run on studionet 2026-12-29: passed, all txs FINALIZED (fresh deployment 0x257e4a14d88d9694790d8f34F93C1dBCdF728193, faithful ACCEPT 100 read back by evaluation_id, all views asserted); earlier throwaway deployment 0x907EEEA1FE8a0fECDbdED5c178d2F52a539A162C ACCEPT 100 + REJECT 49; GLSim mocked run also passed
- [x] E2E suite run on studionet 2026-12-29: passed, all txs FINALIZED (fresh deployment 0x852315d6f4f5aE87e46AadF9efD823d8D0D13f10; flawed REJECT 49 critical → appeal evaluation 2 original_id 1 REJECT 49, original preserved → corrected ACCEPT 100; all read back by ID)
- [x] Evidence placeholders above replaced with real repo/address/tx links
- [ ] Final Portal form shown to Bolt for submit approval
