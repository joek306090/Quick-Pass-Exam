"""Generating the same material again: identity fields a study site uses to merge cards.

Fixture mode only; no provider call.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from generator import ContractError, generate_package

FIXTURE = ROOT / "examples" / "learning-package-input.json"
PROFILE = "ruankao-xitixiangmu"


def _input(tmp_path: Path, name: str, change=None) -> Path:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if change:
        change(payload)
    path = tmp_path / name
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _manifest(package: Path) -> dict:
    return json.loads((package / "manifest.json").read_text(encoding="utf-8"))


def test_every_package_declares_a_stable_namespace(tmp_path: Path):
    out = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    meta = _manifest(out)
    assert meta["identity_namespace"] == "quick-pass-exam/" + PROFILE
    assert meta["identity_predecessor"] is None
    assert not (out / "reports/continuity.json").exists()


def test_continue_from_links_the_earlier_package_and_reports_alignment(tmp_path: Path):
    first = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    concepts = json.loads((first / "data/concepts.json").read_text(encoding="utf-8"))
    keep, other = concepts[0], concepts[1]

    def again(payload):
        rows = payload["concepts"]
        target = next(c for c in rows if c["id"] == other["id"])
        old = target["id"]
        target["id"] = old + "_v2"  # same title, new ID: will not merge
        for q in payload["questions"]:
            q["concept_ids"] = [target["id"] if c == old else c for c in q.get("concept_ids") or []]
        for c in rows:
            rel = c.get("learning_relations") or {}
            for key, ids in rel.items():
                rel[key] = [target["id"] if x == old else x for x in ids]

    second = generate_package(_input(tmp_path, "b.json", again), tmp_path / "two", profile_name=PROFILE,
                              fixture=True, continue_from=first)
    meta = _manifest(second)
    assert meta["identity_namespace"] == "quick-pass-exam/" + PROFILE
    assert meta["identity_predecessor"] == hashlib.sha256((first / "manifest.json").read_bytes()).hexdigest()
    report = json.loads((second / "reports/continuity.json").read_text(encoding="utf-8"))
    assert meta["files"]["reports/continuity.json"] == hashlib.sha256((second / "reports/continuity.json").read_bytes()).hexdigest()
    assert keep["id"] in report["merged_concepts"]
    assert report["status"] == "review_required"
    assert report["same_title_different_id"] == [{"id": other["id"] + "_v2", "title": other["title"],
                                                  "previous_ids": [other["id"]]}]


def test_continue_from_rejects_other_profile_tampering_and_nesting(tmp_path: Path):
    first = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    with pytest.raises(ContractError, match="科目"):
        generate_package(_input(tmp_path, "b.json"), tmp_path / "two", profile_name="ruankao-xitongjicheng",
                         fixture=True, continue_from=first)
    with pytest.raises(ContractError, match="输出目录"):
        generate_package(_input(tmp_path, "c.json"), first / "nested", profile_name=PROFILE, fixture=True,
                         continue_from=first)
    (first / "data/concepts.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ContractError, match="校验失败"):
        generate_package(_input(tmp_path, "d.json"), tmp_path / "three", profile_name=PROFILE, fixture=True,
                         continue_from=first)
    with pytest.raises(ContractError, match="manifest"):
        generate_package(_input(tmp_path, "e.json"), tmp_path / "four", profile_name=PROFILE, fixture=True,
                         continue_from=tmp_path)


def test_cli_accepts_continue_from(tmp_path: Path):
    first = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    r = subprocess.run([sys.executable, str(ROOT / "scripts/quick-pass.py"), "--input", str(_input(tmp_path, "b.json")),
                        "--profile", PROFILE, "--fixture", "--output", str(tmp_path / "two"),
                        "--continue-from", str(first)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / "two/reports/continuity.json").read_text(encoding="utf-8"))["status"] == "aligned"
