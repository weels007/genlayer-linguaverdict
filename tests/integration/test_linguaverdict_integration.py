"""Integration suite: method-level live-network tests for LinguaVerdict.

Deploys fresh, evaluates a faithful pair (expect ACCEPT), exercises
every view, and reads the record back by its evaluation_id. Every
transaction is waited to FINALIZED and its lifecycle asserted, proving
the ACCEPTED -> FINALIZED path on a real network with real validator
consensus and real LLM judgment; verdict assertions therefore check
the band and critical flag, not exact advisory wording.

Minimal transactions: one deploy + one write.

Run on StudioNet (from the linguaverdict/ directory):
    gltest tests/integration/ -v -s --network studionet
Local GLSim:
    glsim --port 4000 --validators 5        (separate shell)
    gltest tests/integration/ -v -s --network localnet

Optional dedicated funded test wallet (key file outside the repo):
    LINGUAVERDICT_TEST_KEY_FILE=/path/outside/repo/key.json \
        gltest tests/integration/ -v -s --network studionet
"""

import json

from helpers import FAITHFUL_EN, SOURCE_ID, fingerprint
from live_helpers import deploy, read_json, read_value, resolve_account, write


def test_deploy_faithful_accept_views_read_by_id(gl_client, default_account):
    account = resolve_account(default_account)
    contract, _deploy_receipt = deploy(gl_client, account)

    # Fresh contract: empty history views.
    assert read_value(contract, "get_evaluation_count", []) == 0
    assert read_json(contract, "list_evaluation_ids", []) == []
    assert read_json(contract, "get_verdict_counts", []) == {
        "ACCEPT": 0,
        "REVISE": 0,
        "REJECT": 0,
    }
    missing = read_json(contract, "get_evaluation", [999])
    assert missing == {"error": "evaluation not found", "evaluation_id": 999}

    write(
        gl_client,
        account,
        contract,
        "submit_evaluation",
        [SOURCE_ID, FAITHFUL_EN, "Indonesian", "English", "legal",
         "lease clause"],
        "submit_faithful",
    )

    # Read back by evaluation_id (fresh contract: first id is 1), never
    # by "latest" guessing.
    record = read_json(contract, "get_evaluation", [1])
    print("EVAL1", json.dumps(record))
    assert record["evaluation_id"] == 1
    assert record["verdict"] == "ACCEPT"
    assert record["has_critical_error"] is False
    assert record["score"] >= 80
    assert record["source_fingerprint"] == fingerprint(SOURCE_ID)
    assert record["translation_fingerprint"] == fingerprint(FAITHFUL_EN)
    assert record["requester"].lower() == account.address.lower()
    assert record["original_id"] == 0
    assert "score" in record["consensus_bound_fields"]
    assert record["advisory_fields"] == ["summary", "issues"]

    # Remaining views agree with the stored record.
    assert read_value(contract, "get_evaluation_count", []) == 1
    assert read_json(contract, "list_evaluation_ids", []) == [1]
    assert read_json(
        contract, "list_evaluation_ids_for", [account.address]
    ) == [1]
    counts = read_json(contract, "get_verdict_counts", [])
    assert counts["ACCEPT"] == 1 and counts["REJECT"] == 0
    latest = read_json(contract, "get_all_evaluations", [])
    assert [r["evaluation_id"] for r in latest] == [1]
    assert latest[0]["verdict"] == "ACCEPT"
