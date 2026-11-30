"""Synthetic import-boundary regressions; no real exam material."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from generator import ContractError, _profile, generate_package, validate_questions
from test_generation import sample


@pytest.mark.parametrize("label", ["（29）A", "a", " A", "A ", "AA", "F", "", None, 1, [], {}])
def test_invalid_labels_fail_with_question_and_original_value(label):
    payload = sample()
    payload["questions"][0]["options"][0]["label"] = label
    before = copy.deepcopy(payload)
    with pytest.raises(ContractError, match="q1.*选项") as exc:
        validate_questions(payload)
    assert repr(label) in str(exc.value)
    assert payload == before  # Never normalize OCR labels silently.


def test_exact_abcde_unique_labels_and_answer_links():
    payload = sample()
    payload["questions"][0]["options"].extend(
        {"label": c, "text": c, "is_correct": False} for c in "CDE")
    assert validate_questions(payload) == payload["questions"]
    payload["questions"][0]["options"][1]["label"] = "A"
    with pytest.raises(ContractError, match="q1.*重复"):
        validate_questions(payload)
    for answer in ("F", "AF", "AC"):
        payload = sample()
        payload["questions"][0]["answer"] = answer
        with pytest.raises(ContractError, match="q1.*未知选项"):
            validate_questions(payload)


@pytest.mark.parametrize("name", ["unknown", "ruankao-xitixiangmu-v4outline"])
def test_new_profile_file_does_not_create_supported_subject(tmp_path, monkeypatch, name):
    import generator
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / (name + ".json")).write_text('{}')
    monkeypatch.setattr(generator, "ROOT", tmp_path)
    with pytest.raises(ContractError, match="基础科目.*--syllabus"):
        _profile(name)


def syllabus(profile="ruankao-xitixiangmu"):
    return {"profile": profile, "syllabus_authority": "Synthetic test authority, not a real syllabus",
            "syllabus_tree": [{"id": "sample:1", "title": "Synthetic chapter",
                               "children": [{"id": "sample:1.1", "title": "Synthetic section"}]}]}


@pytest.mark.parametrize("profile", ["ruankao-xitixiangmu", "ruankao-xitongjicheng"])
def test_cli_syllabus_keeps_base_identity_and_renders_tree(tmp_path, profile):
    import subprocess
    source = tmp_path / "syllabus.json"
    source.write_text(json.dumps(syllabus(profile)))
    out = tmp_path / "output"
    result = subprocess.run([sys.executable, str(ROOT / "scripts/quick-pass.py"),
        "--input", str(ROOT / "examples/agent-content.json"), "--agent-content",
        "--profile", profile, "--syllabus", str(source), "--output", str(out)],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["profile"] == profile
    assert manifest["syllabus_sha256"]
    report = json.loads((out / "reports/quality-report.json").read_text())
    assert "SYLLABUS_AUTHORITY_MISSING" not in {
        f["code"] for f in report["generation_review"]["findings"]}
    assert "Synthetic section" in (out / "web/index.html").read_text()
    assert _profile(profile).get("syllabus_tree") is None


@pytest.mark.parametrize("change", [
    lambda s: s.update(profile="ruankao-xitongjicheng"),
    lambda s: s.update(extends="ruankao-xitixiangmu"),
    lambda s: s.update(syllabus_authority=" "),
    lambda s: s.update(syllabus_authority=[]),
    lambda s: s.update(syllabus_tree=[]),
    lambda s: s.update(syllabus_tree={}),
    lambda s: s["syllabus_tree"][0].update(id=""),
    lambda s: s["syllabus_tree"][0].update(title=""),
    lambda s: s["syllabus_tree"][0].update(children={}),
    lambda s: s["syllabus_tree"][0]["children"][0].update(id="sample:1"),
])
def test_bad_syllabus_fails_before_output(tmp_path, change):
    data = syllabus()
    change(data)
    source = tmp_path / "syllabus.json"
    source.write_text(json.dumps(data))
    with pytest.raises(ContractError, match="考纲"):
        generate_package(ROOT / "examples/agent-content.json", tmp_path / "output",
            profile_name="ruankao-xitixiangmu", agent_content=True, syllabus=source)
    assert not (tmp_path / "output").exists()


def test_repair_does_not_suggest_new_profile():
    from generation_review import review_generation
    report = review_generation([], [{"id": "c"}], [], [], [], [], {})
    repair = next(f["repair"] for f in report["findings"] if f["code"] == "SYLLABUS_AUTHORITY_MISSING")
    assert "不要新建 profile 或改科目 ID" in repair
    assert "--syllabus" in repair


@pytest.mark.parametrize("change", [lambda p: p.update(exam_code="derived"),
                                   lambda p: p.update(extends="ruankao-xitixiangmu")])
def test_base_profile_cannot_be_repurposed(tmp_path, monkeypatch, change):
    import generator
    data = _profile("ruankao-xitixiangmu")
    change(data)
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles/ruankao-xitixiangmu.json").write_text(json.dumps(data))
    monkeypatch.setattr(generator, "ROOT", tmp_path)
    with pytest.raises(ContractError, match="基础 profile.*--syllabus"):
        _profile("ruankao-xitixiangmu")


def test_packaging_rechecks_final_question_labels(tmp_path, monkeypatch):
    import generator
    supplied = generator._supplied_content

    def invalid_output(*a, **kw):
        questions, *rest = supplied(*a, **kw)
        questions[0]["options"][0]["label"] = "F"
        return questions, *rest

    monkeypatch.setattr(generator, "_supplied_content", invalid_output)
    with pytest.raises(ContractError, match="选项 label.*F"):
        generate_package(ROOT / "examples/agent-content.json", tmp_path / "out",
                         profile_name="ruankao-xitixiangmu", agent_content=True)
    assert not (tmp_path / "out").exists()
