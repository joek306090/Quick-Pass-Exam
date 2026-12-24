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
            "syntax": "CPI = EV / AC。先核对状态日，再相除并与一比较。",
            "rules": ["实际成本必须大于零，否则这个比值没有定义。", "指数小于一表示完成同样的工作花费更多，属于超支。",
                      "指数等于一表示成本持平，不能说成节约。", "两个数必须取自同一状态日和同一工作范围。"]},
        "common_mistakes": [{"mistake": "把指数当作完成百分比。"}, {"mistake": "用计划价值代替挣值。"}],
        "best_practices": ["先统一状态日，再比较同一工作范围的挣值和实际成本。"],
        "cornell_note": {"pairs": [{"cue": "挣值保持 80，实际成本从 80 变为 100，效率如何变化？",
                                    "note": "从 1 降至 0.8，同样的工作花费更多，已超支。"},
                                   {"cue": "为什么不能只看实际花费多少？", "note": "少花钱也可能是因为少做了工作。"},
                                   {"cue": "指数恰好为一能算节约吗？", "note": "不能，花费与预算价值相同。"}]},
        "teaching_review": {"kind": "calculation", "transfer_pair": 1,
                            "relation_reason": "这是独立的概念辨析题，题干已经给出挣值和实际成本。",
                            "evidence_reason": "自编练习，题干仅用于解释比值。"}}


def check(c):
    return review_teaching([c], [], [], [])


def test_examples_have_independent_visible_transfer_answers():
    examples = json.loads((ROOT / "examples/teaching-examples.json").read_text())
    r = review_teaching(examples["concepts"], [], [], [])
    assert r["status"] == "passed", r
    assert r["concept_count"] == 6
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


@pytest.mark.parametrize("pointer", [0, 4, True, "1", None, {}])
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


def test_thin_card_needs_a_specific_scope_reason():
    c = card()
    c["core_concept"].pop("syntax")
    c["core_concept"]["rules"] = c["core_concept"]["rules"][:2]
    c["common_mistakes"] = c["common_mistakes"][:1] * 3
    c["cornell_note"]["pairs"] = c["cornell_note"]["pairs"][:1]
    assert set(check(c)["counts"]) == {"RULES_THIN", "FRAMEWORK_MISSING", "MISTAKES_THIN", "SELF_TEST_THIN"}
    c["teaching_review"]["scope_reason"] = "已查教辅第 12 页和唯一关联题，只给出公式，没有分类和例外。"
    r = check(c)
    assert r["status"] == "passed" and r["scope_limited_concepts"] == ["c1"]
    twin = dict(copy.deepcopy(c), id="c2")
    twin["teaching_review"]["relation_reason"] = "另一张独立的卡。"
    assert review_teaching([c, twin], [], [], [])["counts"]["SCOPE_REASON_REUSED"] == 2


def test_numbered_copies_of_one_rule_count_once():
    c = card()
    c["core_concept"]["rules"] = [f"{i}. 计算前要认真核对题目给出的全部条件和数据。" for i in range(1, 5)]
    assert set(check(c)["counts"]) == {"RULES_THIN"}


def test_keyword_rules_are_flagged_even_with_a_scope_reason():
    c = card()
    c["core_concept"]["rules"] = ["高权高利重点管理", "高权低利令其满意", "低权高利随时告知", "低权低利监督"]
    c["teaching_review"]["scope_reason"] = "教辅第 8 页只有一张四格图。"
    assert set(check(c)["counts"]) == {"RULES_FRAGMENTED"}


def test_title_swapped_self_tests_are_flagged():
    cards = []
    for i, title in enumerate(("成本绩效指数", "沟通渠道数", "权力利益方格")):
        c = dict(card(), id=f"c{i}", title=title)
        c["teaching_review"] = dict(c["teaching_review"], relation_reason=f"第 {i} 张卡的独立说明。")
        c["cornell_note"] = {"pairs": [{"cue": f"{title}{q}", "note": f"{title}的回答{n}"} for n, q in
                                       enumerate(("的核心含义是什么？", "的关键要点有哪些？", "的常见易错点是什么？"))]}
        cards.append(c)
    assert review_teaching(cards, [], [], [])["counts"] == {"SELF_TEST_TEMPLATED": 3}
    assert review_teaching(cards[:2], [], [], [])["status"] == "passed"


def test_chapter_opening_is_not_support():
    c = card()
    e = dict(id="e", source_id="book", relation="supports", concept_ids=["c1"], status="input_provided",
             locator={"page": 168, "excerpt": "第 15 小时主要学习项目风险管理的内容。"})
    assert set(review_teaching([c], [], [e], [])["counts"]) == {"SUPPORT_IS_INTRO"}
    e["locator"]["excerpt"] = "本小时知识点会涉及单项选择题和案例分析题。"
    assert set(review_teaching([c], [], [e], [])["counts"]) == {"SUPPORT_IS_INTRO"}
    e["locator"]["excerpt"] = "成本绩效指数等于挣值除以实际成本，本节主要数据来自上表。"
    assert review_teaching([c], [], [e], [])["status"] == "passed"


def test_opening_remarks_do_not_cancel_real_support():
    def codes(*texts):
        rows = [dict(id=f"e{i}", source_id="book", relation="supports", concept_ids=["c1"], status="input_provided",
                     locator={"page": 9 + i, "excerpt": t}) for i, t in enumerate(texts)]
        return set(review_teaching([card()], [], rows, [])["counts"])
    body = "成本绩效指数等于挣值除以实际成本，用来衡量每元开支完成的预算工作量。"
    assert codes("第 9 小时主要学习成本管理。", body) == set()
    assert codes("本节主要介绍成本绩效指数。" + body) == set()
    for text in ("本章将介绍项目风险管理的基本过程。", "通过本章学习，考生应掌握成本管理的内容。", "学完本节后，你将了解挣值分析。"):
        assert codes(text) == {"SUPPORT_IS_INTRO"}


def test_short_complete_rules_pass_and_vague_scope_reasons_do_not():
    c = card()
    c["core_concept"]["rules"] = ["SV 大于 0，表示进度超前。", "CPI 小于 1，表示超支。", "关键活动的总时差为零。", "关键路径可以有多条。"]
    assert check(c)["status"] == "passed"
    c["core_concept"]["rules"] = c["core_concept"]["rules"][:1]
    c["teaching_review"]["scope_reason"] = "略"
    assert set(check(c)["counts"]) == {"RULES_THIN", "SCOPE_REASON_VAGUE"}
    thin = [copy.deepcopy(c) for _ in range(2)]
    for i, t in enumerate(thin):
        t.update(id=f"c{i}")
        t["teaching_review"].update(scope_reason=f"已查教辅第 {i + 3} 页，只有定义，没有其他内容。", relation_reason=f"第 {i} 张。")
    assert review_teaching(thin, [], [], [])["counts"]["SCOPE_REASON_REUSED"] == 2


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
        c["common_mistakes"] += list(mistakes)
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
    for name in ("误差", "说明书", "将来值", "漏斗图", "漏洞扫描", "误用检测", "混淆矩阵", "说服式领导", "漏检率",
                 "Estimate at Completion (EAC)", "Project Management Office (PMO)"):
        assert codes(dict(good, vs=name)) == set()
    for wrong in ("误把总时差当自由时差", "将进度偏差当成本偏差", "漏算项目经理", "说成规避", "KPI 就是工作绩效数据", "CPI 越小越好"):
        assert codes(dict(good, vs=wrong)) == {"COMPARISON_IS_MISTAKE"}
    assert codes(dict(good, vs="")) == {"COMPARISON_SUBJECT_MISSING"}


def graph_codes(kind, nodes, relations, **changes):
    c = card()
    c.update(visualization={"type": kind, "nodes": nodes, "relations": relations}, **changes)
    return {code for code in check(c)["counts"] if code.startswith("GRAPH_")}


def test_graphs_that_repeat_the_text_are_flagged():
    rules = card()["core_concept"]["rules"]
    title = card()["title"]
    # The pattern an expansion script produces: rules hung under the title, one loose summary.
    assert graph_codes("flow", [title, "观察每元开支", *rules[:3]], [f"{title} → {r}" for r in rules[:3]]) == {
        "GRAPH_COPIED_RULES", "GRAPH_LIST_ONLY", "GRAPH_BROKEN"}
    for same in ("按付款方式", "合同"):
        assert graph_codes("hierarchy", ["合同", "总价", "工料"], [f"合同 → 总价：{same}", f"合同 → 工料：{same}"]) == {"GRAPH_LIST_ONLY"}
    assert "GRAPH_COPIED_RULES" in graph_codes("hierarchy", ["指数", "甲", "乙"], [f"指数 → 甲：{rules[0]}", f"指数 → 乙：{rules[1]}"])
    assert "GRAPH_COPIED_RULES" in graph_codes("hierarchy", ["指数", "规则1 " + rules[1], "规则2 " + rules[2]],
                                               [f"指数 → 规则1 {rules[1]}：甲", f"指数 → 规则2 {rules[2]}：乙"])
    assert graph_codes("flow", [], ["甲 → 乙"]) == graph_codes("flow", ["甲"], ["甲 → 甲"]) == {"GRAPH_BROKEN"}
    four = [f"权力{a}·利益{b}" for a in "高低" for b in "高低"]
    assert graph_codes("quadrant", four, []) == graph_codes("quadrant", four, ["高权力高利益 → 重点管理"]) == {"GRAPH_QUADRANT_INVALID"}
    assert graph_codes("flow", ["甲", "乙"], ["甲 → 丙"]) == {"GRAPH_BROKEN"}
    assert graph_codes("comparison", ["甲", "乙"], []) == {"GRAPH_BROKEN"}
    assert graph_codes("quadrant", ["高权力", "低权力"], []) == {"GRAPH_QUADRANT_INVALID"}
    assert "GRAPH_NODE_LONG" in graph_codes("flow", ["甲", "这是一整句把条件和结论以及原因全部都写进同一个方框里面的很长的说明文字"], ["甲 → 乙"])


def test_graphs_that_show_relations_pass():
    # Parts of a whole and parallel steps have no condition, and none may be invented.
    assert graph_codes("hierarchy", ["项目预算", "成本基准", "管理储备"], ["项目预算 → 成本基准", "项目预算 → 管理储备"]) == set()
    assert graph_codes("flow", ["Perform Integrated Change Control", "Control Quality"],
                       ["Control Quality → Perform Integrated Change Control: change request"]) == set()
    assert graph_codes("flow", [" 甲 ", "乙", "乙"], ["甲 → 乙：条件"]) == set()
    assert graph_codes("hierarchy", ["合同", "总价", "工料"], ["合同 → 总价：范围明确", "合同 → 工料：范围不清"]) == set()
    assert graph_codes("hierarchy", ["三要素", "保密：防未授权知悉", "完整：防不当修改"],
                       ["三要素 → 保密：防未授权知悉", "三要素 → 完整：防不当修改"]) == set()
    assert graph_codes("flow", ["EV", "AC", "CPI = EV / AC"], ["EV → CPI = EV / AC", "AC → CPI = EV / AC"]) == set()
    assert graph_codes("flow", ["提交", "审批", "实施"], ["提交 -> 审批", "审批 -> 实施：批准"]) == set()
    four = [f"权力{a}·利益{b}" for a in "高低" for b in "高低"]
    assert graph_codes("quadrant", four, [f"{n} → 策略" for n in four]) == set()
    assert graph_codes("none", [], []) == set()
    assert check({**card(), "visualization": None})["status"] == "passed"


def test_every_teaching_example_has_a_graph_worth_copying():
    for c in json.loads((ROOT / "examples/teaching-examples.json").read_text())["concepts"]:
        assert len(c["visualization"]["nodes"]) >= 4, c["id"]
