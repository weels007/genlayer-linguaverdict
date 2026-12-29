"""Shared fixtures/helpers for the direct and adversarial suites.

Both suites run standalone; everything they share (sample texts, mock
judgment builders, deploy/submit wrappers, URL-mode mocks) lives here.
Imported as ``from helpers import ...`` — tests/conftest.py puts this
directory on sys.path for every suite below it.
"""

import hashlib
import json
import pathlib

CONTRACT = str(
    pathlib.Path(__file__).resolve().parents[1] / "contracts" / "LinguaVerdict.py"
)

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
PROMPT_PATTERN = r"translation-quality judge"

SOURCE_URL = "https://example.com/source-page"
TRANSLATION_URL = "https://example.com/translation-page"


def llm_text(text):
    return json.dumps(text)


def llm_json(obj):
    return llm_text(json.dumps(obj))


def judgment(
    verdict="ACCEPT",
    critical=False,
    fidelity="PASS",
    completeness="PASS",
    terminology="PASS",
    tone="PASS",
    categories=(),
    summary="Faithful translation.",
    issues=(),
):
    return {
        "verdict": verdict,
        "has_critical_error": critical,
        "fidelity": fidelity,
        "completeness": completeness,
        "terminology": terminology,
        "tone": tone,
        "issue_categories": list(categories),
        "summary": summary,
        "issues": list(issues),
    }


def accept_all_pass(**kwargs):
    return judgment(**kwargs)


def reject_critical(category, **kwargs):
    return judgment(
        verdict="REJECT",
        critical=True,
        fidelity="FAIL",
        categories=(category,),
        summary="Critical error: meaning changed.",
        issues=("critical mistranslation",),
        **kwargs,
    )


def set_llm(direct_vm, obj, pattern=PROMPT_PATTERN):
    direct_vm.clear_mocks()
    direct_vm.mock_llm(pattern, llm_json(obj))


def deploy(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    return contract


def submit(contract, source=SOURCE_ID, translation=FAITHFUL_EN, **overrides):
    args = {
        "source_lang": "Indonesian",
        "target_lang": "English",
        "domain": "legal",
        "context_notes": "lease clause",
    }
    args.update(overrides)
    return json.loads(
        contract.submit_evaluation(
            source,
            translation,
            args["source_lang"],
            args["target_lang"],
            args["domain"],
            args["context_notes"],
        )
    )


def addr_str(address):
    if isinstance(address, bytes):
        return "0x" + address.hex()
    return str(address).lower()


def fingerprint(text):
    normalized = " ".join(text.split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def set_web(direct_vm, source_body=SOURCE_ID, translation_body=FAITHFUL_EN):
    direct_vm.mock_web(r"example\.com/source-page",
                       {"status": 200, "body": source_body})
    direct_vm.mock_web(r"example\.com/translation-page",
                       {"status": 200, "body": translation_body})


def evaluate_urls(contract, source_url=SOURCE_URL, translation_url=TRANSLATION_URL):
    return json.loads(
        contract.evaluate_from_urls(
            source_url, translation_url, "Indonesian", "English", "legal", ""
        )
    )
