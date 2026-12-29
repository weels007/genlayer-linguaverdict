"""End-to-end suite: the full LinguaVerdict user journey, live.

One continuous journey on a real network, every step asserted and
every transaction waited to FINALIZED:

  1. deploy fresh;
  2. submit a fluent but meaning-flipped translation -> REVISE/REJECT
     verdict, finalized, read back by evaluation_id;
  3. the submitter appeals -> a NEW linked re-evaluation
     (original_id points at step 2), original preserved unchanged;
  4. the corrected translation is submitted -> ACCEPT, finalized;
  5. all three records read back by ID; history views agree.

Step 3 appeals with the IDENTICAL evidence on purpose: the contract
binds an appeal to the original evidence fingerprints and reverts on
mismatch, so an appeal can never quietly swap in a fixed translation
(that would let a bad delivery launder its verdict). A corrected
translation is a fresh evaluation — step 4 — which is the journey a
real agency/translator pair follows.

Minimal transactions: one deploy + three writes.

Run on StudioNet (from the linguaverdict/ directory):
    gltest tests/e2e/ -v -s --network studionet
Optional dedicated funded test wallet (key file outside the repo):
    LINGUAVERDICT_TEST_KEY_FILE=/path/outside/repo/key.json \
        gltest tests/e2e/ -v -s --network studionet
"""

import json

from helpers import FAITHFUL_EN, FLIPPED_EN, SOURCE_ID, fingerprint
from live_helpers import deploy, read_json, read_value, resolve_account, write


def test_full_journey_flawed_appeal_corrected(gl_client, default_account):
    account = resolve_account(default_account)
    contract, _deploy_receipt = deploy(gl_client, account)

    # 1. Flawed translation: prohibition flipped to permission, 5th -> 15th.
    write(
        gl_client,
        account,
        contract,
        "submit_evaluation",
        [SOURCE_ID, FLIPPED_EN, "Indonesian", "English", "legal",
         "lease clause"],
        "submit_flawed",
    )
    flawed = read_json(contract, "get_evaluation", [1])
    print("EVAL1_FLAWED", json.dumps(flawed))
    assert flawed["evaluation_id"] == 1
    assert flawed["verdict"] in ("REVISE", "REJECT")
    assert flawed["score"] < 80
    assert flawed["translation_fingerprint"] == fingerprint(FLIPPED_EN)
    assert flawed["requester"].lower() == account.address.lower()
    assert flawed["original_id"] == 0

    # 2. Submitter appeals against the identical evidence.
    write(
        gl_client,
        account,
        contract,
        "appeal_evaluation",
        [1, SOURCE_ID, FLIPPED_EN,
         "Requesting re-judgment: date rendering disputed."],
        "appeal",
    )
    appeal = read_json(contract, "get_evaluation", [2])
    print("EVAL2_APPEAL", json.dumps(appeal))
    assert appeal["evaluation_id"] == 2
    assert appeal["original_id"] == 1
    assert appeal["appeal_reason"] == (
        "Requesting re-judgment: date rendering disputed."
    )
    assert appeal["source_fingerprint"] == flawed["source_fingerprint"]
    assert appeal["translation_fingerprint"] == (
        flawed["translation_fingerprint"]
    )
    assert appeal["requester"].lower() == account.address.lower()
    # Original record preserved unchanged by the appeal.
    assert read_json(contract, "get_evaluation", [1]) == flawed

    # 3. Corrected translation submitted as a fresh evaluation.
    write(
        gl_client,
        account,
        contract,
        "submit_evaluation",
        [SOURCE_ID, FAITHFUL_EN, "Indonesian", "English", "legal",
         "lease clause, corrected"],
        "submit_corrected",
    )
    corrected = read_json(contract, "get_evaluation", [3])
    print("EVAL3_CORRECTED", json.dumps(corrected))
    assert corrected["evaluation_id"] == 3
    assert corrected["verdict"] == "ACCEPT"
    assert corrected["has_critical_error"] is False
    assert corrected["score"] >= 80
    assert corrected["translation_fingerprint"] == fingerprint(FAITHFUL_EN)
    assert corrected["original_id"] == 0

    # 4. Whole history read back by ID; views agree.
    assert read_value(contract, "get_evaluation_count", []) == 3
    assert read_json(contract, "list_evaluation_ids", []) == [1, 2, 3]
    assert read_json(
        contract, "list_evaluation_ids_for", [account.address]
    ) == [1, 2, 3]
    latest = read_json(contract, "get_all_evaluations", [])
    assert [r["evaluation_id"] for r in latest] == [3, 2, 1]
    counts = read_json(contract, "get_verdict_counts", [])
    assert sum(counts.values()) == 3
    assert counts["ACCEPT"] >= 1
    for record in (flawed, appeal, corrected):
        reread = read_json(
            contract, "get_evaluation", [record["evaluation_id"]]
        )
        assert reread == record
