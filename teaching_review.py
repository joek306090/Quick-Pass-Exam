"""Review observable teaching defects. Never infer facts, answers, or semantic support."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import re
import unicodedata
from pathlib import Path

from answer_review import review_answers
from figure_crop import text_findings


def _text(value):
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", value).strip().lower()
    # Keep arithmetic signs, decimal points and inequalities distinct.
    return re.sub(r"[\s。；;:：、，,!?！？]+", "", value)


def _strings(items):
    return [s for x in items if (s := _text(x))] if isinstance(items, list) else []


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _substantive(value):
    return _text(value) not in {"", "待定", "暂无", "待补充", "无", "无关", "todo", "不适用", "独立", "已审核"}


# "把 WBS 当成…" describes an error, not a second concept to compare with.
# Names such as 误差, 将来值, 漏斗图 and 说明书 must stay valid.
_STATEMENT = re.compile(r"^(?:把|将(?!来)|认为|以为|误(?!差|码|报)|混淆|颠倒|忘记|漏(?!斗|洞|报)|说(?!明)|直接选)|[。！？]$")


def _comparison_problem(item, mistakes):
    """Why an entry cannot teach a contrast, or None. Judges structure only."""
    if not isinstance(item, dict) or not _substantive(item.get("vs")):
        return "COMPARISON_SUBJECT_MISSING"
    vs = item["vs"].strip()
    if _text(vs) in mistakes or len(vs) > 24 or _STATEMENT.search(vs):
        return "COMPARISON_IS_MISTAKE"
    rows = item.get("dimensions")
    usable = {_text(r["dimension"]) for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)
              and all(_substantive(r.get(k)) for k in ("dimension", "current", "compared"))
              and _text(r["current"]) != _text(r["compared"])}
    return None if len(usable) >= 2 else "COMPARISON_DIMENSIONS_MISSING"


COMPARISON_REPAIR = {
    "COMPARISON_SUBJECT_MISSING": "vs 填写另一个概念的名称。没有值得对比的概念时删去该项，并在审校中说明不适用。",
    "COMPARISON_IS_MISTAKE": "vs 写成了错误说法。易错内容放 common_mistakes；概念对比须填写另一个概念的名称，确无对比对象则删去该项。",
    "COMPARISON_DIMENSIONS_MISSING": "补至少两个对比维度，分别写清当前概念和对比概念，两列内容不能相同。依据不足时删去该项，不要凑数。",
}


# A short card is legitimate when the material is short, so these can be waived per card.
DEPTH_REPAIR = {
    "RULES_THIN": "规则不足 4 条。回到教辅对应小节，补齐适用条件、例外、判断线索和相邻过程的边界。",
    "RULES_FRAGMENTED": "规则多为关键词短语。每条写成完整的判断：什么条件下、得出什么结论、为什么或有何例外。",
    "FRAMEWORK_MISSING": "缺少判断框架。在 syntax 写判断步骤或公式及变量，或在 type_comparison 逐类写判据。",
    "MISTAKES_THIN": "易错点不足 2 条。从关联题的干扰项和相近概念中整理不同的误判，逐条说明错因与纠正。",
    "SELF_TEST_THIN": "自测不足 3 组。分别覆盖理解、应用判断和换条件，不要改写同一个问题。",
}


def _depth_problems(card, core, rules, pairs):
    """Observable thinness. Counts cannot show that the content is right."""
    # Rules that differ only in a list number are one rule.
    distinct = {re.sub(r"^[(（]?[0-9一二三四五六七八九十]+[)）.]|[0-9]+$", "", r) for r in rules}
    lengths = sorted(map(len, distinct))
    mistakes = {_text(m.get("mistake") if isinstance(m, dict) else m) for m in card.get("common_mistakes") or []}
    cues = {_text(_mapping(p).get("cue")) for p in pairs}
    framework = core.get("syntax") or core.get("type_comparison")
    if len(lengths) < 4:
        yield "RULES_THIN"
    if lengths and lengths[len(lengths) // 2] < 16:
        yield "RULES_FRAGMENTED"
    if not framework or (isinstance(framework, str) and not _substantive(framework)):
        yield "FRAMEWORK_MISSING"
    if len(mistakes - {""}) < 2:
        yield "MISTAKES_THIN"
    if len(cues - {""}) < 3:
        yield "SELF_TEST_THIN"


def _cue_skeletons(card):
    """Cues with the card title removed, so title-swapped templates compare equal."""
    title = _text(card.get("title"))
    pairs = _mapping(card.get("cornell_note")).get("pairs")
    cues = {_text(_mapping(p).get("cue")) for p in (pairs if isinstance(pairs, list) else [])}
    return {c.replace(title, "") if title else c for c in cues} - {""}


# A chapter's opening remarks name its topic without explaining any concept in it.
_INTRO = re.compile(r"(?:章|节|小时|单元|课)主要(?:学习|介绍|讲解|讲述)|本(?:章|节|小时|单元|课)知识点会涉及")


def _is_intro(excerpt):
    return bool(_INTRO.search(excerpt))


def _evidence_index(evidence):
    excerpts = defaultdict(set)
    supports = defaultdict(set)
    for row in evidence:
        loc = _mapping(row.get("locator"))
        excerpt = _text(loc.get("excerpt"))
        for cid in row.get("concept_ids", []):
            relation = _mapping(row.get("relations")).get(cid, row.get("relation"))
            if (relation != "supports" or not excerpt or loc.get("page_kind") in ("toc", "unknown")
                    or row.get("status") == "unverified" or _is_intro(excerpt)):
                continue
            key = (row.get("source_id"), loc.get("page"), excerpt)
            excerpts[key].add(cid)
            supports[cid].add(key)
    return supports, excerpts


def review_teaching(concepts, questions, evidence, methods, *, case_findings=(), cases=(), stem_findings=()):
    """Report issues without mutating the supplied records or filling missing text."""
    findings = review_answers(questions) + text_findings([*questions, *cases]) + list(stem_findings)
    for question in questions:
        explanation = question.get("explanation") or _mapping(question.get("generated_analysis")).get("explanation")
        text = _text(re.sub(r"^【[^】]*】", "", explanation.strip())) if isinstance(explanation, str) else ""
        if not _substantive(text) or re.fullmatch(r"(?:故选|选|正确答案为?|答案是?)?[a-e]{1,5}", text):
            findings.append(dict(code="EXPLANATION_MISSING", id=question["id"], severity="review",
                                 repair="补充解题依据和判断过程，区分原文与推导。材料不足时标记待核。"))
    for row in case_findings:
        if row.get("code", "").startswith("METHOD_") and row["code"].endswith("_DROPPED"):
            findings.append(dict(code="PLAYBACK_DROPPED", id=row["id"], severity="review",
                                 repair="图解或步骤在校验中降级。对照案例报告与原始课件修复后再交付。"))
    concepts_by_id = {c["id"]: c for c in concepts}
    reasons = Counter(_text(_mapping(c.get("teaching_review")).get("relation_reason")) for c in concepts)
    intro_only = {cid for row in evidence for cid in row.get("concept_ids", [])
                  if _is_intro(_text(_mapping(row.get("locator")).get("excerpt")))
                  and _mapping(row.get("relations")).get(cid, row.get("relation")) == "supports"}
    scopes = Counter(_text(_mapping(c.get("teaching_review")).get("scope_reason")) for c in concepts)
    skeletons = Counter(s for c in concepts for s in _cue_skeletons(c))
    scope_limited = []
    supports, excerpts = _evidence_index(evidence)
    calculations = set()
    for method in methods:
        if method.get("type") != "calculation":
            continue
        calculations.update(method.get("concept_ids", []))
        if not method.get("qp_steps"):
            findings.append(dict(code="MISSING_PLAYBACK", id=method["id"], severity="review",
                                 repair="复查计算方法的可播放步骤、依据或无法演示的原因。"))

    for card in concepts:
        cid = card["id"]
        def flag(code, repair):
            findings.append(dict(code=code, id=cid, severity="review", repair=repair))

        core = _mapping(card.get("core_concept"))
        definition, principle = _text(core.get("definition")), _text(core.get("principle"))
        rules = _strings(core.get("rules"))
        practices = _strings(card.get("best_practices"))
        comparisons = core.get("comparisons")
        wrong = {_text(m.get("mistake") if isinstance(m, dict) else m) for m in card.get("common_mistakes") or []} - {""}
        for code in sorted({p for item in (comparisons if isinstance(comparisons, list) else [])
                            if (p := _comparison_problem(item, wrong))}):
            flag(code, COMPARISON_REPAIR[code])
        note = _mapping(card.get("cornell_note"))
        pairs = note.get("pairs")
        pairs = pairs if isinstance(pairs, list) else []
        answers = [_text(_mapping(p).get("note")) for p in pairs]
        review = _mapping(card.get("teaching_review"))
        kind = review.get("kind")
        if kind not in ("calculation", "concept", "fact"):
            flag("TEACHING_REVIEW_MISSING", "逐卡说明教学类型、变式问答的位置及与其他考点的关系。")
        is_fact = kind == "fact" and cid not in calculations
        if kind == "fact" and not is_fact:
            flag("CALCULATION_AS_FACT", "计算方法关联的考点应解释推导和适用条件，不能按纯记忆卡豁免。")
        if is_fact and not _substantive(review.get("reason")):
            flag("FACT_REASON_MISSING", "说明为何这是可独立记忆的单一事实。")

        if not definition:
            flag("DEFINITION_MISSING", "用一句准确的话界定当前概念。")
        if definition and definition in answers:
            flag("DEFINITION_AS_ANSWER", "自测答案复用了定义，改用判断、解释或应用题。")
        if practices and rules and all(item in rules for item in practices):
            flag("PRACTICE_COPIED_RULES", "实践栏照搬规则，请写具体情境下怎么做，确实无适用场景则说明省略理由。")
        bare = re.sub(r"^(掌握要点|关键要点|要点|原理)", "", principle)
        if principle and (principle == definition or bare in rules or
                          (rules and bare in ("".join(rules), "".join(rules[:3])))):
            flag("PRINCIPLE_COPIED", "原理复述已有结论，补充原因、成立条件或推导。")
        elif not is_fact and not _substantive(bare):
            flag("PRINCIPLE_MISSING", "说明为什么成立，计算题从数量关系推导公式。")

        if not is_fact:
            thin = list(_depth_problems(card, core, rules, pairs))
            scope = review.get("scope_reason")
            if thin and _substantive(scope):
                if scopes[_text(scope)] > 1:
                    flag("SCOPE_REASON_REUSED", "多张卡共用同一段精简理由。逐卡写明查过哪些材料、缺什么内容。")
                else:
                    scope_limited.append(cid)
                    # Missing material excuses missing points, never keyword fragments.
                    thin = [code for code in thin if code == "RULES_FRAGMENTED"]
            for code in thin:
                flag(code, DEPTH_REPAIR[code])
            if sum(skeletons[s] >= 3 for s in _cue_skeletons(card)) >= 2:
                flag("SELF_TEST_TEMPLATED", "多张卡只替换标题、重复同一套提问。按本卡的判断难点重新设计问题。")

            number = review.get("transfer_pair")
            if type(number) is not int or not 1 <= number <= len(pairs):
                flag("TRANSFER_MISSING", "用从 1 起的 transfer_pair 指出一条实际可见的变式问答。")
            else:
                i = number - 1
                cue, answer = _text(_mapping(pairs[i]).get("cue")), answers[i]
                repeated = {cue, definition, principle, _text(card.get("one_liner")),
                            *rules, *answers[:i], *answers[i + 1:]}
                if not _substantive(cue) or not _substantive(answer) or answer in repeated:
                    flag("TRANSFER_REPEATED", "变式题需有独立的提问与解答，解释条件变化如何影响结论。")

        relations = _mapping(card.get("learning_relations"))
        for key in ("prerequisites", "related_concepts", "next_concepts"):
            targets = relations.get(key, [])
            if not isinstance(targets, list) or any(
                    not isinstance(t, str) or t == cid or t not in concepts_by_id for t in targets):
                flag("INVALID_TEACHING_LINK", "检查学习关系指向的考点是否存在，移除自环与悬空引用。")
                break
        reason = review.get("relation_reason")
        if not is_fact and not _substantive(reason):
            flag("RELATION_REASON_MISSING", "解释实际的学习联系。若考点独立，请说明理由，不按章节顺序造边。")

        elif not is_fact and reasons[_text(reason)] > 1:
            flag("RELATION_REASON_REUSED", "不同考点复用了同一段学习关系理由，请逐卡核对学习顺序和依赖。")

        if cid in intro_only:
            flag("SUPPORT_IS_INTRO", "把章节开场白当成了直接依据。打开讲解本考点的正文页，重新摘录并据此补写内容。")
        if supports[cid] and all(len(excerpts[k]) > 1 for k in supports[cid]):
            if not _substantive(review.get("evidence_reason")):
                flag("SHARED_EXCERPT_ONLY", "全部直接证据均与其他考点共用，核对具体段落并说明支持本考点的内容。")
        elif not supports[cid] and not _substantive(review.get("evidence_reason")):
            flag("SUPPORT_SCOPE_MISSING", "缺少直接支持的教辅段落，说明题源能支持什么、哪些内容仍待核实。")

    counts = Counter(f["code"] for f in findings)
    status = "blocked" if any(f["severity"] == "error" for f in findings) else (
        "review_required" if findings else "passed")
    return dict(contract="quick-pass-teaching-review-v1", status=status,
                semantic_verification="not_performed", concept_count=len(concepts),
                question_count=len(questions), method_count=len(methods),
                scope_limited_concepts=scope_limited,
                counts=dict(sorted(counts.items())), findings=findings)


def review_package(package: Path):
    """Recompute from the package data, including packages predating this report."""
    def rows(name):
        p = package / "data" / (name + ".json")
        if p.is_symlink() or not p.resolve().is_relative_to(package.resolve()):
            raise ValueError("教学数据路径越界")
        if name == "teaching-evidence" and not p.exists():
            return []
        items = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(items, list) or any(not isinstance(v, dict) for v in items):
            raise ValueError("无效教学数据 " + name)
        return items
    manifest = package / "manifest.json"
    if manifest.is_symlink():
        raise ValueError("无效学习包清单")
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    return review_teaching(rows("concepts"), rows("questions"), rows("teaching-evidence"), rows("methods"),
                           case_findings=_mapping(meta.get("case_quality")).get("findings", []),
                           cases=rows("cases"))
