"""Wallet smoke: drive the PINNED LinguaVerdict deployment for real.

    LINGUAVERDICT_TEST_KEY_FILE=/path/outside/repo/key.json \
        python scripts/smoke.py
    python scripts/smoke.py --address 0x...   # or an explicit address

The live suites deploy their own copy on purpose, so their checks
never touch the published contract. This is the run that does: it
submits one faithful pair (expect ACCEPT) and one fluent but
meaning-flipped pair (expect REJECT, critical) to the canonical
address in deployment.json, waits for both transactions to FINALIZE,
reads each verdict back by its evaluation_id, and prints every tx
hash so the run can be checked from the explorer. Both transactions
are recorded into evidence.json.

Fees are quoted from the network and attached only when its policy
charges them (studionet does), the same fee-aware pattern as
tests/live_helpers.py. The wallet key comes from
LINGUAVERDICT_TEST_KEY_FILE (key file outside the repo) or
LINGUAVERDICT_TEST_KEY (CI secret); it is never printed or committed.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from genlayer_py import create_client, studionet

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from helpers import FAITHFUL_EN, FLIPPED_EN, SOURCE_ID, fingerprint  # noqa: E402
from live_helpers import (  # noqa: E402
    FEE_KEYS,
    attach_result,
    call_retry,
    record_evidence,
    resolve_account,
    set_evidence_context,
    wait_finalized,
)

DEPLOYMENT_PATH = ROOT / "deployment.json"
CONTRACT_PATH = ROOT / "contracts" / "LinguaVerdict.py"
ADDRESS_VALUE = re.compile(r"0x[0-9a-fA-F]{40}")


def deployed_address() -> str:
    if not DEPLOYMENT_PATH.exists():
        raise SystemExit("[smoke] no deployment.json; nothing pinned to drive")
    payload = json.loads(DEPLOYMENT_PATH.read_text(encoding="utf-8"))
    address = str(payload.get("address", "")).strip()
    if not ADDRESS_VALUE.fullmatch(address):
        raise SystemExit(f"[smoke] deployment.json has no usable address: {address}")
    # The deployed contract must be this source before we drive it.
    revision = str(payload.get("revision", "")).strip()
    actual = hashlib.sha256(CONTRACT_PATH.read_bytes()).hexdigest()[:12]
    if revision and revision != actual:
        raise SystemExit(
            f"[smoke] deployment.json revision {revision!r} != contract "
            f"source {actual!r}; the pinned address does not run this source"
        )
    return address


def execution_succeeded(receipt) -> bool:
    if not isinstance(receipt, dict):
        return False
    lifecycle = receipt.get("lifecycle")
    if isinstance(lifecycle, dict):
        if lifecycle.get("state") != "finalized":
            return False
        if lifecycle.get("outcome") not in (None, "accepted"):
            return False
    elif receipt.get("status_name") not in ("ACCEPTED", "FINALIZED"):
        return False
    leader = (receipt.get("consensus_data") or {}).get("leader_receipt")
    if isinstance(leader, list):
        leader = leader[0] if leader else None
    if isinstance(leader, dict):
        return leader.get("execution_result") == "SUCCESS"
    return str(receipt.get("tx_execution_result_name", "")) == (
        "FINISHED_WITH_RETURN"
    )


def read(client, address, method, args=None):
    return call_retry(
        lambda: client.read_contract(address, method, args=args or [])
    )


def read_json(client, address, method, args=None):
    raw = read(client, address, method, args)
    return json.loads(raw) if isinstance(raw, str) else raw


def submit(client, account, address, label, translation, notes):
    """One evaluation on the pinned contract, finalized + read by ID."""
    before_ids = set(read_json(client, address, "list_evaluation_ids"))
    args = [SOURCE_ID, translation, "Indonesian", "English", "legal", notes]
    estimate = client.estimate_transaction_fees_for_write(
        address=address,
        function_name="submit_evaluation",
        account=account,
        args=args,
    )
    fees = {}
    if estimate.get("policy", {}).get("enabled"):
        fees = {"fees": {k: estimate[k] for k in FEE_KEYS if k in estimate}}
    tx_hash = client.write_contract(
        address, "submit_evaluation", account=account, args=args, **fees
    )
    print(f"[smoke] {label} tx {tx_hash}")
    receipt = wait_finalized(client, tx_hash, label)
    if isinstance(receipt, dict) and not receipt.get("hash"):
        receipt["hash"] = tx_hash
    lifecycle = receipt.get("lifecycle") if isinstance(receipt, dict) else None
    status = receipt.get("status_name") if isinstance(receipt, dict) else None
    print(f"[smoke] {label} lifecycle {lifecycle} status {status}")
    finalized = (
        isinstance(lifecycle, dict) and lifecycle.get("state") == "finalized"
    ) or status == "FINALIZED"
    if not finalized or not execution_succeeded(receipt):
        raise SystemExit(f"[smoke] {label} did not finalize successfully")
    record_evidence(label, address, receipt, "succeeded")

    after_ids = read_json(client, address, "list_evaluation_ids")
    new_ids = [i for i in after_ids if i not in before_ids]
    if len(new_ids) != 1:
        raise SystemExit(
            f"[smoke] {label} expected exactly one new evaluation, "
            f"got {new_ids}"
        )
    record = read_json(client, address, "get_evaluation", [new_ids[0]])
    print(
        f"[smoke] {label} evaluation {record['evaluation_id']}: "
        f"{record['verdict']} score {record['score']} "
        f"critical={record['has_critical_error']} "
        f"categories={record['issue_categories']}"
    )
    attach_result(
        label, evaluation_id=record["evaluation_id"],
        verdict=record["verdict"], score=record["score"],
        has_critical_error=record["has_critical_error"],
        issue_categories=record["issue_categories"],
    )
    assert record["requester"].lower() == account.address.lower()
    assert record["source_fingerprint"] == fingerprint(SOURCE_ID)
    assert record["translation_fingerprint"] == fingerprint(translation)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", default="", help="the contract to drive")
    args = parser.parse_args()

    address = args.address.strip() or deployed_address()
    account = resolve_account()
    client = create_client(studionet, account=account)
    set_evidence_context("smoke", "smoke_canonical")

    print(f"[smoke] contract {address}")
    print(f"[smoke] https://explorer-studio.genlayer.com/address/{address}")
    print(f"[smoke] signer   {account.address}")
    print(f"[smoke] count    {read(client, address, 'get_evaluation_count')}")
    print(f"[smoke] verdicts {read(client, address, 'get_verdict_counts')}")

    faithful = submit(
        client, account, address, "smoke_faithful", FAITHFUL_EN,
        "lease clause, wallet smoke",
    )
    if faithful["verdict"] != "ACCEPT" or faithful["score"] < 80:
        raise SystemExit(f"[smoke] faithful pair did not ACCEPT: {faithful}")

    flipped = submit(
        client, account, address, "smoke_flipped", FLIPPED_EN,
        "lease clause, wallet smoke",
    )
    if flipped["verdict"] != "REJECT" or not flipped["has_critical_error"]:
        raise SystemExit(f"[smoke] flipped pair did not REJECT: {flipped}")

    print(f"[smoke] count    {read(client, address, 'get_evaluation_count')}")
    print(f"[smoke] verdicts {read(client, address, 'get_verdict_counts')}")
    print("[smoke] done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
