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

import re

from generator import ContractError, _continuity_report, generate_package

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
    with pytest.raises(ContractError, match="--continue-from 须指向含 manifest.json"):
        generate_package(_input(tmp_path, "e.json"), tmp_path / "four", profile_name=PROFILE, fixture=True,
                         continue_from=tmp_path)


@pytest.mark.parametrize("raw", [b"{not json", b"[]", b'{"files": []}'])
def test_continue_from_names_the_flag_on_a_malformed_manifest(tmp_path: Path, raw: bytes):
    broken = tmp_path / "old"
    broken.mkdir()
    (broken / "manifest.json").write_bytes(raw)
    with pytest.raises(ContractError, match="--continue-from 的 manifest.json 无法读取"):
        generate_package(_input(tmp_path, "a.json"), tmp_path / "two", profile_name=PROFILE, fixture=True,
                         continue_from=broken)


def test_continue_from_rejects_a_data_folder_linked_from_outside(tmp_path: Path):
    first = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    outside = tmp_path / "elsewhere"
    (first / "data").rename(outside)
    (first / "data").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ContractError, match="校验失败"):
        generate_package(_input(tmp_path, "b.json"), tmp_path / "two", profile_name=PROFILE, fixture=True,
                         continue_from=first)


def test_same_id_new_title_is_reported_as_reused_not_merged(tmp_path: Path):
    first = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    concepts = json.loads((first / "data/concepts.json").read_text(encoding="utf-8"))
    target = concepts[1]

    def retitle(payload):
        next(c for c in payload["concepts"] if c["id"] == target["id"])["title"] = "完全不同的考点"

    second = generate_package(_input(tmp_path, "b.json", retitle), tmp_path / "two", profile_name=PROFILE,
                              fixture=True, continue_from=first)
    report = json.loads((second / "reports/continuity.json").read_text(encoding="utf-8"))
    assert report["status"] == "review_required"
    assert target["id"] not in report["merged_concepts"]
    assert report["id_reused_on_other_material"]["concepts"] == [
        {"id": target["id"], "previous_title": target["title"], "title": "完全不同的考点"}]


def test_a_package_from_an_older_skill_is_reported_as_not_mergeable(tmp_path: Path):
    first = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    meta = _manifest(first)
    for key in ("identity_namespace", "identity_predecessor"):
        meta.pop(key)
    (first / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    second = generate_package(_input(tmp_path, "b.json"), tmp_path / "two", profile_name=PROFILE,
                              fixture=True, continue_from=first)
    report = json.loads((second / "reports/continuity.json").read_text(encoding="utf-8"))
    assert report["status"] == "predecessor_without_identity"
    assert report["merged_concepts"] == [] and report["merged"] == {}


def test_report_covers_every_kind_and_matches_the_site_rule():
    previous = {"manifest_sha256": "0" * 64, "identity_namespace": "quick-pass-exam/" + PROFILE, "records": {
        "concepts": [{"id": "c1", "title": "成本绩效指数"}, {"id": "c2", "title": "挣值"}, {"id": "c1", "title": "后写的同 ID"}],
        "sources": [{"id": "guide", "title": "第一章教材"}, {"id": "bank", "title": "真题"}],
        "teaching-evidence": [{"id": "ev1", "source_id": "guide", "excerpt": "甲"}],
        "cases": [], "methods": []}}
    current = {"concepts": [{"id": "c1", "title": "进度绩效指数"}, {"id": "n1", "title": "挣值"}, {"id": "u1", "title": ""}],
               "sources": [{"id": "guide", "title": "第二章教材"}, {"id": "bank", "title": "真题"}],
               "teaching-evidence": [{"id": "ev1", "source_id": "guide", "excerpt": "乙"}]}
    report = _continuity_report(previous, current, PROFILE)
    assert report["status"] == "review_required"
    assert report["merged"] == {"sources": ["bank"]}
    reused = report["id_reused_on_other_material"]
    assert reused["concepts"] == [{"id": "c1", "previous_title": "成本绩效指数", "title": "进度绩效指数"}]  # first wins
    assert [r["id"] for r in reused["sources"]] == ["guide"] and [r["id"] for r in reused["teaching-evidence"]] == ["ev1"]
    assert report["missing_from_new"] == {"concepts": ["c2"]}
    assert report["same_title_different_id"] == [{"id": "n1", "title": "挣值", "previous_ids": ["c2"]}]  # empty titles never match


def test_namespace_passes_the_site_format():
    for profile in ("ruankao-xitixiangmu", "ruankao-xitongjicheng"):
        assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", "quick-pass-exam/" + profile)


def test_cli_accepts_continue_from(tmp_path: Path):
    first = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    r = subprocess.run([sys.executable, str(ROOT / "scripts/quick-pass.py"), "--input", str(_input(tmp_path, "b.json")),
                        "--profile", PROFILE, "--fixture", "--output", str(tmp_path / "two"),
                        "--continue-from", str(first)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / "two/reports/continuity.json").read_text(encoding="utf-8"))["status"] == "aligned"
    assert "合并" not in r.stderr                                       # aligned: no merge warning


def test_cli_warns_per_finding_and_rejects_continue_from_where_it_is_ignored(tmp_path: Path):
    first = generate_package(_input(tmp_path, "a.json"), tmp_path / "one", profile_name=PROFILE, fixture=True)
    target = json.loads((first / "data/concepts.json").read_text(encoding="utf-8"))[1]

    def retitle(payload):
        next(c for c in payload["concepts"] if c["id"] == target["id"])["title"] = "完全不同的考点"
    cmd = [sys.executable, str(ROOT / "scripts/quick-pass.py"), "--profile", PROFILE, "--continue-from", str(first)]
    r = subprocess.run(cmd + ["--input", str(_input(tmp_path, "b.json", retitle)), "--fixture", "--output", str(tmp_path / "two")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "换新 ID（只改标题不够）" in r.stderr and "同名但 ID 不同" not in r.stderr
    r = subprocess.run(cmd + ["--input", str(_input(tmp_path, "c.json")), "--import-only", "--output", str(tmp_path / "three")],
                       capture_output=True, text=True)
    assert r.returncode == 2 and "--continue-from 只在生成学习包时使用" in r.stderr
