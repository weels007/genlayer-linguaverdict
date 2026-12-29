"""E2E suite: numbered live guard scenarios for LinguaVerdict.

One fresh deployment for the whole module, two real wallets
(submitter + stranger). Where tests/integration proves the judgment
paths (test_01..test_07), this suite proves the deterministic guards
around the judgment on-chain: every refusal is a real finalized
transaction whose execution rolled back, with state asserted
unchanged afterwards.

  test_08  appeal by a non-submitter refused on-chain
  test_09  appeal with mismatched evidence refused on-chain
  test_10  appeal linked by original_id; corrected translation ACCEPTs
  test_11  invalid inputs refused on-chain (empty, same language,
           oversize, bad domain)
  test_12  unknown evaluation id: view error object + appeal refused
  test_13  URL mode: private host and over-cap (truncated) page refused
  test_14  views and counts agree with the stored history

Every transaction is recorded into evidence.json (see
tests/live_helpers.py).

Run on StudioNet (from the linguaverdict/ directory):
    LINGUAVERDICT_TEST_KEY_FILE=/path/outside/repo/key.json \
    LINGUAVERDICT_STRANGER_KEY_FILE=/path/outside/repo/stranger.json \
        gltest tests/e2e/ -v -s --network studionet
"""

import json

import pytest

from helpers import FAITHFUL_EN, FLIPPED_EN, SOURCE_ID, fingerprint
from live_helpers import (
    attach_result,
    bind_contract,
    deploy,
    read_json,
    read_value,
    resolve_account,
    resolve_stranger_account,
    set_evidence_context,
    write,
    write_refused,
)

TRANSLATION_URL = (
    "https://raw.githubusercontent.com/weels007/genlayer-linguaverdict/"
    "main/examples/url-mode/translation-en.txt"
)
# A real public page far over the 6,000-character evidence cap: judging
# it would require truncation, so the contract must refuse it.
OVERSIZE_PAGE_URL = "https://en.wikipedia.org/wiki/Jakarta"


@pytest.fixture(scope="module")
def live(gl_client, default_account):
    """One deployment, two wallets, shared scenario state."""
    account = resolve_account(default_account)
    stranger = resolve_stranger_account()
    assert stranger.address.lower() != account.address.lower()
    set_evidence_context("e2e", "test_00_deploy")
    contract, _receipt = deploy(gl_client, account)
    return {
        "client": gl_client,
        "account": account,
        "stranger": stranger,
        "contract": contract,
        "stranger_contract": bind_contract(contract.address, stranger),
        "ids": {},
    }


@pytest.fixture(autouse=True)
def _evidence_scenario(request):
    set_evidence_context("e2e", request.node.name)


def _count(live):
    return read_value(live["contract"], "get_evaluation_count", [])


def _record(live, evaluation_id):
    return read_json(live["contract"], "get_evaluation", [evaluation_id])


def test_08_appeal_by_non_submitter_refused(live):
    # Setup: the submitter's flawed translation is judged REJECT.
    write(
        live["client"], live["account"], live["contract"],
        "submit_evaluation",
        [SOURCE_ID, FLIPPED_EN, "Indonesian", "English", "legal",
         "lease clause"],
        "submit_flawed",
    )
    flawed = _record(live, 1)
    print("EVAL flawed", json.dumps(flawed))
    live["ids"]["flawed"] = 1
    attach_result(
        "submit_flawed", evaluation_id=1, verdict=flawed["verdict"],
        score=flawed["score"],
        has_critical_error=flawed["has_critical_error"],
        issue_categories=flawed["issue_categories"],
    )
    assert flawed["verdict"] == "REJECT"
    assert flawed["has_critical_error"] is True
    assert flawed["requester"].lower() == live["account"].address.lower()

    # The stranger appeals with the identical evidence: refused
    # on-chain, because only the original submitter may appeal.
    write_refused(
        live["client"], live["stranger"], live["stranger_contract"],
        "appeal_evaluation",
        [1, SOURCE_ID, FLIPPED_EN, "Stranger requesting re-judgment."],
        "appeal_by_stranger_refused",
        expect_in_reason="only the original submitter may appeal",
    )
    assert _count(live) == 1
    assert _record(live, 1) == flawed


def test_09_appeal_fingerprint_mismatch_refused(live):
    flawed = _record(live, live["ids"]["flawed"])
    # The submitter appeals but quietly swaps in the corrected
    # translation: fingerprint mismatch, refused, nothing stored. An
    # appeal can never launder a bad delivery into a good verdict.
    write_refused(
        live["client"], live["account"], live["contract"],
        "appeal_evaluation",
        [live["ids"]["flawed"], SOURCE_ID, FAITHFUL_EN,
         "Appealing with the corrected translation."],
        "appeal_mismatch_refused",
        expect_in_reason="evidence mismatch",
    )
    assert _count(live) == 1
    assert _record(live, live["ids"]["flawed"]) == flawed


def test_10_appeal_linked_and_corrected_accepts(live):
    flawed = _record(live, live["ids"]["flawed"])
    # Submitter appeals against the identical evidence: a NEW linked
    # record, original preserved unchanged.
    write(
        live["client"], live["account"], live["contract"],
        "appeal_evaluation",
        [live["ids"]["flawed"], SOURCE_ID, FLIPPED_EN,
         "Requesting re-judgment: date rendering disputed."],
        "appeal_identical_evidence",
    )
    appeal = _record(live, 2)
    print("EVAL appeal", json.dumps(appeal))
    attach_result(
        "appeal_identical_evidence", evaluation_id=2,
        verdict=appeal["verdict"], score=appeal["score"],
        has_critical_error=appeal["has_critical_error"],
        issue_categories=appeal["issue_categories"],
        original_id=appeal["original_id"],
    )
    assert appeal["evaluation_id"] == 2
    assert appeal["original_id"] == live["ids"]["flawed"]
    assert appeal["appeal_reason"] == (
        "Requesting re-judgment: date rendering disputed."
    )
    assert appeal["source_fingerprint"] == flawed["source_fingerprint"]
    assert appeal["translation_fingerprint"] == (
        flawed["translation_fingerprint"]
    )
    assert appeal["requester"].lower() == live["account"].address.lower()
    assert appeal["verdict"] == "REJECT"
    assert _record(live, live["ids"]["flawed"]) == flawed

    # The corrected translation enters as a fresh evaluation: ACCEPT.
    write(
        live["client"], live["account"], live["contract"],
        "submit_evaluation",
        [SOURCE_ID, FAITHFUL_EN, "Indonesian", "English", "legal",
         "lease clause, corrected"],
        "submit_corrected",
    )
    corrected = _record(live, 3)
    print("EVAL corrected", json.dumps(corrected))
    attach_result(
        "submit_corrected", evaluation_id=3, verdict=corrected["verdict"],
        score=corrected["score"],
        has_critical_error=corrected["has_critical_error"],
        issue_categories=corrected["issue_categories"],
    )
    assert corrected["verdict"] == "ACCEPT"
    assert corrected["has_critical_error"] is False
    assert corrected["score"] >= 80
    assert corrected["original_id"] == 0
    assert corrected["translation_fingerprint"] == fingerprint(FAITHFUL_EN)


def test_11_invalid_inputs_refused_on_chain(live):
    before = _count(live)
    cases = [
        (
            "refuse_empty_source",
            ["", FAITHFUL_EN, "Indonesian", "English", "legal", ""],
            "too short",
        ),
        (
            "refuse_same_language",
            [SOURCE_ID, FAITHFUL_EN, "English", " english ", "legal", ""],
            "must differ",
        ),
        (
            "refuse_oversize",
            ["x" * 6001, FAITHFUL_EN, "Indonesian", "English", "legal", ""],
            "limited to 6000 characters",
        ),
        (
            "refuse_bad_domain",
            [SOURCE_ID, FAITHFUL_EN, "Indonesian", "English",
             "astrology", ""],
            "domain must be one of",
        ),
    ]
    for label, args, reason in cases:
        write_refused(
            live["client"], live["account"], live["contract"],
            "submit_evaluation", args, label, expect_in_reason=reason,
        )
        assert _count(live) == before, label
    assert read_json(live["contract"], "list_evaluation_ids", []) == [1, 2, 3]


def test_12_unknown_evaluation_id(live):
    # The view answers with an explicit error object (by design it
    # does not revert, so callers can distinguish "not found" from a
    # failed call); appealing an unknown id reverts on-chain.
    missing = _record(live, 9999)
    print("MISSING", json.dumps(missing))
    assert missing == {"error": "evaluation not found", "evaluation_id": 9999}
    before = _count(live)
    write_refused(
        live["client"], live["account"], live["contract"],
        "appeal_evaluation",
        [9999, SOURCE_ID, FAITHFUL_EN, "Appealing a missing evaluation."],
        "appeal_unknown_id_refused",
        expect_in_reason="not found",
    )
    assert _count(live) == before


def test_13_url_mode_private_and_truncated_refused(live):
    before = _count(live)
    # Private/internal host: refused before any fetch.
    write_refused(
        live["client"], live["account"], live["contract"],
        "evaluate_from_urls",
        ["https://localhost/internal-source", TRANSLATION_URL,
         "Indonesian", "English", "general", ""],
        "url_private_host_refused",
        expect_in_reason="public hostname",
    )
    assert _count(live) == before
    # IP literal host: refused before any fetch.
    write_refused(
        live["client"], live["account"], live["contract"],
        "evaluate_from_urls",
        ["https://192.168.1.1/source", TRANSLATION_URL,
         "Indonesian", "English", "general", ""],
        "url_ip_literal_refused",
        expect_in_reason="IP literal",
    )
    assert _count(live) == before
    # Over-cap page: fetched contract-side, then refused because
    # judging it would mean judging truncated evidence.
    write_refused(
        live["client"], live["account"], live["contract"],
        "evaluate_from_urls",
        [OVERSIZE_PAGE_URL, TRANSLATION_URL,
         "English", "Indonesian", "general", ""],
        "url_oversize_page_refused",
        expect_in_reason="truncated evidence is not judged",
    )
    assert _count(live) == before


def test_14_views_and_counts_agree(live):
    all_ids = read_json(live["contract"], "list_evaluation_ids", [])
    assert all_ids == [1, 2, 3]
    assert _count(live) == len(all_ids)

    records = [_record(live, i) for i in all_ids]
    counts = read_json(live["contract"], "get_verdict_counts", [])
    print("COUNTS", counts, "ids", all_ids)
    assert sum(counts.values()) == len(all_ids)
    for verdict in ("ACCEPT", "REVISE", "REJECT"):
        assert counts[verdict] == sum(
            1 for r in records if r["verdict"] == verdict
        )

    latest = read_json(live["contract"], "get_all_evaluations", [])
    assert [r["evaluation_id"] for r in latest] == list(reversed(all_ids))
    for record in records:
        assert _record(live, record["evaluation_id"]) == record

    mine = read_json(
        live["contract"], "list_evaluation_ids_for",
        [live["account"].address],
    )
    theirs = read_json(
        live["contract"], "list_evaluation_ids_for",
        [live["stranger"].address],
    )
    # The stranger's only write was a refused appeal: no records.
    assert mine == all_ids
    assert theirs == []
    assert sorted(mine + theirs) == all_ids
