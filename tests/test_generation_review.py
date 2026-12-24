"""Synthetic completeness regression; no claims about real source semantics."""
import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generation_review import LABELS, review_generation
from test_case_contract import sample, check


def payload() -> dict[str, Any]:
    return dict(
        questions=[{"id": "q", "needs_figure": False}], cases=[], methods=[],
        concepts=[{"id": cid, "chapter": "exam:1", "source_questions": ["q"],
                   "study_advice": {"kind": "required", "label": "必背", "evidence": [
                       {"type": "question_frequency", "count": 1, "question_ids": ["q"],
                        "scope": "synthetic sample", "paper_count": 5, "reason": "Sample demonstrates the rule"}]},
                   "learning_relations": {"related_concepts": [other]}}
                  for cid, other in (("a", "b"), ("b", "a"))],
        sources=[{"id": "guide", "path": "guide.pdf", "role": "teaching_material", "page_count": 2}],
        evidence=[{"id": "e", "source_id": "guide", "concept_ids": ["a", "b"]}],
        profile={"syllabus_authority": "synthetic authority, NOT real syllabus",
                 "syllabus_tree": [{"id": "exam:1", "title": "Synthetic chapter"}]},
        inventory={"confirmed_materials": ["guide.pdf"], "files": [
            {"path": "guide.pdf", "source_id": "guide", "decision": "included",
             "parse_review": {"status": "text", "pages_read": 2, "text_chars": 20, "reason": "sample text"}}]})


def codes(report):
    return {r["code"] for r in report["findings"]}


def test_complete_declarations_and_four_levels():
    for kind, label in LABELS.items():
        p = payload()
        # Core from frequency needs the questions to really span 5 papers.
        p["questions"] = [{"id": f"q{i}" if i else "q", "needs_figure": False, "source_paper": f"paper-{i}"} for i in range(5)]
        p["concepts"][0]["study_advice"].update(kind=kind, label=label)
        report = review_generation(**p)
        assert report["status"] == "passed"
        assert report["teaching"]["materials"][0]["concept_count"] == 2
        assert report["graph"]["edge_count"] == 2


@pytest.mark.parametrize("change,expected", [
    (lambda p: p["inventory"]["confirmed_materials"].append("missing.pdf"), "CONFIRMED_MATERIAL_NOT_IN_INVENTORY"),
    (lambda p: p["inventory"]["files"][0].pop("parse_review"), "TEACHING_PARSE_UNVERIFIED"),
    (lambda p: p["inventory"]["files"][0]["parse_review"].update(pages_read=1), "TEACHING_PARSE_UNVERIFIED"),
    (lambda p: p["evidence"].clear(), "TEACHING_ZERO_CONCEPTS"),
    (lambda p: p["profile"].clear(), "SYLLABUS_AUTHORITY_MISSING"),
    (lambda p: p["concepts"][0].update(chapter=""), "CONCEPT_CHAPTER_UNMATCHED"),
    (lambda p: p["concepts"][0].pop("study_advice"), "STUDY_ADVICE_MISSING_OR_INVALID"),
    (lambda p: p["concepts"][0]["study_advice"].update(kind=[]), "STUDY_ADVICE_MISSING_OR_INVALID"),
    (lambda p: p["concepts"][0]["study_advice"].update(evidence=[]), "STUDY_ADVICE_BASIS_MISSING_OR_INVALID"),
    (lambda p: p["concepts"][0]["study_advice"]["evidence"][0].update(count=2), "STUDY_ADVICE_BASIS_MISSING_OR_INVALID"),
    (lambda p: p["concepts"][0]["study_advice"]["evidence"][0].update(question_ids=["unknown"]), "STUDY_ADVICE_BASIS_MISSING_OR_INVALID"),
    (lambda p: p["concepts"][0]["learning_relations"].update(related_concepts=["a", "unknown"]), "LEARNING_RELATION_INVALID"),
    (lambda p: [c.pop("learning_relations") for c in p["concepts"]], "LEARNING_GRAPH_EMPTY"),
])
def test_each_dimension_is_independent(change, expected):
    p = payload()
    change(p)
    report = review_generation(**p)
    assert report["status"] == "review_required"
    assert expected in codes(report)
    assert all(f["repair"] for f in report["findings"])


@pytest.mark.parametrize("value", [None, "false", 0, {}, []])
def test_unknown_figure_never_becomes_false(value):
    p = payload()
    p["questions"][0]["needs_figure"] = value
    assert "NEEDS_FIGURE_UNKNOWN" in codes(review_generation(**p))
    assert p["questions"][0]["needs_figure"] is None


def test_missing_figures_cases_children_and_explicit_booleans():
    p = payload()
    p["cases"] = [{"id": "case", "needs_figure": True,
                   "sub_questions": [{"id": "sub"}]}]
    result = review_generation(**p)
    assert result["figures"]["questions"] == [
        {"id": "q", "needs_figure": False}, {"id": "case", "needs_figure": True},
        {"id": "sub", "needs_figure": None}]


def test_zero_evidence_reason_does_not_silence_warning():
    p = payload()
    p["inventory"]["files"][0]["no_evidence_reason"] = "No supporting passage"
    p["evidence"] = []
    report = review_generation(**p)
    assert report["teaching"]["concepts_without_teaching_evidence"] == ["a", "b"]
    assert "TEACHING_ZERO_CONCEPTS" in codes(report)


@pytest.mark.parametrize("basis", [
    {"type": "source_evidence", "evidence_ids": ["e"], "reason": "Direct source support"},
    {"type": "syllabus_weight", "node_id": "exam:1", "value": "required",
     "locator": "synthetic section 1", "reason": "Explicit synthetic requirement"},
])
def test_alternative_level_basis_requires_real_links(basis):
    p = payload()
    p["concepts"][0]["study_advice"]["evidence"] = [basis]
    assert review_generation(**p)["levels"]["status"] == "passed"
    p["evidence"].clear()
    p["profile"].clear()
    assert "STUDY_ADVICE_BASIS_MISSING_OR_INVALID" in codes(review_generation(**p))


def test_unsupported_graph_keys_and_duplicate_syllabus_are_not_passed():
    p = payload()
    p["concepts"][0]["learning_relations"]["contains"] = ["b"]
    p["profile"]["syllabus_tree"].append({"id": "exam:1", "title": "duplicate"})
    assert codes(review_generation(**p)) >= {"LEARNING_RELATION_UNSUPPORTED", "SYLLABUS_NODE_DUPLICATE"}


def test_missing_steps_report_each_reason_without_inventing_steps():
    cases, methods = sample()
    methods[0]["qp_steps_omission_reason"] = "No reliable numeric basis in source"
    _, normalized, report = check(cases, methods)
    row = next(f for f in report["findings"] if f["code"] == "METHOD_QP_STEPS_MISSING")
    assert row["id"] == "method1" and row["reason"] == methods[0]["qp_steps_omission_reason"]
    assert "qp_steps" not in normalized[0]


def test_confirmed_book_cannot_hide_under_question_bank_role():
    p = payload()
    p["sources"][0]["role"] = "question_bank"
    assert "CONFIRMED_MATERIAL_SOURCE_MISMATCH" in codes(review_generation(**p))


def test_duplicate_inventory_and_invalid_graph_declaration_stay_visible():
    p = payload()
    p["inventory"]["files"].append({"path": "other.pdf", "decision": "included", "source_id": "guide",
                                  "parse_review": {"status": "unread"}})
    p["concepts"][0]["learning_relations"] = "invalid"
    result = review_generation(**p)
    assert codes(result) >= {"TEACHING_INVENTORY_AMBIGUOUS", "LEARNING_RELATION_INVALID"}
    assert len(result["teaching"]["materials"][0]["inventory_entries"]) == 2


def test_empty_concepts_never_pass_three_dimensions():
    p = payload()
    p["concepts"] = []
    result = review_generation(**p)
    assert all(result[s]["status"] == "review_required" for s in ("chapters", "levels", "graph"))


def test_empty_syllabus_id_cannot_legitimize_empty_chapter():
    p = payload()
    p["profile"]["syllabus_tree"].append({"id": "", "title": "bad authority node"})
    p["concepts"][0]["chapter"] = ""
    assert "CONCEPT_CHAPTER_UNMATCHED" in codes(review_generation(**p))


def test_nonpaginated_material_is_one_document_unit():
    p = payload()
    p["sources"][0].pop("page_count")
    p["inventory"]["files"][0]["parse_review"]["pages_read"] = 999
    assert "TEACHING_PARSE_UNVERIFIED" in codes(review_generation(**p))


def test_real_generation_persists_review_and_unknown(tmp_path):
    from test_agent_content import _agent_payload, _write
    from generator import generate_package
    source = _write(tmp_path, _agent_payload(tmp_path))
    out = generate_package(source, tmp_path / "output", profile_name="ruankao-xitixiangmu", agent_content=True)
    manifest = json.loads((out / "manifest.json").read_text())
    report = json.loads((out / "reports/quality-report.json").read_text())["generation_review"]
    assert manifest["quality_status"] == manifest["generation_review_status"] == "review_required"
    assert "CONCEPT_CHAPTER_UNMATCHED" in codes(report)
    assert json.loads((out / "data/questions.json").read_text())[0]["needs_figure"] is None


def _many(n, relation):
    p = payload()
    base = p["concepts"][0]
    p["concepts"] = [dict(base, id=f"c{i}", learning_relations=relation(i)) for i in range(n)]
    p["evidence"][0]["concept_ids"] = [c["id"] for c in p["concepts"]]
    return p


def test_sparse_learning_flow_is_reported_but_related_only_small_packages_pass():
    related = lambda i: {"related_concepts": [f"c{(i + 1) % 10}"]}
    report = review_generation(**_many(10, related))
    assert "LEARNING_FLOW_SPARSE" in codes(report)
    assert report["graph"]["flow_edge_count"] == 0
    chain = lambda i: {"prerequisites": [f"c{i - 1}"]} if i else {"related_concepts": ["c1"]}
    report = review_generation(**_many(10, chain))
    assert "LEARNING_FLOW_SPARSE" not in codes(report)
    assert report["graph"]["flow_edge_count"] == 9
    assert "LEARNING_FLOW_SPARSE" not in codes(review_generation(**payload()))


def test_prerequisite_and_next_for_same_pair_count_once():
    rel = lambda i: {"prerequisites": [f"c{i - 1}"]} if i == 1 else ({"next_concepts": ["c1"]} if i == 0 else {"related_concepts": ["c0"]})
    assert review_generation(**_many(10, rel))["graph"]["flow_edge_count"] == 1


FOCUS = {"note": "synthetic", "areas": [
    {"id": "calculation", "match": ["挣值"], "min": "core", "reason": "计算题每次都考"},
    {"id": "knowledge_area", "match": ["范围管理"], "min": "required", "reason": "主体"},
    {"id": "english", "match": ["专业英语"], "max": "watch", "reason": "固定题量"}]}


def _focused(title, kind, basis=None, **extra):
    p = payload()
    p["profile"]["exam_focus"] = FOCUS
    p["concepts"][0].update(title=title, **extra)
    p["concepts"][0]["study_advice"].update(kind=kind, label=LABELS[kind])
    if basis:
        p["concepts"][0]["study_advice"]["evidence"] = basis
    return p


def test_exam_focus_sets_floors_and_caps_from_title_or_chapter():
    assert "LEVEL_BELOW_EXAM_FOCUS" in codes(review_generation(**_focused("用挣值判断偏差", "basic")))
    # chapter_title comes from the syllabus tree, so the chapter's name counts too.
    chapter = _focused("确认范围", "watch")
    chapter["profile"]["syllabus_tree"][0]["title"] = "项目范围管理"
    assert "LEVEL_BELOW_EXAM_FOCUS" in codes(review_generation(**chapter))
    assert "LEVEL_ABOVE_EXAM_FOCUS_CAP" in codes(review_generation(**_focused("专业英语", "core")))
    ok = review_generation(**_focused("用挣值判断偏差", "core", [{"type": "exam_focus", "area": "calculation", "reason": "计算题每次都考"}]))
    assert ok["levels"]["status"] == "passed"
    # An exam_focus basis must name an area the concept really belongs to.
    bad = _focused("政府采购法", "required", [{"type": "exam_focus", "area": "calculation", "reason": "x"}])
    assert "STUDY_ADVICE_BASIS_MISSING_OR_INVALID" in codes(review_generation(**bad))


def test_a_few_papers_cannot_make_a_concept_core():
    small = _focused("政府采购法", "core")
    small["concepts"][0]["study_advice"]["evidence"][0].pop("paper_count")
    assert "LEVEL_FREQUENCY_SAMPLE_SMALL" in codes(review_generation(**small))
    enough = _focused("政府采购法", "core")
    enough["concepts"][0]["study_advice"]["evidence"][0]["paper_count"] = 3
    assert "LEVEL_FREQUENCY_SAMPLE_SMALL" in codes(review_generation(**enough))
    enough["concepts"][0]["study_advice"]["evidence"][0]["paper_count"] = 6
    # A declared count cannot exceed the papers the package's questions really come from.
    assert "LEVEL_FREQUENCY_SAMPLE_SMALL" in codes(review_generation(**enough))
    enough["questions"] = [dict(enough["questions"][0], id=f"q{i}" if i else "q", source_paper=f"2020-{i}") for i in range(6)]
    assert "LEVEL_FREQUENCY_SAMPLE_SMALL" not in codes(review_generation(**enough))
    # Any other basis (e.g. repeated in a textbook) cannot carry core on its own either.
    other = _focused("政府采购法", "core")
    other["concepts"][0]["study_advice"]["evidence"].append({"type": "exam_focus", "area": "calculation", "reason": "x"})
    other["concepts"][0]["study_advice"]["evidence"][0]["paper_count"] = 5
    assert "LEVEL_FREQUENCY_SAMPLE_SMALL" in codes(review_generation(**other))
    # A calculation topic (floor core) may be core without counting papers.
    calc = _focused("用挣值判断偏差", "core", [{"type": "exam_focus", "area": "calculation", "reason": "计算题每次都考"}])
    assert "LEVEL_FREQUENCY_SAMPLE_SMALL" not in codes(review_generation(**calc))


def test_focus_fields_excludes_and_caps():
    focus = {"note": "synthetic", "areas": [
        {"id": "area", "match": ["风险管理"], "fields": ["chapter"], "exclude": ["信息安全"], "min": "required", "reason": "r"},
        {"id": "calc", "match": ["挣值"], "fields": ["title"], "exclude": ["索赔"], "min": "core", "reason": "r"},
        {"id": "english", "match": ["专业英语"], "max": "watch", "reason": "r"}]}

    def run(title, kind, chapter="范围管理"):
        p = payload()
        p["profile"]["exam_focus"] = focus
        p["profile"]["syllabus_tree"][0]["title"] = chapter
        p["concepts"][0].update(title=title)
        p["concepts"][0]["study_advice"].update(kind=kind, label=LABELS[kind])
        return [f for f in review_generation(**p)["findings"] if f["code"].startswith("LEVEL_")]
    # The title alone does not put a concept in a chapter-matched area.
    assert not run("信息安全风险管理", "basic")
    assert [f["code"] for f in run("识别风险", "basic", "项目风险管理")] == ["LEVEL_BELOW_EXAM_FOCUS"]
    assert not run("识别风险", "basic", "信息安全风险管理")
    assert not run("挣值索赔", "basic")
    # A cap wins over floors, and one finding per concept.
    assert [f["code"] for f in run("专业英语：挣值术语", "core")] == ["LEVEL_ABOVE_EXAM_FOCUS_CAP"]
    assert not run("专业英语：挣值术语", "watch")


def test_mostly_basic_packages_are_sent_back_for_review():
    p = _many(10, lambda i: {"prerequisites": [f"c{i - 1}"]} if i else {"related_concepts": ["c1"]})
    for c in p["concepts"]:
        c["study_advice"] = dict(c["study_advice"], kind="basic", label=LABELS["basic"])
    report = review_generation(**p)
    assert "LEVEL_DISTRIBUTION_SKEWED" in codes(report)
    assert report["levels"]["distribution"] == {"core": 0, "required": 0, "watch": 0, "basic": 10}
    for c in p["concepts"][:4]:
        c["study_advice"] = dict(c["study_advice"], kind="required", label=LABELS["required"])
    for c in p["concepts"][4:7]:
        c["study_advice"] = dict(c["study_advice"], kind="watch", label=LABELS["watch"])
    assert "LEVEL_DISTRIBUTION_SKEWED" not in codes(review_generation(**p))


@pytest.mark.parametrize("name", ["ruankao-xitixiangmu", "ruankao-xitongjicheng"])
def test_profile_focus_avoids_known_false_matches(name):
    from generation_review import _focus_areas, _focus_bounds
    profile = json.loads((Path(__file__).resolve().parents[1] / "profiles" / f"{name}.json").read_text(encoding="utf-8"))

    def floor(title, chapter=""):
        low, cap = _focus_bounds(_focus_areas(profile, {"title": title, "chapter_title": chapter}))
        return (low or {}).get("min"), (cap or {}).get("max")
    for title, chapter in [("数据质量控制", ""), ("软件质量保证", ""), ("劳动合同类型", ""), ("网络安全风险识别", ""),
                           ("REACT框架", ""), ("EXPERT系统", ""), ("工期索赔", ""), ("信息安全风险管理", ""),
                           ("风险管理计划", "信息系统安全风险管理"), ("数据生命周期管理", ""),
                           ("政府采购合同", "法律法规与标准规范"), ("ISO 质量控制标准", "法律法规与标准规范"),
                           ("云平台变更控制", "信息技术发展"), ("物联网安全风险识别", "信息技术发展"),
                           ("系统集成质量保证体系", "信息系统工程")]:
        assert floor(title, chapter) == (None, None), title
    assert floor("风险识别工具", "项目风险管理")[0] == "required"
    assert floor("用挣值偏差同时判断进度与成本", "项目成本管理")[0] == "core"
    assert floor("识别风险", "项目风险管理")[0] == "required"
    assert floor("专业英语：风险管理术语", "专业英语") == (None, "watch")


@pytest.mark.parametrize("name", ["ruankao-xitixiangmu", "ruankao-xitongjicheng"])
def test_profiles_declare_exam_focus_as_general_guidance(name):
    data = json.loads((Path(__file__).resolve().parents[1] / "profiles" / f"{name}.json").read_text(encoding="utf-8"))
    focus = data["exam_focus"]
    assert "不是官方权重" in focus["note"]
    for area in focus["areas"]:
        assert area["match"] and area["reason"] and (area.get("min") in LABELS or area.get("max") in LABELS)
