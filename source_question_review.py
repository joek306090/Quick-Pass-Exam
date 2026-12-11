"""Reconcile an Agent's original-paper census with delivered learning units."""
from __future__ import annotations

import re

SCHEMA = "quick-pass-source-question-review-v1"
CALCULATION_GUIDE = re.compile(r"计算题|计算专题|calculation exercises", re.I)


def _text(s):
    return isinstance(s, str) and bool(s.strip())


def _page_ok(page, source):
    if source.get("page_count") is None:
        return page is None
    return type(page) is int and 1 <= page <= source["page_count"]


def audit_source_questions(review, questions, cases, sources, methods, evidence):
    findings = []
    counts = []

    def fail(code, target, message):
        findings.append(dict(code=code, target=target, message=message))

    if not isinstance(review, dict) or review.get("schema_version") != SCHEMA:
        fail("SOURCE_QUESTION_REVIEW_INVALID", "source_review", "原卷逐题清单版本无效")
        return dict(status="blocked", findings=findings, papers=[])
    banks = {s["id"]: s for s in sources if s["role"] == "question_bank"}
    units = {q["id"]: (q["source_id"], [q.get("source_page")], q.get("original_number"))
             for q in questions}
    for case in cases:
        for sub in case["sub_questions"]:
            number = f'{case["original_number"]}/{sub["original_number"]}'
            units[sub["id"]] = (case["source_id"], sub["source_pages"], number)

    papers = review.get("papers")
    if not isinstance(papers, list):
        fail("SOURCE_PAPERS_INVALID", "papers", "为每份原始题库登记原卷题号、小问和处置")
        papers = []
    seen_banks, seen_units = set(), set()
    for paper in papers:
        sid = paper.get("source_id") if isinstance(paper, dict) else None
        if not _text(sid) or sid not in banks or sid in seen_banks:
            fail("SOURCE_PAPER_INVALID", str(sid), "题库不存在或重复登记")
            continue
        seen_banks.add(sid)
        expected = paper.get("expected_numbers")
        if (not isinstance(expected, list) or not expected or not all(_text(n) for n in expected)
                or len(set(expected)) != len(expected)):
            fail("SOURCE_EXPECTED_NUMBERS_INVALID", sid, "先依据原卷独立列出所有题号；案例细化到案例原编号/小问原编号")
            expected = []
        rows = paper.get("items")
        if not isinstance(rows, list):
            fail("SOURCE_PAPER_ITEMS_INVALID", sid, "题号处置必须是数组")
            rows = []
        numbers = set()
        count = dict(source_id=sid, expected=len(expected), included=0, outside_requested_scope=0, unresolved=0)
        for row in rows:
            number = row.get("number") if isinstance(row, dict) else None
            if not _text(number) or number in numbers:
                fail("SOURCE_QUESTION_NUMBER_INVALID", sid, "题号为空或重复")
                continue
            numbers.add(number)
            target = f"{sid}/{number}"
            decision = row.get("decision")
            if not _page_ok(row.get("page"), banks[sid]):
                fail("SOURCE_QUESTION_PAGE_INVALID", target, "PDF 题号须定位有效物理页；非 PDF 使用原题号定位")
            if decision == "included":
                count["included"] += 1
                qid = row.get("question_id")
                if not _text(qid) or qid not in units or qid in seen_units:
                    fail("SOURCE_QUESTION_LINK_INVALID", target, "须恰好关联一个现有选择题或案例小问")
                    continue
                seen_units.add(qid)
                actual_sid, pages, original = units[qid]
                if actual_sid != sid or (banks[sid].get("page_count") and row.get("page") not in pages):
                    fail("SOURCE_QUESTION_ORIGIN_MISMATCH", target, "关联题的原卷或物理页与清单不符")
                if original and str(original) != number:
                    fail("SOURCE_QUESTION_NUMBER_MISMATCH", target, "原编号与已交付题目的原编号不符")
            elif decision in ("outside_requested_scope", "unresolved"):
                count[decision] += 1
                if "question_id" in row or not _text(row.get("reason")):
                    fail("SOURCE_QUESTION_DISPOSITION_INVALID", target, "未收录题目填写具体原因，并省略 question_id")
                if decision == "unresolved":
                    fail("SOURCE_QUESTION_UNRESOLVED", target, "此题尚待核对或补录；回查原件后重新生成")
                elif not _text(row.get("scope_basis")):
                    fail("SOURCE_QUESTION_SCOPE_MISSING", target, "须写明用户限定的范围；图表未读或缺参考答案请标 unresolved")
            else:
                fail("SOURCE_QUESTION_DECISION_INVALID", target, "处置须为 included、outside_requested_scope 或 unresolved")
        for number in sorted(set(expected) - numbers):
            fail("SOURCE_QUESTION_UNACCOUNTED", f"{sid}/{number}", "原卷题号没有处置")
        for number in sorted(numbers - set(expected)):
            fail("SOURCE_QUESTION_UNEXPECTED", f"{sid}/{number}", "处置题号超出原卷的预期清单")
        counts.append(count)
    for sid in sorted(banks.keys() - seen_banks):
        fail("SOURCE_PAPER_UNREVIEWED", sid, "题库尚未逐卷登记原题编号与处置")
    for qid in sorted(units.keys() - seen_units):
        fail("SOURCE_QUESTION_UNMAPPED", qid, "已交付题目未对应到原卷编号")

    materials = review.get("materials", {})
    if not isinstance(materials, dict):
        fail("METHOD_MATERIAL_REVIEW_INVALID", "materials", "专题资料复核须以 source_id 为键")
        materials = {}
    guides = {s["id"]: s for s in sources if s["role"] == "teaching_material"}
    requested = {sid for sid, s in guides.items() if CALCULATION_GUIDE.search(s["path"])} | materials.keys()
    evidence_sources = {e["id"]: e["source_id"] for e in evidence}
    method_sources = {m["id"]: {evidence_sources.get(e) for e in m.get("evidence_ids", [])} for m in methods}
    for sid in sorted(requested):
        row = materials.get(sid)
        if sid not in guides or not isinstance(row, dict):
            fail("METHOD_MATERIAL_UNREVIEWED", sid, "计算专题教辅需要按实际例题核对可用于本次题目的算法")
            continue
        if (not all(_text(row.get(k)) for k in ("locator", "excerpt", "reason"))
                or not _page_ok(row.get("page"), guides[sid])):
            fail("METHOD_MATERIAL_BASIS_MISSING", sid, "记录原文摘录、定位、复核说明及 PDF 物理页")
        ids = row.get("method_ids")
        if not isinstance(ids, list) or not all(_text(i) for i in ids) or len(set(ids)) != len(ids):
            fail("METHOD_MATERIAL_LINK_INVALID", sid, "method_ids 须为不重复的方法 ID 数组")
            continue
        if row.get("decision") == "supports":
            if not ids or any(sid not in method_sources.get(mid, ()) for mid in ids):
                fail("METHOD_MATERIAL_LINK_INVALID", sid, "每项支持须有现有方法及其指向该教辅的证据")
        elif row.get("decision") != "reference_only" or ids:
            fail("METHOD_MATERIAL_DISPOSITION_INVALID", sid, "仅参考的资料使用 reference_only、空 method_ids，并说明本卷未使用的理由")
        elif any(sid in ss for ss in method_sources.values()):
            fail("METHOD_MATERIAL_LINK_CONFLICT", sid, "此教辅已为方法提供证据，处置与实际引用不符")
    return dict(status="blocked" if findings else "passed", findings=findings, papers=counts)
