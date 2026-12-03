"""
test_contract_baseline_frozen.py — Baseline kontrak INTG-v1.0 (Gate 2) tidak boleh berubah diam-diam.

Mentor (Kak Gio, 3 Des 2026) menyetujui pembekuan kontrak integrasi K-06 sampai K-11 sebagai
baseline INTG-v1.0 (Gate 2). Sesudah dibekukan, setiap perubahan minor maupun mayor WAJIB melalui
Change Request (CR). Test ini menegakkan aturan itu secara mekanis: bila isi salah satu kontrak
berbeda dari hash di `contracts/INTG-v1.0.manifest.json`, test gagal.

Hash dihitung atas JSON kanonik (sort_keys, separator rapat, UTF-8), BUKAN byte mentah, sehingga
tidak terpengaruh spasi, indentasi, atau line ending (CRLF di Windows vs LF di CI).

Yang ditegakkan hanya K-06..K-11 (milik Christ). K-01..K-05 dan K-12 milik Moses belum ada di
repo ini; test sengaja TIDAK gagal bila file itu muncul, agar merge Moses tidak memutus CI.

Cara mengubah kontrak yang sah: ajukan CR, setelah disetujui perbarui isi kontrak, naikkan versi
baseline, dan perbarui hash di manifest (lihat docs/christ_business/approved/INTG_v1.0_BASELINE.md).

Jalankan: python -m pytest tests/decision/test_contract_baseline_frozen.py -v
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
MANIFEST = CONTRACTS / "INTG-v1.0.manifest.json"
HOW_TO_CHANGE = (
    "Kontrak beku INTG-v1.0 berubah tanpa Change Request. Ajukan CR sesuai "
    "docs/christ_business/approved/INTG_v1.0_BASELINE.md, lalu perbarui isi kontrak, "
    "versi baseline, dan hash di contracts/INTG-v1.0.manifest.json."
)
FROZEN_ID_PATTERN = re.compile(r"^K-(0[6-9]|1[01])_.*\.json$")


def canonical_hash(obj) -> str:
    raw = json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


class TestManifest:
    def test_manifest_declares_a_frozen_baseline(self, manifest):
        assert manifest["baseline"] == "INTG-v1.0"
        assert manifest["gate"] == "Gate 2"
        assert manifest["status"] == "FROZEN"
        assert manifest["approved_by"]
        assert manifest["frozen_on"]

    def test_all_six_christ_contracts_are_listed(self, manifest):
        ids = [c["id"] for c in manifest["contracts"]]
        assert ids == ["K-06", "K-07", "K-08", "K-09", "K-10", "K-11"]

    def test_every_contract_file_with_a_frozen_id_is_listed(self, manifest):
        listed = {c["file"] for c in manifest["contracts"]}
        on_disk = {
            p.name
            for p in CONTRACTS.glob("K-*.json")
            if FROZEN_ID_PATTERN.match(p.name)
        }
        assert on_disk == listed, (
            "Ada kontrak K-06..K-11 yang belum/tidak lagi tercatat di manifest. "
            + HOW_TO_CHANGE
        )

    def test_moses_contracts_do_not_break_this_test(self, manifest):
        # K-01..K-05 dan K-12 sengaja di luar manifest (lihat docstring modul).
        assert manifest["outside_this_manifest"]["owner"] == "Moses"
        assert set(manifest["outside_this_manifest"]["ids"]) == {
            "K-01",
            "K-02",
            "K-03",
            "K-04",
            "K-05",
            "K-12",
        }


class TestFrozenContractsAreUnchanged:
    @pytest.mark.parametrize("cid", ["K-06", "K-07", "K-08", "K-09", "K-10", "K-11"])
    def test_contract_matches_the_frozen_hash(self, manifest, cid):
        entry = next(c for c in manifest["contracts"] if c["id"] == cid)
        path = CONTRACTS / entry["file"]
        assert path.exists(), f"{entry['file']} hilang. " + HOW_TO_CHANGE
        actual = canonical_hash(json.loads(path.read_text(encoding="utf-8")))
        assert actual == entry["sha256"], f"{cid} berubah. " + HOW_TO_CHANGE


class TestHashMethodIsRobust:
    SAMPLE = {"b": [1, 2, {"z": "é", "a": None}], "a": "x"}

    def test_line_endings_and_indentation_do_not_change_the_hash(self):
        pretty_lf = json.dumps(self.SAMPLE, indent=2, ensure_ascii=False)
        pretty_crlf = pretty_lf.replace("\n", "\r\n")
        compact = json.dumps(self.SAMPLE, separators=(",", ":"), ensure_ascii=False)
        hashes = {
            canonical_hash(json.loads(text))
            for text in (pretty_lf, pretty_crlf, compact)
        }
        assert len(hashes) == 1

    def test_key_order_does_not_change_the_hash(self):
        reordered = {"a": "x", "b": [1, 2, {"a": None, "z": "é"}]}
        assert canonical_hash(reordered) == canonical_hash(self.SAMPLE)

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda d: d.update(a="y"),
            lambda d: d["b"].append(3),
            lambda d: d["b"][2].update(z="e"),
        ],
    )
    def test_any_content_change_changes_the_hash(self, mutate):
        changed = json.loads(json.dumps(self.SAMPLE))
        mutate(changed)
        assert canonical_hash(changed) != canonical_hash(self.SAMPLE)

    def test_real_contract_change_is_detected(self, manifest):
        entry = manifest["contracts"][0]
        obj = json.loads((CONTRACTS / entry["file"]).read_text(encoding="utf-8"))
        obj["x-tampered"] = True
        assert canonical_hash(obj) != entry["sha256"]
