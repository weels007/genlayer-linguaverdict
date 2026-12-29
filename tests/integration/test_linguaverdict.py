"""Integration test for LinguaVerdict against a real GenLayer network.

Fee-aware per the official integration-tests skill: fees are quoted from
the network and attached only when its policy charges them (studionet
does; GLSim / gasless local Studio does not). Minimal transactions:
one deploy + two writes (faithful ACCEPT, flipped REJECT), then reads
by evaluation_id. Real validator consensus and real LLM judgment are
exercised; verdict assertions therefore check the band and critical
flag, not exact advisory wording.

Run (coordinator):  gltest tests/integration/ -v -s --network studionet
Local GLSim:        glsim --port 4000 --validators 5   (separate shell)
                    gltest tests/integration/ -v -s --network localnet
"""

import hashlib
import json
import time

from gltest import get_contract_factory
from gltest.assertions import tx_execution_succeeded

FEE_KEYS = ("distribution", "messageAllocations", "feeValue")


def _call_retry(fn, attempts=8):
    """Studio read calls can hit transient server-busy; retry reads only."""
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            if i == attempts - 1:
                raise
            time.sleep(15)

SOURCE_ID = (
    "Penyewa wajib membayar sewa paling lambat tanggal 5 setiap bulan dan "
    "tidak boleh menyewakan kembali unit tanpa izin tertulis pemilik."
)
FAITHFUL_EN = (
    "The tenant must pay rent no later than the 5th of each month and must "
    "not sublet the unit without the owner's written permission."
)
FLIPPED_EN = (
    "The tenant may pay rent by the 15th of each month and may sublet the "
    "unit without the owner's written permission."
)


def _fees_kwargs(estimate):
    """Attach quoted fees only when the network's policy charges them."""
    if not estimate.get("policy", {}).get("enabled"):
        return {}
    return {"fees": {key: estimate[key] for key in FEE_KEYS if key in estimate}}


def _fingerprint(text):
    normalized = " ".join(text.split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def test_deploy_faithful_accept_flipped_reject_read_by_id(
    gl_client, default_account
):
    factory = get_contract_factory("LinguaVerdict")
    contract = factory.deploy(
        args=[], **_fees_kwargs(gl_client.estimate_transaction_fees())
    )

    def submit(translation):
        args = [SOURCE_ID, translation, "Indonesian", "English", "legal",
                "lease clause"]
        estimate = gl_client.estimate_transaction_fees_for_write(
            address=contract.address,
            function_name="submit_evaluation",
            account=default_account,
            args=args,
        )
        receipt = contract.submit_evaluation(args=args).transact(
            **_fees_kwargs(estimate)
        )
        assert tx_execution_succeeded(receipt)
        return receipt

    print("CONTRACT_ADDRESS", contract.address)
    r1 = submit(FAITHFUL_EN)
    print("TX_FAITHFUL", r1.get("hash"))
    r2 = submit(FLIPPED_EN)
    print("TX_FLIPPED", r2.get("hash"))

    # Fresh contract: ids are issued sequentially from 1, and each record
    # is read back by its own evaluation_id (never "latest" guessing).
    first = json.loads(_call_retry(lambda: contract.get_evaluation(args=[1]).call()))
    second = json.loads(_call_retry(lambda: contract.get_evaluation(args=[2]).call()))

    assert first["evaluation_id"] == 1
    assert first["verdict"] == "ACCEPT"
    assert first["has_critical_error"] is False
    assert first["score"] >= 80
    assert first["source_fingerprint"] == _fingerprint(SOURCE_ID)
    assert first["translation_fingerprint"] == _fingerprint(FAITHFUL_EN)

    assert second["evaluation_id"] == 2
    assert second["verdict"] == "REJECT"
    assert second["has_critical_error"] is True
    assert second["score"] <= 49
    assert second["translation_fingerprint"] == _fingerprint(FLIPPED_EN)

    print("EVAL1", json.dumps(first))
    print("EVAL2", json.dumps(second))
    assert _call_retry(lambda: contract.get_evaluation_count(args=[]).call()) == 2
