"""Shared helpers for the live suites (tests/integration, tests/e2e).

Fee-aware per the official integration-tests skill: fees are quoted
from the network and attached only when its policy charges them
(studionet does; GLSim / gasless local Studio does not). Writes wait
for FINALIZED (not just ACCEPTED/decided) and assert that lifecycle
state on the receipt, so a passing live test proves the full
ACCEPTED -> FINALIZED path.

Account: by default the gltest ``default_account`` fixture is used.
Set ``LINGUAVERDICT_TEST_KEY_FILE`` to a key file OUTSIDE the repo
(JSON with a ``privateKey``/``private_key`` field, or a raw hex key)
to run from a dedicated funded test wallet instead. The key is read
in-process only; it is never printed or written anywhere.
"""

import json
import os
import pathlib
import time

from genlayer_py import create_account
from gltest import get_contract_factory
from gltest.assertions import tx_execution_succeeded
from gltest.utils import extract_contract_address

FEE_KEYS = ("distribution", "messageAllocations", "feeValue")
# Finalization can lag acceptance; poll generously but bounded
# (240 x 5s = 20 minutes worst case per transaction).
WAIT_INTERVAL_MS = 5000
WAIT_RETRIES = 240


def resolve_account(default_account):
    """Dedicated test wallet from LINGUAVERDICT_TEST_KEY_FILE, else default."""
    key_file = os.environ.get("LINGUAVERDICT_TEST_KEY_FILE")
    if not key_file:
        print("ACCOUNT default (gltest)", default_account.address)
        return default_account
    raw = pathlib.Path(key_file).expanduser().read_text().strip()
    try:
        parsed = json.loads(raw)
        private_key = parsed.get("privateKey") or parsed.get("private_key")
    except json.JSONDecodeError:
        private_key = raw
    if not private_key:
        raise ValueError(
            "LINGUAVERDICT_TEST_KEY_FILE has no privateKey/private_key field"
        )
    account = create_account(private_key)
    print("ACCOUNT dedicated test wallet", account.address)
    return account


def _fees_kwargs(estimate):
    """Attach quoted fees only when the network's policy charges them."""
    if not estimate.get("policy", {}).get("enabled"):
        return {}
    return {"fees": {key: estimate[key] for key in FEE_KEYS if key in estimate}}


def call_retry(fn, attempts=8):
    """Studio read calls can hit transient server-busy; retry reads only."""
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            if i == attempts - 1:
                raise
            time.sleep(15)


def tx_hash(receipt):
    return (
        receipt.get("hash")
        or receipt.get("transaction_hash")
        or receipt.get("tx_hash")
    )


def lifecycle_state(receipt):
    lifecycle = receipt.get("lifecycle")
    if isinstance(lifecycle, dict) and lifecycle.get("state"):
        return lifecycle["state"]
    status = receipt.get("status_name", receipt.get("status"))
    return str(getattr(status, "value", status)).lower() if status else None


def assert_finalized(receipt, label):
    state = lifecycle_state(receipt)
    print(f"TX {label} {tx_hash(receipt)} lifecycle={state}")
    assert tx_execution_succeeded(receipt), f"{label} execution failed"
    assert state in ("finalized", "7"), (
        f"{label} not FINALIZED (lifecycle={state!r})"
    )


def deploy(gl_client, account):
    """Deploy fresh, wait for finalization, return (contract, receipt)."""
    factory = get_contract_factory("LinguaVerdict")
    receipt = factory.deploy_contract_tx(
        args=[],
        account=account,
        wait_until="finalized",
        wait_interval=WAIT_INTERVAL_MS,
        wait_retries=WAIT_RETRIES,
        **_fees_kwargs(gl_client.estimate_transaction_fees()),
    )
    assert_finalized(receipt, "deploy")
    contract = factory.build_contract(
        contract_address=extract_contract_address(receipt), account=account
    )
    print("CONTRACT_ADDRESS", contract.address)
    return contract, receipt


def write(gl_client, account, contract, method, args, label):
    """One fee-aware write, waited to FINALIZED and asserted."""
    estimate = gl_client.estimate_transaction_fees_for_write(
        address=contract.address,
        function_name=method,
        account=account,
        args=args,
    )
    receipt = getattr(contract, method)(args=args).transact(
        wait_until="finalized",
        wait_interval=WAIT_INTERVAL_MS,
        wait_retries=WAIT_RETRIES,
        **_fees_kwargs(estimate),
    )
    assert_finalized(receipt, label)
    return receipt


def read_json(contract, method, args):
    raw = call_retry(lambda: getattr(contract, method)(args=args).call())
    return json.loads(raw) if isinstance(raw, str) else raw


def read_value(contract, method, args):
    return call_retry(lambda: getattr(contract, method)(args=args).call())
