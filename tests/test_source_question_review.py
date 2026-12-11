import copy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generator import ContractError, generate_package
from method_coverage import audit_method_coverage
from package_audit import audit_package
from source_question_review import SCHEMA, audit_source_questions
from test_method_coverage import sample
from test_package_audit import inputs


def review(q, source="bank"):
    return {"schema_version": SCHEMA, "papers": [{
        "source_id": source, "expected_numbers": ["1"],
        "items": [{"number": "1", "page": 2, "decision": "included", "question_id": q}]}]}


def base():
    q, cases, methods, inv = sample()
    q[0].update(source_id="bank", source_page=2)
    inv["source_review"] = review("q1")
    sources = [dict(id="bank", role="question_bank", path="paper.pdf", page_count=4)]
    return q, cases, methods, inv, sources


@pytest.mark.parametrize("change,code", [
    ("absent_paper", "SOURCE_PAPER_UNREVIEWED"), ("gap", "SOURCE_QUESTION_UNACCOUNTED"),
    ("duplicate", "SOURCE_QUESTION_LINK_INVALID"), ("wrong_page", "SOURCE_QUESTION_ORIGIN_MISMATCH"),
    ("missing_page", "SOURCE_QUESTION_PAGE_INVALID"), ("pending", "SOURCE_QUESTION_UNRESOLVED"),
    ("scope", "SOURCE_QUESTION_SCOPE_MISSING"), ("cross_paper", "SOURCE_QUESTION_ORIGIN_MISMATCH"),
])
def test_partial_paper_blocks_even_when_another_method_is_valid(change, code):
    q, c, m, inv, sources = base()
    paper = inv["source_review"]["papers"][0]
    items = paper["items"]
    if change == "absent_paper":
        sources.append(dict(sources[0], id="second"))
    if change == "gap":
        paper["expected_numbers"].append("2")
    if change == "duplicate":
        items.append(dict(items[0], number="2"))
        paper["expected_numbers"].append("2")
    if change == "wrong_page":
        items[0]["page"] = 3
    if change == "missing_page":
        items[0].pop("page")
    if change in ("pending", "scope"):
        items.append(dict(number="2", page=3, reason="图表未读",
                          decision="unresolved" if change == "pending" else "outside_requested_scope"))
        paper["expected_numbers"].append("2")
    if change == "cross_paper":
        sources.append(dict(sources[0], id="other"))
        paper["source_id"] = "other"
    result = audit_method_coverage(q, c, m, inv, sources=sources, required=True)
    assert result["status"] == "blocked"
    assert code in {f["code"] for f in result["findings"]}


def test_per_paper_counts_and_explicit_scope():
    q, c, m, inv, sources = base()
    paper = inv["source_review"]["papers"][0]
    paper["expected_numbers"].append("2")
    paper["items"].append(dict(number="2", page=3, reason="该问是论文", scope_basis="本次只做选择",
                               decision="outside_requested_scope"))
    result = audit_method_coverage(q, c, m, inv, sources=sources, required=True)
    assert result["status"] == "passed"
    assert result["source_review"]["papers"] == [
        dict(source_id="bank", expected=2, included=1, outside_requested_scope=1, unresolved=0)]


def test_supplement_is_checked_with_nonzero_method_count():
    q, c, m, inv, sources = base()
    sources.append(dict(id="guide", role="teaching_material", path="计算题专题.pdf", page_count=6))
    def result():
        return audit_method_coverage(q, c, m, inv, sources=sources,
                                     evidence=[dict(id="e1", source_id="guide")])
    assert result()["status"] == "blocked"
    entry = dict(decision="supports", method_ids=["m1"], locator="例1", excerpt="示例原文",
                 reason="该例与本题使用相同算法", page=3)
    inv["source_review"]["materials"] = {"guide": entry}
    assert result()["status"] == "blocked"
    m[0]["evidence_ids"] = ["e1"]
    assert result()["status"] == "passed"
    entry.update(decision="reference_only", method_ids=[])
    assert result()["status"] == "blocked"
    m[0]["evidence_ids"] = []
    assert result()["status"] == "passed"


@pytest.mark.parametrize("with_solution", [True, False])
def test_numeric_reasoning_conflict_and_valid_numeric_recall(with_solution):
    q, c, _, inv, sources = base()
    q[0].update(question_zh="制度公布于哪一年？", options=[{"text":"2022"},{"text":"2023"}])
    row = inv["items"][0]
    row.update(classification="non_calculation", reason="按原文识别年份", requirements=[])
    assert audit_method_coverage(q,c,[],inv,sources=sources)["status"] == "passed"
    q[0].update(question_zh="由握手总次数为 21，则参会者人数为（ ）。" if not with_solution else "求每件成本",
                options=[{"text":"6"},{"text":"7"}], explanation="42÷7=6" if with_solution else "")
    assert audit_method_coverage(q,c,[],inv,sources=sources)["status"] == "blocked"


def test_case_number_collision_and_misclassification():
    q, _, _, inv, sources = base()
    sub = dict(id="q1", source_pages=[2], original_number="（1）", question="求该项目总工期", type="calculation")
    case = dict(source_id="bank", original_number="案例一", sub_questions=[sub], scenario="工期均已给出")
    row = inv["items"][0]
    row.update(classification="non_calculation", reason="术语选择题", requirements=[])
    result = audit_method_coverage([], [case], [], inv, sources=sources)
    codes = {f["code"] for f in result["findings"]}
    assert {"SOURCE_QUESTION_NUMBER_MISMATCH","METHOD_CASE_CLASSIFICATION_CONFLICT"} <= codes


def test_bulk_reason_needs_question_specific_evidence():
    q, _, _, inv, _ = base()
    q.append(dict(q[0],id="q2",question_zh="识别另一项术语"))
    row = inv["items"][0]
    row.update(classification="non_calculation", reason="术语题", requirements=[])
    row.pop("input_excerpt")
    inv["items"].append(dict(row,question_id="q2"))
    assert audit_method_coverage(q,[],[],inv)["status"] == "blocked"
    for obj,r in zip(q,inv["items"]):
        r["input_excerpt"] = obj["question_zh"]
    assert audit_method_coverage(q,[],[],inv)["status"] == "passed"


def test_new_generation_fails_and_legacy_package_is_limited(tmp_path):
    path, root, inventory = inputs(tmp_path)
    output = generate_package(path, tmp_path / "ok", profile_name="ruankao-xitixiangmu",
                              agent_content=True, source_root=root, source_inventory=inventory)
    payload = json.loads(path.read_text())
    payload["method_coverage"].pop("source_review")
    path.write_text(json.dumps(payload))
    with pytest.raises(ContractError, match="计算方法覆盖"):
        generate_package(path, tmp_path / "failed", profile_name="ruankao-xitixiangmu", agent_content=True)
    assert not (tmp_path/"failed").exists()
    (output/"data/method-coverage.json").write_text(json.dumps(payload["method_coverage"]))
    result = audit_package(output)
    assert result["status"] == result["delivery_status"] == "limited"
