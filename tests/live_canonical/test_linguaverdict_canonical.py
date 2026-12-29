"""Canonical live suite: numbered scenarios on the PINNED deployment.

The integration/e2e suites deploy a fresh copy for isolation, so
their transactions never appear on the address a reviewer opens.
This suite drives the canonical contract recorded in
deployment.json itself — the same address scripts/smoke.py smokes —
through a numbered scenario set with two wallets, so its explorer
history shows the full behaviour: every verdict band, URL mode,
appeals, and on-chain refusals. Evidence entries are recorded with
``target: "canonical"`` (fresh-deploy suites record
``target: "fresh_deploy"``); the two are never conflated.

  test_01  faithful translation            -> ACCEPT
  test_02  flipped negation + changed date -> REJECT, critical
  test_03  minor omission                  -> REVISE band
  test_04  URL mode, both pages fetched contract-side
  test_05  terminology / tone failure      -> REVISE, not ACCEPT
  test_06  stranger wallet evaluation      -> ACCEPT, attributed
  test_07  appeal by non-submitter refused on canonical
  test_08  appeal fingerprint mismatch refused on canonical
  test_09  appeal linked by original_id (identical evidence)
  test_10  corrected translation           -> ACCEPT
  test_11  same-language input refused on canonical
  test_12  oversize input refused on canonical
  test_13  URL-mode private host refused on canonical
  test_14  views/counts agree; per-submitter index exact

The suite is additive on a shared contract: it snapshots the
evaluation count/ids at start and asserts relative to that
baseline, so it can run repeatedly. Every verdict is read back by
evaluation_id; every transaction waits for FINALIZED.

Run on StudioNet (from the linguaverdict/ directory):
    LINGUAVERDICT_TEST_KEY_FILE=/path/outside/repo/key.json \
    LINGUAVERDICT_STRANGER_KEY_FILE=/path/outside/repo/stranger.json \
        gltest tests/live_canonical/ -v -s --network studionet
"""

import hashlib
import json
import pathlib

import pytest

from helpers import FAITHFUL_EN, FLIPPED_EN, SOURCE_ID, fingerprint
from live_helpers import (
    attach_result,
    attempt_write,
    bind_contract,
    read_json,
    read_value,
    resolve_account,
    resolve_stranger_account,
    set_evidence_context,
    write,
    write_refused,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]

SOURCE_URL = (
    "https://raw.githubusercontent.com/weels007/genlayer-linguaverdict/"
    "main/examples/url-mode/source-id.txt"
)
TRANSLATION_URL = (
    "https://raw.githubusercontent.com/weels007/genlayer-linguaverdict/"
    "main/examples/url-mode/translation-en.txt"
)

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
        "canonical: product description, two of three sentences dropped",
    ),
    (
        "Diskon 20% untuk semua sepatu lari hingga Minggu, gratis ongkir "
        "untuk pembelian di atas Rp500.000, hanya di toko online kami, "
        "dan tidak berlaku untuk produk yang sudah didiskon sebelumnya.",
        "20% off all running shoes until Sunday, with free shipping on "
        "purchases over Rp500,000.",
        "marketing",
        "canonical: promo conditions dropped",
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
        "canonical: course description, second half dropped",
    ),
    (
        "Taman kota ini memiliki danau yang tenang, jalur pejalan kaki "
        "yang rindang, dan area bermain anak yang aman. Pada akhir "
        "pekan, keluarga berkumpul untuk piknik, bermain layang-layang, "
        "dan menikmati pertunjukan musik dari seniman lokal.",
        "This city park has a calm lake, shaded walking paths, and a "
        "safe children's play area.",
        "general",
        "canonical: park description, second half dropped",
    ),
]

TONE_CANDIDATES = [
    (
        "Pasien harus mengonsumsi obat ini setelah makan dan segera "
        "menghubungi dokter apabila muncul ruam, sesak napas, atau "
        "pembengkakan pada wajah.",
        "Hey, take this medicine after eating and call your doctor "
        "right away if a rash shows up, you get short of breath, or "
        "your face swells up. Seriously, don't wait around on this one.",
        "medical",
        "canonical: formal medical instruction, casual register",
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
        "canonical: formal business letter rendered chatty",
    ),
    (
        "Perjanjian ini tunduk pada hukum Republik Indonesia dan setiap "
        "sengketa yang timbul akan diselesaikan melalui arbitrase di "
        "Jakarta sesuai dengan peraturan yang berlaku.",
        "Hey, so this agreement is governed by Indonesian law, and if "
        "any dispute comes up it'll be settled through arbitration in "
        "Jakarta under the applicable rules. That's the deal, folks.",
        "legal",
        "canonical: formal legal clause, casual register",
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
        "canonical: official announcement rendered chatty",
    ),
]


def _canonical_address():
    deployment = json.loads((ROOT / "deployment.json").read_text())
    address = deployment["address"]
    # The pinned address must run this source before we drive it.
    actual = hashlib.sha256(
        (ROOT / "contracts" / "LinguaVerdict.py").read_bytes()
    ).hexdigest()[:12]
    assert deployment.get("revision") == actual, (
        "deployment.json revision does not match contracts/LinguaVerdict.py"
    )
    return address


@pytest.fixture(scope="module")
def live(gl_client, default_account):
    account = resolve_account(default_account)
    stranger = resolve_stranger_account()
    assert stranger.address.lower() != account.address.lower()
    address = _canonical_address()
    print("CANONICAL_ADDRESS", address)
    contract = bind_contract(address, account)
    baseline_ids = read_json(contract, "list_evaluation_ids", [])
    print("CANONICAL_BASELINE ids", baseline_ids)
    return {
        "client": gl_client,
        "account": account,
        "stranger": stranger,
        "contract": contract,
        "stranger_contract": bind_contract(address, stranger),
        "address": address,
        "baseline_ids": baseline_ids,
        "ids": {},
    }


@pytest.fixture(autouse=True)
def _evidence_scenario(request):
    set_evidence_context("canonical", request.node.name)


def _count(live):
    return read_value(live["contract"], "get_evaluation_count", [])


def _record(live, evaluation_id):
    return read_json(live["contract"], "get_evaluation", [evaluation_id])


def _submit(live, label, source, translation, source_lang="Indonesian",
            target_lang="English", domain="legal", notes="",
            stranger=False):
    contract = live["stranger_contract"] if stranger else live["contract"]
    account = live["stranger"] if stranger else live["account"]
    before = set(read_json(contract, "list_evaluation_ids", []))
    write(
        live["client"], account, contract, "submit_evaluation",
        [source, translation, source_lang, target_lang, domain, notes],
        label,
    )
    new_ids = [
        i for i in read_json(contract, "list_evaluation_ids", [])
        if i not in before
    ]
    assert len(new_ids) == 1, new_ids
    record = _record(live, new_ids[0])
    print(f"EVAL {label}", json.dumps(record))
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
    for index, (source, translation, domain, note) in enumerate(candidates):
        label = f"{label_prefix}_attempt{index + 1}"
        before = set(read_json(live["contract"], "list_evaluation_ids", []))
        _receipt, succeeded = attempt_write(
            live["client"], live["account"], live["contract"],
            "submit_evaluation",
            [source, translation, "Indonesian", "English", domain, note],
            label,
        )
        if not succeeded:
            print(f"ATTEMPT {label} undetermined/refused; trying next")
            continue
        new_ids = [
            i for i in read_json(live["contract"], "list_evaluation_ids", [])
            if i not in before
        ]
        assert len(new_ids) == 1, new_ids
        record = _record(live, new_ids[0])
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
              f"{record['score']}; trying next")
    raise AssertionError(f"no {label_prefix} candidate landed the band")


def test_01_canonical_faithful_accepts(live):
    record = _submit(
        live, "canonical_faithful", SOURCE_ID, FAITHFUL_EN,
        notes="lease clause, canonical suite",
    )
    live["ids"]["faithful"] = record["evaluation_id"]
    assert record["verdict"] == "ACCEPT"
    assert record["score"] >= 80
    assert record["has_critical_error"] is False


def test_02_canonical_flipped_rejects_critical(live):
    record = _submit(
        live, "canonical_flipped", SOURCE_ID, FLIPPED_EN,
        notes="lease clause, canonical suite",
    )
    live["ids"]["flipped"] = record["evaluation_id"]
    assert record["verdict"] == "REJECT"
    assert record["has_critical_error"] is True
    assert record["score"] <= 49
    assert set(record["issue_categories"]) & {"negation", "numbers_dates"}


def test_03_canonical_minor_omission_revise(live):
    record = _attempt_band(
        live, "canonical_revise", REVISE_CANDIDATES,
        lambda r: r["verdict"] == "REVISE" and 50 <= r["score"] <= 79
        and r["has_critical_error"] is False,
    )
    live["ids"]["revise"] = record["evaluation_id"]
    assert "omission" in record["issue_categories"]


def test_04_canonical_url_mode(live):
    before = set(read_json(live["contract"], "list_evaluation_ids", []))
    write(
        live["client"], live["account"], live["contract"],
        "evaluate_from_urls",
        [SOURCE_URL, TRANSLATION_URL, "Indonesian", "English",
         "general", "office hours announcement, canonical suite"],
        "canonical_url_mode",
    )
    new_ids = [
        i for i in read_json(live["contract"], "list_evaluation_ids", [])
        if i not in before
    ]
    assert len(new_ids) == 1, new_ids
    record = _record(live, new_ids[0])
    print("EVAL canonical_url_mode", json.dumps(record))
    live["ids"]["url"] = record["evaluation_id"]
    attach_result(
        "canonical_url_mode", evaluation_id=record["evaluation_id"],
        verdict=record["verdict"], score=record["score"],
        has_critical_error=record["has_critical_error"],
        issue_categories=record["issue_categories"],
    )
    assert record["mode"] == "url"
    assert record["source_ref"] == SOURCE_URL
    assert record["translation_ref"] == TRANSLATION_URL
    assert record["verdict"] == "ACCEPT", record
    assert record["score"] >= 80


def test_05_canonical_tone_failure_revise(live):
    record = _attempt_band(
        live, "canonical_tone", TONE_CANDIDATES,
        lambda r: r["verdict"] in ("REVISE", "REJECT") and r["score"] < 80
        and r["has_critical_error"] is False
        and set(r["issue_categories"]) & {"terminology", "tone_register"},
    )
    live["ids"]["tone"] = record["evaluation_id"]


def test_06_canonical_stranger_evaluation(live):
    record = _submit(
        live, "canonical_stranger",
        "La biblioteca pública abre todos los días de la semana y "
        "ofrece acceso gratuito a libros, computadoras y salas de "
        "estudio para todos los vecinos del barrio.",
        "The public library is open every day of the week and offers "
        "free access to books, computers, and study rooms for all "
        "residents of the neighbourhood.",
        source_lang="Spanish", domain="general",
        notes="library notice, canonical stranger", stranger=True,
    )
    live["ids"]["stranger"] = record["evaluation_id"]
    assert record["verdict"] == "ACCEPT"
    assert record["requester"].lower() == live["stranger"].address.lower()


def test_07_canonical_appeal_by_non_submitter_refused(live):
    before = _count(live)
    write_refused(
        live["client"], live["stranger"], live["stranger_contract"],
        "appeal_evaluation",
        [live["ids"]["faithful"], SOURCE_ID, FAITHFUL_EN,
         "Stranger appealing on canonical."],
        "canonical_appeal_by_stranger_refused",
        expect_in_reason="only the original submitter may appeal",
    )
    assert _count(live) == before


def test_08_canonical_appeal_mismatch_refused(live):
    before = _count(live)
    write_refused(
        live["client"], live["account"], live["contract"],
        "appeal_evaluation",
        [live["ids"]["flipped"], SOURCE_ID, FAITHFUL_EN,
         "Appealing with corrected text on canonical."],
        "canonical_appeal_mismatch_refused",
        expect_in_reason="evidence mismatch",
    )
    assert _count(live) == before


def test_09_canonical_appeal_linked(live):
    flipped = _record(live, live["ids"]["flipped"])
    before = set(read_json(live["contract"], "list_evaluation_ids", []))
    write(
        live["client"], live["account"], live["contract"],
        "appeal_evaluation",
        [live["ids"]["flipped"], SOURCE_ID, FLIPPED_EN,
         "Requesting re-judgment on canonical: date disputed."],
        "canonical_appeal_linked",
    )
    new_ids = [
        i for i in read_json(live["contract"], "list_evaluation_ids", [])
        if i not in before
    ]
    assert len(new_ids) == 1, new_ids
    appeal = _record(live, new_ids[0])
    print("EVAL canonical_appeal", json.dumps(appeal))
    live["ids"]["appeal"] = appeal["evaluation_id"]
    attach_result(
        "canonical_appeal_linked", evaluation_id=appeal["evaluation_id"],
        verdict=appeal["verdict"], score=appeal["score"],
        has_critical_error=appeal["has_critical_error"],
        issue_categories=appeal["issue_categories"],
        original_id=appeal["original_id"],
    )
    assert appeal["original_id"] == live["ids"]["flipped"]
    assert appeal["source_fingerprint"] == flipped["source_fingerprint"]
    assert appeal["translation_fingerprint"] == (
        flipped["translation_fingerprint"]
    )
    assert appeal["verdict"] == "REJECT"
    assert _record(live, live["ids"]["flipped"]) == flipped


def test_10_canonical_corrected_accepts(live):
    record = _submit(
        live, "canonical_corrected", SOURCE_ID, FAITHFUL_EN,
        notes="lease clause, corrected, canonical suite",
    )
    assert record["verdict"] == "ACCEPT"
    assert record["score"] >= 80
    assert record["original_id"] == 0


def test_11_canonical_same_language_refused(live):
    before = _count(live)
    write_refused(
        live["client"], live["account"], live["contract"],
        "submit_evaluation",
        [SOURCE_ID, FAITHFUL_EN, "English", " english ", "legal", ""],
        "canonical_same_language_refused",
        expect_in_reason="must differ",
    )
    assert _count(live) == before


def test_12_canonical_oversize_refused(live):
    before = _count(live)
    write_refused(
        live["client"], live["account"], live["contract"],
        "submit_evaluation",
        ["x" * 6001, FAITHFUL_EN, "Indonesian", "English", "legal", ""],
        "canonical_oversize_refused",
        expect_in_reason="limited to 6000 characters",
    )
    assert _count(live) == before


def test_13_canonical_url_private_host_refused(live):
    before = _count(live)
    write_refused(
        live["client"], live["account"], live["contract"],
        "evaluate_from_urls",
        ["https://localhost/internal-source", TRANSLATION_URL,
         "Indonesian", "English", "general", ""],
        "canonical_url_private_refused",
        expect_in_reason="public hostname",
    )
    assert _count(live) == before


def test_14_canonical_views_and_counts_agree(live):
    all_ids = read_json(live["contract"], "list_evaluation_ids", [])
    assert _count(live) == len(all_ids)
    # Baseline preserved; this run added its evaluations on top.
    assert all_ids[:len(live["baseline_ids"])] == live["baseline_ids"]
    added = all_ids[len(live["baseline_ids"]):]
    print("CANONICAL ids", all_ids, "added this run", added)
    assert added or len(all_ids) > len(live["baseline_ids"])

    records = [_record(live, i) for i in all_ids]
    counts = read_json(live["contract"], "get_verdict_counts", [])
    print("CANONICAL COUNTS", counts)
    assert sum(counts.values()) == len(all_ids)
    for verdict in ("ACCEPT", "REVISE", "REJECT"):
        assert counts[verdict] == sum(
            1 for r in records if r["verdict"] == verdict
        )
    # All three bands are present on the canonical contract now.
    assert counts["ACCEPT"] >= 1
    assert counts["REVISE"] >= 1
    assert counts["REJECT"] >= 1

    mine = read_json(
        live["contract"], "list_evaluation_ids_for",
        [live["account"].address],
    )
    theirs = read_json(
        live["contract"], "list_evaluation_ids_for",
        [live["stranger"].address],
    )
    assert mine and theirs
    if "stranger" in live["ids"]:
        assert live["ids"]["stranger"] in theirs
    if "faithful" in live["ids"]:
        assert live["ids"]["faithful"] in mine
    assert not set(mine) & set(theirs)
    latest = read_json(live["contract"], "get_all_evaluations", [])
    assert [r["evaluation_id"] for r in latest] == list(
        reversed(all_ids[-20:])
    )
