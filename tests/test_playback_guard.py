"""Synthetic baseline and staged package. No user input or installed reader required."""
import hashlib
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playback_guard import compare_playback
from qp_graph_courses import teaching_course
from qp_lesson import teaching_lesson


def sample():
    sources = [dict(id="exam", page_count=2, sha256="a" * 64)]
    questions = [dict(id=q, source_id="exam", source_page=1, explanation="原解析") for q in ("q", "other")]
    children = [dict(id=k, method_ids=["answer"], source_pages=[1],
                     reference_answer=dict(source_id="exam", sub_question_id=k, status="verified",
                                           source_pages=[2])) for k in ("task", "sibling")]
    data = dict(questions=questions, sources=sources, cases=[
        dict(id="case", source_id="exam", scenario="情境", sub_questions=children)])
    pairs = dict(id="pairs", type="calculation", title="渠道", formula="n(n-1)/2",
                 question_ids=["q"], qp_steps=dict(inputs=[1]), extra="原字段")
    step = dict(id="read", title="读题", explain="定位来源", source="table")
    pairs["graph_courses"] = [teaching_course(
        data, pairs, topic="沟通", question_ref="q", channels=6,
        sources=[dict(id="table", source_id="exam", page=1)],
        steps=[dict(step, action="show-channels")])]
    answer = dict(id="answer", title="简答", type="answering", sub_question_ids=["task"])
    answer.update(teaching_lesson(data, answer, sub_question_id="task", table_page=1,
                                  answer_page=2, steps=[step]))
    data["methods"] = [pairs, answer, dict(id="plain", title="纯文字")]
    return data


def write(root, data, baseline=False):
    (root / "data").mkdir(parents=True, exist_ok=True)
    files = {}
    for key, rows in data.items():
        name = f"data/{key}.json"
        raw = json.dumps(rows, ensure_ascii=False).encode()
        (root / name).write_bytes(raw)
        files[name] = hashlib.sha256(raw).hexdigest()
    if baseline:
        manifest = dict(schema_version="quick-pass-package-v1", files=files, method_count=len(data["methods"]))
        (root / "manifest.json").write_text(json.dumps(manifest))


@pytest.fixture
def packages(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    data = sample()
    write(old, data, baseline=True)
    return old, new, data


def blocked(old, new, code, target):
    report = compare_playback(old, new)
    assert report["status"] == "blocked"
    assert any(f["code"] == code and f["id"] == target and f["repair"] for f in report["findings"])
    json.dumps(report)


def test_concepts_and_unbound_questions_can_change_and_methods_can_be_added(packages):
    old, new, data = packages
    data["methods"].reverse()
    data["methods"].append(dict(id="extra", title="新方法"))
    data["questions"][1]["explanation"] = "无关题可修订"
    data["questions"].reverse()
    data["concepts"] = [dict(id="c", title="重编知识卡")]
    write(new, data)
    assert not (new / "manifest.json").exists()
    assert compare_playback(old, new) == dict(status="passed", findings=[], previous_method_count=3,
                                               current_method_count=4, preserved_method_count=3,
                                               bound_method_count=2)


@pytest.mark.parametrize("field", ["title", "formula", "qp_steps", "graph_courses", "extra"])
def test_entire_method_is_frozen(packages, field):
    old, new, data = packages
    del data["methods"][0][field]
    write(new, data)
    blocked(old, new, "PLAYBACK_METHOD_CHANGED", "pairs")


def test_type_changes_and_omissions(packages):
    old, new, data = packages
    pairs, answer, _ = data["methods"]
    pairs["qp_steps"]["inputs"] = [True]  # Python equality treats True and 1 as equal.
    del answer["lesson"]
    data["methods"].pop()
    write(new, data)
    blocked(old, new, "PLAYBACK_METHOD_CHANGED", "pairs")
    blocked(old, new, "PLAYBACK_METHOD_CHANGED", "answer")
    blocked(old, new, "PLAYBACK_METHOD_MISSING", "plain")


@pytest.mark.parametrize("field,target", [
    ("question", "pairs"), ("case", "answer"), ("sibling", "answer"),
    ("source", "pairs"), ("deleted", "pairs"), ("page", "answer")])
def test_reader_sources_are_frozen(packages, field, target):
    old, new, data = packages
    if field == "question":
        data["questions"][0]["explanation"] = "只改解析也会改变图解的来源哈希"
    elif field == "case":
        data["cases"][0]["scenario"] += "变更"
    elif field == "sibling":
        data["cases"][0]["sub_questions"][1]["prompt"] = "同案例的其他小问"
    elif field == "source":
        data["sources"][0]["sha256"] = "b" * 64
    elif field == "deleted":
        data["questions"].pop(0)
    else:
        data["sources"][0]["page_count"] = 1
    write(new, data)
    blocked(old, new, "PLAYBACK_BINDING_CHANGED", target)


@pytest.mark.parametrize("kind", ["directed-weighted", "plane", "decision", "channels"])
def test_reference_bindings(tmp_path, kind):
    old, new = tmp_path / "old", tmp_path / "new"
    vector = json.loads((ROOT / "references" / f"{kind}.json").read_bytes())
    card = vector["method"]
    if kind == "channels":
        card["graph_courses"] = [vector["expected"]]
    else:
        card.update(vector["expected"])
    data = dict({"cases": [], "questions": []}, **vector["index"], methods=[card])
    for case in data["cases"]:
        case["id"] = "case"
    write(old, data, baseline=True)
    write(new, data)
    assert compare_playback(old, new)["status"] == "passed"
    if kind == "decision":
        data["sources"][1]["sha256"] = "f" * 64  # Bound textbook, not the exam.
    elif kind == "channels":
        data["cases"][0]["scenario"] = "原案例背景变化"
    else:
        data["questions"][-1]["explanation"] = "仅更新解析"
    write(new, data)
    blocked(old, new, "PLAYBACK_BINDING_CHANGED", card["id"])
    card.pop("graph_courses" if kind == "channels" else "qp_visual")
    write(new, data)
    blocked(old, new, "PLAYBACK_METHOD_CHANGED", card["id"])


@pytest.mark.parametrize("failure", ["checksum", "missing", "duplicate", "invalid_json", "key",
                                     "manifest_path", "symlink", "linked_data"])
def test_corrupt_package_fails_closed(packages, failure):
    old, new, data = packages
    write(new, data)
    if failure == "checksum":
        path = old / "data/methods.json"
        path.write_bytes(path.read_bytes() + b" ")
    elif failure == "missing":
        (old / "data/questions.json").unlink()
    elif failure == "duplicate":
        data["methods"].append(data["methods"][0])
        write(new, data)
    elif failure == "invalid_json":
        (new / "data/questions.json").write_bytes(b"{")
    elif failure == "key":
        (new / "data/sources.json").write_bytes(b'[{"id":"x","id":"exam"}]')
    elif failure == "manifest_path":
        path = old / "manifest.json"
        manifest = json.loads(path.read_bytes())
        manifest["files"]["../outside"] = "0" * 64
        path.write_text(json.dumps(manifest))
    elif failure == "symlink":
        path = old / "data/cases.json"
        path.unlink()
        path.symlink_to(new / "data/cases.json")
    else:
        (new / "data").rename(new / "other")
        (new / "data").symlink_to(new / "other", target_is_directory=True)
    target = "previous" if failure in ("checksum", "missing", "manifest_path", "symlink") else "current"
    blocked(old, new, "PLAYBACK_PACKAGE_INVALID", target)
