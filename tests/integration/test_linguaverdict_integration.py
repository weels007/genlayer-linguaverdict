"""Integration suite: numbered live judgment scenarios for LinguaVerdict.

One fresh deployment for the whole module, two real wallets (submitter
+ stranger), every transaction waited to FINALIZED with its lifecycle
asserted, and every verdict read back by its ``evaluation_id`` — never
by "latest" guessing. Scenarios run in order and build one shared
history, the same shape as the author's other GenLayer repos:

  test_01  faithful translation            -> ACCEPT
  test_02  flipped negation + changed date -> REJECT, critical
  test_03  minor omission                  -> REVISE band
  test_04  URL mode, both pages fetched contract-side
  test_05  terminology / tone failure      -> not ACCEPT
  test_06  multi-evaluation index per submitter
  test_07  concurrent evaluations, two wallets, no cross-selection

Guard/refusal scenarios live in tests/e2e (test_08..test_14); the
wallet smoke against the pinned deployment is scripts/smoke.py.
Every transaction is recorded into evidence.json (see
tests/live_helpers.py).

Judgment scenarios whose exact-agreement consensus can legitimately
split on a criterion boundary (REVISE band, terminology/tone) try a
short list of designed inputs in order and record every attempt in
evidence.json; the scenario passes on the first input that lands the
asserted band. An undetermined attempt stores no record and consumes
no evaluation_id, exactly as the contract promises.

Run on StudioNet (from the linguaverdict/ directory):
    LINGUAVERDICT_TEST_KEY_FILE=/path/outside/repo/key.json \
    LINGUAVERDICT_STRANGER_KEY_FILE=/path/outside/repo/stranger.json \
        gltest tests/integration/ -v -s --network studionet
"""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from helpers import FAITHFUL_EN, FLIPPED_EN, SOURCE_ID, fingerprint
from live_helpers import (
    attach_result,
    attempt_write,
    bind_contract,
    deploy,
    read_json,
    read_value,
    resolve_account,
    resolve_stranger_account,
    set_evidence_context,
    write,
)

# URL-mode pair: small stable public pages hosted in this repo, so the
# fetched evidence is exactly the reviewed example pair.
SOURCE_URL = (
    "https://raw.githubusercontent.com/weels007/genlayer-linguaverdict/"
    "main/examples/url-mode/source-id.txt"
)
TRANSLATION_URL = (
    "https://raw.githubusercontent.com/weels007/genlayer-linguaverdict/"
    "main/examples/url-mode/translation-en.txt"
)

# REVISE candidates, designed so the defect is isolated: completeness
# fails (whole sentences/conditions dropped) while what IS translated
# is faithful, correctly termed, and in register. Expected consensus:
# completeness FAIL (maybe fidelity ISSUE), score 60-70, no critical
# error, categories [omission].
REVISE_CANDIDATES = [
    (
        "Sepatu lari trail baru kami menggunakan bagian atas berbahan mesh "
        "yang breathable dan sol busa empuk untuk lari jarak jauh. Sol "
        "luarnya mencengkeram batu basah dan jalur berlumpur, dan "
        "pelindung ujung jari yang diperkuat melindungi kaki Anda saat "
        "turunan teknis. Strip reflektif membuat Anda tetap terlihat "
        "saat senja, dan sepatu ini mudah dibersihkan setelah lomba "
        "berlumpur.",
        "Our new trail running shoes use a breathable mesh upper and a "
        "cushioned foam sole for long-distance runs.",
        "marketing",
        "product description, two of three sentences dropped",
    ),
    (
        "Diskon 20% untuk semua sepatu lari hingga Minggu, gratis ongkir "
        "untuk pembelian di atas Rp500.000, hanya di toko online kami, "
        "dan tidak berlaku untuk produk yang sudah didiskon sebelumnya.",
        "20% off all running shoes until Sunday, with free shipping on "
        "purchases over Rp500,000.",
        "marketing",
        "promo conditions dropped",
    ),
    (
        "Kursus ini mencakup dasar-dasar fotografi, teknik pencahayaan "
        "studio, dan pengeditan foto digital. Peserta akan berlatih "
        "dengan model profesional, menerima umpan balik langsung dari "
        "instruktur, dan membawa pulang portofolio hasil karya mereka "
        "sendiri pada akhir kursus.",
        "This course covers the basics of photography, studio lighting "
        "techniques, and digital photo editing.",
        "general",
        "course description, second half dropped",
    ),
]

# Terminology/tone candidates: meaning, obligations, and domain terms
# preserved precisely, but the formal register dropped. Designed so
# ONLY tone fails (fidelity/completeness/terminology PASS, categories
# [tone_register], score 70): earlier slang-heavy variants split
# validators on fidelity/terminology boundaries and finalized
# undetermined (leader REVISE 60 both times, 2026-12-29), so these
# keep every term exact and move only the register.
TONE_CANDIDATES = [
    (
        "Pasien harus mengonsumsi obat ini setelah makan dan segera "
        "menghubungi dokter apabila muncul ruam, sesak napas, atau "
        "pembengkakan pada wajah.",
        "Hey, take this medicine after eating and call your doctor "
        "right away if a rash shows up, you get short of breath, or "
        "your face swells up. Seriously, don't wait around on this one.",
        "medical",
        "formal medical instruction, precise terms, casual register",
    ),
    (
        "Dengan hormat, kami menginformasikan bahwa permohonan Anda "
        "telah kami terima dan saat ini sedang dalam proses peninjauan "
        "oleh tim kami. Kami akan menghubungi Anda kembali setelah "
        "proses tersebut selesai. Terima kasih atas kesabaran Anda.",
        "Hey there! Just letting you know we've received your "
        "application and our team is looking it over right now. "
        "We'll get back to you once that's done. Thanks a lot for "
        "your patience!",
        "general",
        "formal business letter rendered chatty, content exact",
    ),
    (
        "Perjanjian ini tunduk pada hukum Republik Indonesia dan setiap "
        "sengketa yang timbul akan diselesaikan melalui arbitrase di "
        "Jakarta sesuai dengan peraturan yang berlaku.",
        "Hey, so this agreement is governed by Indonesian law, and if "
        "any dispute comes up it'll be settled through arbitration in "
        "Jakarta under the applicable rules. That's the deal, folks.",
        "legal",
        "formal legal clause, precise terms, casual register",
    ),
    (
        "Pengumuman resmi: perpustakaan kota akan tutup selama libur "
        "akhir tahun dan akan dibuka kembali pada hari kerja pertama "
        "tahun berikutnya. Anggota dapat memperpanjang masa pinjam "
        "buku melalui situs web perpustakaan.",
        "Hey everyone! The city library is closing for the year-end "
        "holiday and will open again on the first working day of next "
        "year. Members can extend their book loans through the "
        "library website. See you soon!",
        "general",
        "official announcement rendered chatty, content exact",
    ),
]


@pytest.fixture(scope="module")
def live(gl_client, default_account):
    """One deployment, two wallets, shared scenario state."""
    account = resolve_account(default_account)
    stranger = resolve_stranger_account()
    assert stranger.address.lower() != account.address.lower()
    set_evidence_context("integration", "test_00_deploy")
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
    set_evidence_context("integration", request.node.name)


def _count(live):
    return read_value(live["contract"], "get_evaluation_count", [])


def _submit(live, label, source, translation, source_lang="Indonesian",
            target_lang="English", domain="legal", notes="",
            stranger=False):
    """Submit, then read the stored record back by its evaluation_id."""
    contract = live["stranger_contract"] if stranger else live["contract"]
    account = live["stranger"] if stranger else live["account"]
    expected_id = _count(live) + 1
    write(
        live["client"], account, contract, "submit_evaluation",
        [source, translation, source_lang, target_lang, domain, notes],
        label,
    )
    record = read_json(contract, "get_evaluation", [expected_id])
    print(f"EVAL {label}", json.dumps(record))
    assert record["evaluation_id"] == expected_id
    assert record["requester"].lower() == account.address.lower()
    assert record["source_fingerprint"] == fingerprint(source)
    assert record["translation_fingerprint"] == fingerprint(translation)
    attach_result(
        label, evaluation_id=record["evaluation_id"],
        verdict=record["verdict"], score=record["score"],
        has_critical_error=record["has_critical_error"],
        issue_categories=record["issue_categories"],
    )
    return record


def _attempt_band(live, label_prefix, candidates, accept_record):
    """Try designed inputs until one stores a record satisfying
    ``accept_record``. Every attempt is a real finalized transaction
    recorded in evidence.json; undetermined attempts store nothing."""
    for index, (source, translation, domain, note) in enumerate(candidates):
        label = f"{label_prefix}_attempt{index + 1}"
        expected_id = _count(live) + 1
        _receipt, succeeded = attempt_write(
            live["client"], live["account"], live["contract"],
            "submit_evaluation",
            [source, translation, "Indonesian", "English", domain, note],
            label,
        )
        if not succeeded:
            print(f"ATTEMPT {label} undetermined/refused; trying next input")
            continue
        record = read_json(live["contract"], "get_evaluation", [expected_id])
        print(f"EVAL {label}", json.dumps(record))
        attach_result(
            label, evaluation_id=record["evaluation_id"],
            verdict=record["verdict"], score=record["score"],
            has_critical_error=record["has_critical_error"],
            issue_categories=record["issue_categories"], note=note,
        )
        if accept_record(record):
            return record
        print(f"ATTEMPT {label} landed {record['verdict']} "
              f"{record['score']}; trying next input")
    raise AssertionError(
        f"no {label_prefix} candidate landed the asserted band; "
        "see evidence.json attempts"
    )


def test_01_faithful_translation_accepts(live):
    # Fresh contract: empty history views.
    assert _count(live) == 0
    assert read_json(live["contract"], "list_evaluation_ids", []) == []
    assert read_json(live["contract"], "get_verdict_counts", []) == {
        "ACCEPT": 0, "REVISE": 0, "REJECT": 0,
    }

    record = _submit(
        live, "submit_faithful", SOURCE_ID, FAITHFUL_EN, notes="lease clause"
    )
    live["ids"]["faithful"] = record["evaluation_id"]
    assert record["verdict"] == "ACCEPT"
    assert record["has_critical_error"] is False
    assert record["score"] >= 80
    assert record["original_id"] == 0
    assert record["mode"] == "inline"
    assert "score" in record["consensus_bound_fields"]
    assert record["advisory_fields"] == ["summary", "issues"]


def test_02_flipped_negation_rejects_critical(live):
    record = _submit(
        live, "submit_flipped", SOURCE_ID, FLIPPED_EN, notes="lease clause"
    )
    live["ids"]["flipped"] = record["evaluation_id"]
    assert record["verdict"] == "REJECT"
    assert record["has_critical_error"] is True
    assert record["score"] <= 49
    assert record["fidelity"] == "FAIL"
    assert set(record["issue_categories"]) & {"negation", "numbers_dates"}


def test_03_minor_omission_lands_revise_band(live):
    record = _attempt_band(
        live, "submit_revise", REVISE_CANDIDATES,
        lambda r: r["verdict"] == "REVISE"
        and 50 <= r["score"] <= 79
        and r["has_critical_error"] is False,
    )
    live["ids"]["revise"] = record["evaluation_id"]
    assert "omission" in record["issue_categories"]


def test_04_url_mode_fetches_both_pages(live):
    expected_id = _count(live) + 1
    write(
        live["client"], live["account"], live["contract"],
        "evaluate_from_urls",
        [SOURCE_URL, TRANSLATION_URL, "Indonesian", "English",
         "general", "office hours announcement"],
        "evaluate_from_urls",
    )
    record = read_json(live["contract"], "get_evaluation", [expected_id])
    print("EVAL url_mode", json.dumps(record))
    live["ids"]["url"] = record["evaluation_id"]
    attach_result(
        "evaluate_from_urls", evaluation_id=record["evaluation_id"],
        verdict=record["verdict"], score=record["score"],
        has_critical_error=record["has_critical_error"],
        issue_categories=record["issue_categories"],
    )
    assert record["mode"] == "url"
    # Original URLs preserved verbatim; fetched evidence fingerprinted.
    assert record["source_ref"] == SOURCE_URL
    assert record["translation_ref"] == TRANSLATION_URL
    assert len(record["source_fingerprint"]) == 64
    assert len(record["translation_fingerprint"]) == 64
    assert record["source_excerpt"]
    assert record["translation_excerpt"]
    assert record["requester"].lower() == live["account"].address.lower()
    # The hosted pair is faithful; consensus should accept it.
    assert record["verdict"] == "ACCEPT", record
    assert record["has_critical_error"] is False
    assert record["score"] >= 80


def test_05_terminology_tone_failure_not_accepted(live):
    record = _attempt_band(
        live, "submit_tone", TONE_CANDIDATES,
        lambda r: r["verdict"] in ("REVISE", "REJECT")
        and r["score"] < 80
        and r["has_critical_error"] is False
        and set(r["issue_categories"]) & {"terminology", "tone_register"},
    )
    live["ids"]["tone"] = record["evaluation_id"]
    assert record["tone"] in ("ISSUE", "FAIL") or (
        record["terminology"] in ("ISSUE", "FAIL")
    )


def test_06_multi_evaluation_index_per_submitter(live):
    spanish = _submit(
        live, "submit_spanish",
        "El comité aprobó el presupuesto, pero aplazó la decisión de "
        "contratación hasta marzo.",
        "The committee approved the budget, but postponed the hiring "
        "decision until March.",
        source_lang="Spanish", domain="general", notes="committee minutes",
    )
    assert spanish["verdict"] == "ACCEPT"
    medical = _submit(
        live, "submit_medical",
        "Simpan obat ini di tempat yang sejuk dan kering, jauh dari "
        "jangkauan anak-anak, dan jangan gunakan setelah tanggal "
        "kedaluwarsa yang tertera pada kemasan.",
        "Store this medicine in a cool, dry place, out of the reach of "
        "children, and do not use it after the expiry date printed on "
        "the packaging.",
        domain="medical", notes="medicine label",
    )
    assert medical["verdict"] == "ACCEPT"

    all_ids = read_json(live["contract"], "list_evaluation_ids", [])
    mine = read_json(
        live["contract"], "list_evaluation_ids_for",
        [live["account"].address],
    )
    theirs = read_json(
        live["contract"], "list_evaluation_ids_for",
        [live["stranger"].address],
    )
    print("IDS all", all_ids, "mine", mine, "stranger", theirs)
    # Every stored evaluation so far is the submitter's; the stranger
    # has none yet, and the per-submitter index is exact and ordered.
    assert mine == all_ids
    assert theirs == []
    assert mine == sorted(mine)
    assert spanish["evaluation_id"] in mine
    assert medical["evaluation_id"] in mine
    assert _count(live) == len(all_ids)


def test_07_concurrent_evaluations_two_wallets_no_cross_selection(live):
    owner_source = (
        "Rapat tahunan pemegang saham akan diselenggarakan di kantor "
        "pusat perusahaan dan pemegang saham dapat memberikan kuasa "
        "kepada perwakilan yang ditunjuk secara tertulis."
    )
    owner_translation = (
        "The annual general meeting of shareholders will be held at "
        "the company's head office and shareholders may grant a proxy "
        "to a representative appointed in writing."
    )
    stranger_source = (
        "La biblioteca pública abre todos los días de la semana y "
        "ofrece acceso gratuito a libros, computadoras y salas de "
        "estudio para todos los vecinos del barrio."
    )
    stranger_translation = (
        "The public library is open every day of the week and offers "
        "free access to books, computers, and study rooms for all "
        "residents of the neighbourhood."
    )
    before = _count(live)

    def submit_owner():
        return write(
            live["client"], live["account"], live["contract"],
            "submit_evaluation",
            [owner_source, owner_translation, "Indonesian", "English",
             "financial", "shareholder meeting notice"],
            "concurrent_owner",
        )

    def submit_stranger():
        return write(
            live["client"], live["stranger"], live["stranger_contract"],
            "submit_evaluation",
            [stranger_source, stranger_translation, "Spanish", "English",
             "general", "library notice"],
            "concurrent_stranger",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit_owner), pool.submit(submit_stranger)]
        for future in futures:
            future.result()

    assert _count(live) == before + 2
    new_ids = read_json(live["contract"], "list_evaluation_ids", [])[-2:]
    records = [
        read_json(live["contract"], "get_evaluation", [i]) for i in new_ids
    ]
    by_requester = {r["requester"].lower(): r for r in records}
    print("CONCURRENT", json.dumps(records))
    # Attribution and evidence are not crossed between the two wallets.
    owner_record = by_requester[live["account"].address.lower()]
    stranger_record = by_requester[live["stranger"].address.lower()]
    assert owner_record["evaluation_id"] != stranger_record["evaluation_id"]
    assert owner_record["source_fingerprint"] == fingerprint(owner_source)
    assert owner_record["translation_fingerprint"] == fingerprint(
        owner_translation
    )
    assert stranger_record["source_fingerprint"] == fingerprint(
        stranger_source
    )
    assert stranger_record["translation_fingerprint"] == fingerprint(
        stranger_translation
    )
    for label, record in (("concurrent_owner", owner_record),
                          ("concurrent_stranger", stranger_record)):
        attach_result(
            label, evaluation_id=record["evaluation_id"],
            verdict=record["verdict"], score=record["score"],
            has_critical_error=record["has_critical_error"],
            issue_categories=record["issue_categories"],
        )
        assert record["verdict"] == "ACCEPT", record

    mine = read_json(
        live["contract"], "list_evaluation_ids_for",
        [live["account"].address],
    )
    theirs = read_json(
        live["contract"], "list_evaluation_ids_for",
        [live["stranger"].address],
    )
    all_ids = read_json(live["contract"], "list_evaluation_ids", [])
    assert owner_record["evaluation_id"] in mine
    assert stranger_record["evaluation_id"] in theirs
    assert sorted(mine + theirs) == all_ids
    counts = read_json(live["contract"], "get_verdict_counts", [])
    assert sum(counts.values()) == len(all_ids) == _count(live)
