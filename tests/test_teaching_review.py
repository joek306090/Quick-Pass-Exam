"""Content and replay checks at the actual generation and verification boundaries."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from generator import ContractError, generate_package
from teaching_review import review_package, review_teaching
from test_package_audit import inputs


def card():
    return {
        "id": "c1", "title": "成本绩效指数", "one_liner": "观察每元开支换回的预算工作量。",
        "core_concept": {
            "definition": "CPI 等于挣值除以实际成本。",
            "principle": "把同一时点完成工作的预算价值与实际支出相除，才可比较不同规模的工作。",
            "rules": ["实际成本必须大于零", "指数小于一表示超支"]},
        "best_practices": ["先统一状态日，再比较同一工作范围的挣值和实际成本。"],
        "cornell_note": {"pairs": [{"cue": "挣值保持 80，实际成本从 80 变为 100，效率如何变化？",
                                    "note": "从 1 降至 0.8，同样的工作花费更多，已超支。"}]},
        "teaching_review": {"kind": "calculation", "transfer_pair": 1,
                            "relation_reason": "这是独立的概念辨析题，题干已经给出挣值和实际成本。",
                            "evidence_reason": "自编练习，题干仅用于解释比值。"}}


def check(c):
    return review_teaching([c], [], [], [])


def test_examples_have_independent_visible_transfer_answers():
    examples = json.loads((ROOT / "examples/teaching-examples.json").read_text())
    r = review_teaching(examples["concepts"], [], [], [])
    assert r["status"] == "passed", r
    assert r["concept_count"] == 5
    assert r["semantic_verification"] == "not_performed"


def test_detect_repacked_fields_without_altering_input():
    c = card()
    assert check(c)["status"] == "passed"
    core = c["core_concept"]
    core["principle"] = "掌握要点：" + "；".join(core["rules"]) + "。"
    c["best_practices"] = core["rules"][:1]
    c["cornell_note"]["pairs"][0]["note"] = " CPI 等于挣值除以实际成本 "
    before = copy.deepcopy(c)
    result = check(c)
    assert result["status"] == "review_required"
    assert set(result["counts"]) == {"PRACTICE_COPIED_RULES", "DEFINITION_AS_ANSWER",
                                     "TRANSFER_REPEATED", "PRINCIPLE_COPIED"}
    assert all(x["id"] == "c1" and x["repair"] for x in result["findings"])
    assert c == before


@pytest.mark.parametrize("pointer", [0, 2, True, "1", None, {}])
def test_bad_transfer_pair_pointer(pointer):
    c = card()
    c["teaching_review"]["transfer_pair"] = pointer
    assert "TRANSFER_MISSING" in check(c)["counts"]


def test_fact_exception_and_unresolved_links():
    c = card()
    c["teaching_review"] = dict(kind="fact", reason="本题只要求记忆单一缩写的含义。",
                                evidence_reason="来自合成题题干。")
    c["core_concept"].pop("principle")
    assert check(c)["status"] == "passed"
    c["learning_relations"] = dict(prerequisites=["missing"])
    assert "INVALID_TEACHING_LINK" in check(c)["counts"]
    r = review_teaching([c], [], [], [dict(type="calculation", id="m", concept_ids=["c1"])])
    assert {"MISSING_PLAYBACK", "CALCULATION_AS_FACT", "TRANSFER_MISSING"} <= r["counts"].keys()


def test_shared_excerpt_and_per_concept_support():
    a = card()
    a["teaching_review"].pop("evidence_reason")
    b = dict(copy.deepcopy(a), id="c2")
    b["teaching_review"]["relation_reason"] = "本卡涉及进度指标，先区分成本指标。"
    e = dict(id="e", source_id="book", relation="supports", concept_ids=["c1","c2"],
             relations={"c1": "supports", "c2": "supports"}, status="input_provided",
             locator={"page": 2, "excerpt": "本节讨论项目管理。"})
    assert review_teaching([a,b], [], [e], [])["counts"]["SHARED_EXCERPT_ONLY"] == 2
    e["relations"]["c2"] = "related"
    assert review_teaching([a,b], [], [e], [])["counts"] == {"SUPPORT_SCOPE_MISSING": 1}
    e["locator"]["page_kind"] = "toc"
    assert review_teaching([a,b], [], [e], [])["counts"] == {"SUPPORT_SCOPE_MISSING": 2}


def make(tmp_path):
    path, original, inventory = inputs(tmp_path)
    raw = json.loads(path.read_text())
    raw["concepts"][0].update(card())
    raw["questions"][0]["explanation"] = "CPI 的分母是实际成本，分子是已完成工作的预算价值，衡量成本效率。"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    return path, dict(profile_name="ruankao-xitixiangmu", agent_content=True,
                      source_root=original, source_inventory=inventory)


def test_review_and_recheck_including_preservation(tmp_path):
    path, kw = make(tmp_path)
    first = generate_package(path, tmp_path/"one", require_teaching=True, **kw)
    raw = json.loads(path.read_text())
    raw["concepts"][0]["core_concept"]["principle"] += "实际成本为零时不计算这个比值。"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    out = generate_package(path, tmp_path/"two", preserve_playback_from=first, require_teaching=True, **kw)
    meta = json.loads((out/"manifest.json").read_text())
    assert meta["skill_version"] == "1.0.0-beta.9"
    assert meta["generation_scope"] == "preserve_playback"
    assert meta["baseline_manifest_sha256"] == hashlib.sha256((first/"manifest.json").read_bytes()).hexdigest()
    assert meta["playback_status"] == meta["teaching_status"] == "passed"
    assert meta["semantic_verification"] == "not_performed"
    assert "teaching_review" not in (out/"web/index.html").read_text()
    assert json.loads((out/"reports/teaching-review.json").read_text()) == review_package(out)
    r = subprocess.run([sys.executable, str(ROOT/"scripts/verify-package.py"), str(out),
                        "--require-teaching", "--preserve-playback-from", str(first)],
                       capture_output=True, text=True)
    data = json.loads(r.stdout)
    assert r.returncode == 0 and data["teaching_review"]["status"] == "passed", data
    assert data["playback"]["status"] == "passed"


def test_strict_rejects_legacy_draft_and_preserves_old_read_mode(tmp_path):
    p, original, inventory = inputs(tmp_path)
    kw = dict(profile_name="ruankao-xitixiangmu", agent_content=True,
              source_root=original, source_inventory=inventory)
    out = generate_package(p, tmp_path/"draft", **kw)
    assert json.loads((out/"manifest.json").read_text())["teaching_status"] == "review_required"
    with pytest.raises(ContractError, match="教学质量门"):
        generate_package(p, tmp_path/"strict", require_teaching=True, **kw)
    assert not (tmp_path/"strict").exists()
    assert "TEACHING_REVIEW_MISSING" in json.loads(
        (tmp_path/"strict.failed-quality.json").read_text())["teaching_review"]["counts"]
    r = subprocess.run([sys.executable, str(ROOT/"scripts/verify-package.py"), str(out),
                        "--require-teaching"], capture_output=True, text=True)
    assert r.returncode == 2 and json.loads(r.stdout)["status"] == "blocked"


def test_no_publish_on_wrong_answer_even_in_compatibility_mode(tmp_path):
    p, kw = make(tmp_path)
    raw = json.loads(p.read_text())
    raw["questions"][0]["options"].append(dict(label="B",text="进度偏差",is_correct=False))
    raw["questions"][0]["explanation"] = "故选B。"
    p.write_text(json.dumps(raw))
    with pytest.raises(ContractError, match="教学质量门"):
        generate_package(p, tmp_path/"out", **kw)
    report = json.loads((tmp_path/"out.failed-quality.json").read_text())["teaching_review"]
    assert report["counts"]["ANSWER_EXPLANATION_CONFLICT"] == 1
    assert not (tmp_path/"out").exists()


def test_missing_baseline_fails_closed(tmp_path):
    path, kw = make(tmp_path)
    with pytest.raises(ContractError, match="播放数据质量门"):
        generate_package(path, tmp_path/"out", preserve_playback_from=tmp_path/"no-such-package", **kw)
    assert not (tmp_path/"out").exists()
    assert json.loads((tmp_path/"out.failed-quality.json").read_text())["playback"]["status"] == "blocked"

def test_no_blanket_relationship_rationale_or_answer_only_explanations():
    c = card()
    r = review_teaching([c, dict(c, id="c2")], [dict(id="q1", explanation="【推断】故选 A。")], [], [],
                        case_findings=[dict(id="m1", code="METHOD_QP_VISUAL_DROPPED")])
    assert r["counts"] == dict(RELATION_REASON_REUSED=2, EXPLANATION_MISSING=1, PLAYBACK_DROPPED=1)
    r = review_teaching([], [dict(id="q2", generated_analysis={"explanation":"依据题意，采用实际成本作分母。"})], [], [])
    assert r["status"] == "passed"


def test_comparisons_name_another_concept_and_contrast_it():
    good = {"vs": "成本偏差", "difference": "一个看比值，一个看差额",
            "dimensions": [{"dimension": "算法", "current": "EV÷AC", "compared": "EV−AC"},
                           {"dimension": "单位", "current": "无量纲", "compared": "金额"}]}
    def codes(*items, mistakes=()):
        c = card()
        c["core_concept"]["comparisons"] = list(items)
        c["common_mistakes"] = list(mistakes)
        before = copy.deepcopy(c)
        result = check(c)
        assert c == before
        assert all(f["repair"] for f in result["findings"])
        return set(result["counts"])
    assert codes(good) == set()
    assert codes({"vs": "把 KPI 当工作绩效数据", "difference": "KPI 属于信息"}) == {"COMPARISON_IS_MISTAKE"}
    # A copied mistake is found even when its wording resembles a name.
    assert codes(dict(good, vs="直接平均"), mistakes=[{"mistake": "直接平均", "correct": "按概率加权"}]) == {"COMPARISON_IS_MISTAKE"}
    assert codes({"vs": "总时差", "difference": "关注项目完工"}) == {"COMPARISON_DIMENSIONS_MISSING"}
    same = [dict(r, compared=r["current"]) for r in good["dimensions"]]
    assert codes(dict(good, dimensions=same)) == {"COMPARISON_DIMENSIONS_MISSING"}
    assert codes(dict(good, dimensions=good["dimensions"][:1] * 2)) == {"COMPARISON_DIMENSIONS_MISSING"}
    assert codes(dict(good, vs="")) == {"COMPARISON_SUBJECT_MISSING"}
