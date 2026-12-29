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
drops the "online store only" condition REVISEs. Five explicit test
suites plus a wallet smoke script: direct (25 tests, core behaviour)
and adversarial (85 tests — injection, malformed/contradictory model
output, validator replay per consensus-bound field, URL hardening,
appeal authorization) in direct mode with validator replay;
integration (7 numbered live judgment scenarios) and e2e (7 numbered
live guard scenarios) on fresh deployments for isolation; and
live_canonical (14 numbered scenarios) plus scripts/smoke.py driving
the pinned deployment address itself, so the submitted address's
explorer history shows every verdict band, URL mode, appeals, and
on-chain refusals. evidence.json records every live transaction with
its contract address and target (canonical vs fresh_deploy).

**Contribution date**
2026-12-29

**Evidence links**
- Public repo: https://github.com/weels007/genlayer-linguaverdict
- Contract source: https://github.com/weels007/genlayer-linguaverdict/blob/main/contracts/LinguaVerdict.py
- Repo layout (contract-only, no frontend): `contracts/LinguaVerdict.py`, `tests/direct/` (25 core tests), `tests/adversarial/` (85 hostile-input tests), `tests/integration/` (7 numbered live judgment scenarios, fresh deploy), `tests/e2e/` (7 numbered live guard scenarios, fresh deploy), `tests/live_canonical/` (14 numbered scenarios on the pinned deployment), `scripts/smoke.py` (wallet smoke on the pinned deployment), `examples/url-mode/` (hosted URL-mode pair), `evidence.json` (per-transaction live ledger, canonical vs fresh_deploy), `tests/helpers.py` + `tests/live_helpers.py` + `tests/conftest.py` (shared), `deployment.json`, `scripts/verify_deployment.py`, `gltest.config.yaml`, `requirements.txt`, `LICENSE`, `README.md`, `SUBMISSION.md`
- Test deployment (throwaway account, 2026-12-29, live consensus proof): `0x907EEEA1FE8a0fECDbdED5c178d2F52a539A162C` — recorded in `deployment.json` with source revision `2033b4ff78cc`
- Deployed contract address (Studio, owner's wallet): <address after deploy — then update deployment.json>
- Canonical-address evidence (2026-12-29): 17 evaluations on `0x907EEEA1FE8a0fECDbdED5c178d2F52a539A162C` (ACCEPT 9, REVISE 2, REJECT 6) plus finalized refusal transactions (stranger appeal, fingerprint mismatch, same-language, oversize, private host); smoke ACCEPT #5 / REJECT #6, canonical-suite ACCEPT #7, REJECT #8, URL-mode ACCEPT #11, appeal linked `original_id` 8 (#14), omission REVISE 70 (#15), corrected ACCEPT #16, tone REVISE 70 (#17) — every tx hash in `evidence.json` (`target: "canonical"`)
- Fresh-deploy evidence (2026-12-29, isolation suites, not the canonical address): integration 7/7 scenarios in 18m28s on `0xF22b0b33ce2c70Ddb7B0C075b0b88ED6077C229E` (10 tx), e2e 7/7 scenarios in 17m38s on `0x486Bf82c985Eb31B94aC03AF33A73E101319D9A9` (14 tx, 10 on-chain refusals) — hashes in `evidence.json` (`target: "fresh_deploy"`)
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
- [x] Real `submit_evaluation` cycles run on the canonical address; verdicts read back by `evaluation_id` (17 evaluations: ACCEPT 9, REVISE 2, REJECT 6)
- [x] All three verdict bands proven live on canonical and fresh deployments (ACCEPT 100, REVISE 70/60, REJECT 49 critical)
- [x] Five suites + smoke proven 2026-12-29: direct 25 + adversarial 85 = 110 offline passed, genvm-lint clean
- [x] Integration (fresh deploy 0xF22b0b33ce2c70Ddb7B0C075b0b88ED6077C229E): 7 numbered scenarios passed in 18m28s, 10 tx FINALIZED, two wallets, URL mode + REVISE + tone + concurrent
- [x] E2E (fresh deploy 0x486Bf82c985Eb31B94aC03AF33A73E101319D9A9): 7 numbered scenarios passed in 17m38s, 14 tx FINALIZED, 10 on-chain refusals with state unchanged
- [x] Canonical suite + smoke on pinned 0x907EEEA1FE8a0fECDbdED5c178d2F52a539A162C: 14 numbered scenarios, all bands + URL mode + linked appeal + refusals on the submitted address; evidence.json distinguishes canonical vs fresh_deploy
- [ ] Add live.yml + smoke.yml workflows via Bolt's Chrome (connector cannot push workflow files; files ready locally, secret-gated, manual dispatch)
- [x] Evidence placeholders above replaced with real repo/address/tx links
- [ ] Final Portal form shown to Bolt for submit approval
