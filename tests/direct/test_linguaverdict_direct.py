"""Direct-mode core-behaviour suite for LinguaVerdict.

Verdict bands, derived score, URL-mode evidence binding, indexing /
attribution, appeal lifecycle, and validator agreement on the happy
path. Adversarial cases (injection, malformed model output, validator
disagreement per bound field, hardening) live in tests/adversarial/.

Run standalone from the linguaverdict/ directory:
    GENVM_VERSION=v0.6.0-rc14 pytest tests/direct/ -v

A direct call runs the leader side only; validator behaviour is covered
by replaying the captured validator with direct_vm.run_validator()
under different mocks. Mock LLM strings are double-json.dumps wrapped
per the official direct-tests skill.
"""

import json

import pytest

from helpers import (
    FAITHFUL_EN,
    FLIPPED_EN,
    PROMPT_PATTERN,
    SOURCE_ID,
    SOURCE_URL,
    TRANSLATION_URL,
    accept_all_pass,
    addr_str,
    deploy,
    evaluate_urls,
    fingerprint,
    judgment,
    llm_json,
    reject_critical,
    set_llm,
    set_web,
    submit,
)


def test_faithful_accept_score_100_bound_fields(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(direct_vm, accept_all_pass())
    result = submit(contract)
    assert result["evaluation_id"] == 1 and result["id"] == 1
    assert result["verdict"] == "ACCEPT" and result["score"] == 100
    assert result["has_critical_error"] is False
    for criterion in ("fidelity", "completeness", "terminology", "tone"):
        assert result[criterion] == "PASS"
    assert result["issue_categories"] == []
    assert result["source_fingerprint"] == fingerprint(SOURCE_ID)
    assert result["translation_fingerprint"] == fingerprint(FAITHFUL_EN)
    assert result["mode"] == "inline" and result["original_id"] == 0
    assert result["requester"].lower() == addr_str(direct_alice)
    assert "score" in result["consensus_bound_fields"]
    assert result["advisory_fields"] == ["summary", "issues"]
    stored = json.loads(contract.get_evaluation(1))
    assert stored == result
    assert int(contract.get_evaluation_count()) == 1


def test_accept_with_minor_tone_issue_derived_score_90(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(
        direct_vm,
        judgment(tone="ISSUE", categories=("tone_register",),
                 summary="Faithful, slightly informal."),
    )
    result = submit(contract)
    assert result["verdict"] == "ACCEPT" and result["score"] == 90
    assert result["issue_categories"] == ["tone_register"]


def test_omission_revise_derived_score_60(direct_vm, direct_deploy, direct_alice):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(
        direct_vm,
        judgment(
            verdict="REVISE",
            fidelity="ISSUE",
            completeness="FAIL",
            categories=("omission",),
            summary="The online-store-only condition was dropped.",
            issues=("'hanya di toko online kami' omitted",),
        ),
    )
    result = submit(
        contract,
        source=(
            "Diskon 20% untuk semua sepatu lari hingga Minggu, gratis ongkir "
            "untuk pembelian di atas Rp500.000, hanya di toko online kami."
        ),
        translation=(
            "20% off all running shoes until Sunday, with free shipping on "
            "purchases over Rp500,000."
        ),
        domain="marketing",
        context_notes="",
    )
    assert result["verdict"] == "REVISE" and result["score"] == 60
    assert result["completeness"] == "FAIL"


def test_addition_revise(direct_vm, direct_deploy, direct_alice):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(
        direct_vm,
        judgment(
            verdict="REVISE",
            fidelity="ISSUE",
            completeness="FAIL",
            categories=("addition",),
            summary="Translation adds a lifetime guarantee not in the source.",
        ),
    )
    result = submit(
        contract,
        translation=FAITHFUL_EN + " This lease includes a lifetime guarantee.",
    )
    assert result["verdict"] == "REVISE" and result["score"] == 60
    assert result["issue_categories"] == ["addition"]


def test_terminology_and_tone_issues_revise(direct_vm, direct_deploy, direct_alice):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(
        direct_vm,
        judgment(
            verdict="REVISE",
            fidelity="ISSUE",
            terminology="ISSUE",
            tone="ISSUE",
            categories=("terminology", "tone_register"),
            summary="Wrong legal term and overly casual register.",
        ),
    )
    result = submit(contract)
    assert result["verdict"] == "REVISE" and result["score"] == 70
    assert result["issue_categories"] == ["terminology", "tone_register"]


def test_unicode_emoji_text_accepted(direct_vm, direct_deploy, direct_alice):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(direct_vm, accept_all_pass(summary="Faithful, emoji preserved."))
    source = "Pengiriman gratis 🚚 untuk pesanan di atas Rp500.000 — hanya hari ini! 🎉"
    translation = "Free delivery 🚚 for orders over Rp500,000 — today only! 🎉"
    result = submit(
        contract, source=source, translation=translation,
        domain="marketing", context_notes="",
    )
    assert result["verdict"] == "ACCEPT" and result["score"] == 100
    assert result["source_fingerprint"] == fingerprint(source)


def test_failed_evaluation_leaves_no_stuck_record_then_retry(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(direct_vm, judgment(verdict="MAYBE"))
    with direct_vm.expect_revert("[LLM_ERROR]"):
        submit(contract)
    assert int(contract.get_evaluation_count()) == 0
    assert json.loads(contract.list_evaluation_ids()) == []
    # Resubmission is a fresh evaluation and takes the next id (1: the
    # failed attempt consumed no id and left no stuck record).
    set_llm(direct_vm, accept_all_pass())
    result = submit(contract)
    assert result["evaluation_id"] == 1 and result["verdict"] == "ACCEPT"


def test_validator_agrees_and_advisory_wording_may_differ(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(direct_vm, accept_all_pass(summary="Leader wording."))
    submit(contract)
    # Same bound fields, different advisory summary/issues: still agree.
    set_llm(
        direct_vm,
        accept_all_pass(summary="Validator wording, same judgment.",
                        issues=("minor style note",)),
    )
    assert direct_vm.run_validator() is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"source": ""},
        {"source": "short"},
        {"translation": "tiny"},
        {"source": "x" * 6001},
        {"translation": "y" * 6001},
        {"context_notes": "n" * 501},
        {"domain": "poetry"},
        {"domain": "legal!"},
        {"domain": "leg al"},
        {"source_lang": "English123"},
        {"source_lang": ""},
        {"target_lang": "x" * 41},
    ],
)
def test_invalid_inputs_rejected_state_unchanged(
    direct_vm, direct_deploy, direct_alice, overrides
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    with direct_vm.expect_revert("[EXPECTED]"):
        submit(contract, **overrides)
    assert int(contract.get_evaluation_count()) == 0


def test_domain_case_and_whitespace_normalised(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(direct_vm, accept_all_pass())
    result = submit(contract, domain=" Legal ")
    assert result["domain"] == "legal" and result["verdict"] == "ACCEPT"


def test_url_mode_fetches_both_and_binds_fingerprints(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    direct_vm.clear_mocks()
    set_web(direct_vm)
    direct_vm.mock_llm(PROMPT_PATTERN, llm_json(accept_all_pass()))
    result = evaluate_urls(contract)
    assert result["verdict"] == "ACCEPT" and result["score"] == 100
    assert result["mode"] == "url"
    assert result["source_ref"] == SOURCE_URL
    assert result["translation_ref"] == TRANSLATION_URL
    assert result["source_fingerprint"] == fingerprint(SOURCE_ID)
    assert result["translation_fingerprint"] == fingerprint(FAITHFUL_EN)
    # Validator refetches both pages and agrees on the same evidence.
    direct_vm.clear_mocks()
    set_web(direct_vm)
    direct_vm.mock_llm(PROMPT_PATTERN, llm_json(accept_all_pass()))
    assert direct_vm.run_validator() is True
    # If the translation page changed under the validator, the fetched
    # fingerprint differs and consensus must not accept the leader.
    direct_vm.clear_mocks()
    set_web(direct_vm, translation_body=FLIPPED_EN)
    direct_vm.mock_llm(PROMPT_PATTERN, llm_json(accept_all_pass()))
    assert direct_vm.run_validator() is False


def test_concurrent_submissions_cannot_cross_select(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(direct_vm, accept_all_pass())
    first = submit(contract)
    with direct_vm.prank(direct_bob):
        set_llm(direct_vm, reject_critical("negation"))
        second = submit(contract, translation=FLIPPED_EN)
    assert first["evaluation_id"] == 1 and second["evaluation_id"] == 2
    stored_first = json.loads(contract.get_evaluation(1))
    stored_second = json.loads(contract.get_evaluation(2))
    assert stored_first["verdict"] == "ACCEPT"
    assert stored_first["translation_fingerprint"] == fingerprint(FAITHFUL_EN)
    assert stored_first["requester"].lower() == addr_str(direct_alice)
    assert stored_second["verdict"] == "REJECT"
    assert stored_second["translation_fingerprint"] == fingerprint(FLIPPED_EN)
    assert stored_second["requester"].lower() == addr_str(direct_bob)
    assert json.loads(contract.list_evaluation_ids()) == [1, 2]
    assert json.loads(contract.list_evaluation_ids_for(first["requester"])) == [1]
    assert json.loads(contract.list_evaluation_ids_for(second["requester"])) == [2]
    assert json.loads(contract.get_verdict_counts()) == {
        "ACCEPT": 1,
        "REVISE": 0,
        "REJECT": 1,
    }
    # Wrong-record receipt: unknown id is an explicit error, never a
    # neighbouring record.
    missing = json.loads(contract.get_evaluation(999))
    assert missing == {"error": "evaluation not found", "evaluation_id": 999}
    latest = json.loads(contract.get_all_evaluations())
    assert [r["evaluation_id"] for r in latest] == [2, 1]


def test_appeal_authorized_creates_linked_record_original_preserved(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    set_llm(direct_vm, reject_critical("numbers_dates"))
    original = submit(contract, translation=FLIPPED_EN)
    set_llm(
        direct_vm,
        judgment(verdict="REVISE", fidelity="ISSUE", completeness="FAIL",
                 categories=("omission",), summary="On appeal: fixable."),
    )
    appeal = json.loads(
        contract.appeal_evaluation(
            1, SOURCE_ID, FLIPPED_EN, "The date rendering is idiomatic."
        )
    )
    assert appeal["evaluation_id"] == 2
    assert appeal["original_id"] == 1
    assert appeal["appeal_reason"] == "The date rendering is idiomatic."
    assert appeal["verdict"] == "REVISE"
    assert appeal["source_fingerprint"] == original["source_fingerprint"]
    assert appeal["translation_fingerprint"] == original["translation_fingerprint"]
    # Original preserved unchanged.
    assert json.loads(contract.get_evaluation(1)) == original
    assert int(contract.get_evaluation_count()) == 2


def test_appeal_url_mode_refetches_stored_urls(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    direct_vm.clear_mocks()
    set_web(direct_vm)
    direct_vm.mock_llm(PROMPT_PATTERN, llm_json(reject_critical("negation")))
    original = evaluate_urls(contract)
    # Non-empty texts are refused: URL appeal refetches stored URLs.
    with direct_vm.expect_revert("[EXPECTED]"):
        contract.appeal_evaluation(1, SOURCE_ID, FAITHFUL_EN, "reason")
    # Same pages: appeal succeeds and links to the original.
    direct_vm.clear_mocks()
    set_web(direct_vm)
    direct_vm.mock_llm(PROMPT_PATTERN, llm_json(accept_all_pass()))
    appeal = json.loads(contract.appeal_evaluation(1, "", "", "recheck please"))
    assert appeal["evaluation_id"] == 2 and appeal["original_id"] == 1
    assert appeal["mode"] == "url" and appeal["source_ref"] == SOURCE_URL
    assert appeal["verdict"] == "ACCEPT"
    assert json.loads(contract.get_evaluation(1)) == original
    # Page changed since the original: fingerprint mismatch, no record.
    direct_vm.clear_mocks()
    set_web(direct_vm, translation_body=FLIPPED_EN)
    direct_vm.mock_llm(PROMPT_PATTERN, llm_json(accept_all_pass()))
    with direct_vm.expect_revert("[EXTERNAL] evidence mismatch"):
        contract.appeal_evaluation(1, "", "", "page changed under me")
    assert int(contract.get_evaluation_count()) == 2
