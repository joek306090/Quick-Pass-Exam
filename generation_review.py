"""Deterministic completeness review of Agent declarations, not semantic proof."""
from __future__ import annotations
import re
from collections import defaultdict
from typing import Any

LABELS = {"core": "核心必背", "required": "必背", "watch": "留意", "basic": "了解"}
RANK = {"core": 0, "required": 1, "watch": 2, "basic": 3}


def _focus_areas(profile, concept):
    """Exam-focus areas (profile.exam_focus) that the concept belongs to.

    Each area says where to look (``fields``: title and/or chapter, default both) and which
    words rule a match out (``exclude``), so 信息安全风险管理 is not read as 风险管理.
    """
    focus = profile.get("exam_focus") if isinstance(profile.get("exam_focus"), dict) else {}
    texts = {"title": str(concept.get("title") or ""),
             "chapter": " ".join(str(concept.get(k) or "") for k in ("chapter_title", "chapter"))}
    found = []
    for a in focus.get("areas") or []:
        if not isinstance(a, dict) or not isinstance(a.get("id"), str):
            continue
        fields = [f for f in a.get("fields") or ["title", "chapter"] if f in texts]
        text = " ".join(texts[f] for f in fields)
        if any(isinstance(x, str) and x and x in text for x in a.get("exclude") or []):
            continue
        # ``within``: the concept's chapter must also name one of these (e.g. a project-management area).
        within = [w for w in a.get("within") or [] if isinstance(w, str) and w]
        if within and not any(w in texts["chapter"] for w in within):
            continue
        if any(isinstance(m, str) and m and m in text for m in a.get("match") or []):
            found.append(a)
    return found


def _focus_bounds(areas):
    """(floor, cap) for a concept: a cap wins over every floor, and only the strictest of each counts."""
    caps = [a for a in areas if a.get("max") in RANK]
    if caps:
        return None, max(caps, key=lambda a: RANK[a["max"]])
    floors = [a for a in areas if a.get("min") in RANK]
    return (min(floors, key=lambda a: RANK[a["min"]]) if floors else None), None
RELATIONS = ("prerequisites", "next_concepts", "related_concepts")


def _check_evidence(sources, evidence, input_dir, flag):
    from pdf_backend import PdfDocument

    pages = defaultdict(set)
    toc_pages = set()
    for e in evidence:
        if e["locator"].get("page"):
            pages[e["source_id"]].add(e["locator"]["page"])
            if e["locator"].get("page_kind") == "toc":
                toc_pages.add((e["source_id"], e["locator"]["page"]))
    texts = {}
    for source in sources:
        sid = source["id"]
        if sid in pages:
            with PdfDocument(input_dir / source["path"]) as pdf:
                for page in pages[sid]:
                    texts[sid, page] = pdf.page_text(page - 1)

    checks = []
    for e in evidence:
        loc = e["locator"]
        page = loc.get("page")
        text = texts.get((e["source_id"], page), "")
        compact = "".join(text.split())
        # ponytail: headings/leaders catch common TOCs; scanned pages need visual review.
        if ((e["source_id"], page) in toc_pages or loc.get("page_kind") == "toc"
                or re.search(r"(?im)^\s*(目\s*录|(?:table of )?contents)\s*$", text)
                or len(re.findall(r"[.·…]{3,}\s*\d+", text)) >= 3):
            result = "toc"
        elif loc.get("page_kind") == "unknown":
            result = "unknown_page_kind"
        elif not page:
            result = "non_pdf"
        elif not compact:
            result = "no_text"
        elif "".join(loc["excerpt"].split()) not in compact:
            result = "excerpt_not_found"
        else:
            result = "matched"
        pairs = {}
        for cid in e["concept_ids"]:
            declared = e.get("relations", {}).get(cid, e["relation"])
            reasons = []
            if result not in ("matched", "non_pdf"):
                reasons.append(result)
            if declared == "supports":
                if e["status"] != "input_provided":
                    reasons.append("unverified")
                if len(e["concept_ids"]) > 1 and "relations" not in e:
                    reasons.append("missing_pair_relation")
            pairs[cid] = "related" if declared == "supports" and reasons else declared
            checks.append(dict(evidence_id=e["id"], concept_id=cid, page=page, text_check=result,
                               declared=declared, relation=pairs[cid], reasons=reasons))
            if reasons:
                flag("teaching", "EVIDENCE_REVIEW_REQUIRED", e["id"],
                     f"{cid}：{', '.join(reasons)}；核对物理页正文与完整摘录，逐考点确认支撑范围。")
        e["relations"] = pairs
        # Legacy readers must never project a stronger relation onto another concept.
        e["relation"] = next(iter(pairs.values())) if len(set(pairs.values())) == 1 else "related"
    return checks


def review_generation(questions, concepts, cases, methods, sources, evidence, profile,
                      inventory=None, *, input_dir=None):
    findings = []

    def flag(section, code, item, repair):
        findings.append({"section": section, "code": code, "id": item,
                         "severity": "warning", "repair": repair})

    checks = _check_evidence(sources, evidence, input_dir, flag) if input_dir is not None else []
    # Do not promote textbook domains or Agent chapter guesses to syllabus authority.
    nodes = {}
    ancestors = {}
    cross_topics = []

    def walk(rows, path=()):
        if not isinstance(rows, list):
            return
        for row in rows:
            if isinstance(row, dict):
                if isinstance(row.get("id"), str) and row.get("title"):
                    if row["id"] in nodes:
                        flag("chapters", "SYLLABUS_NODE_DUPLICATE", row["id"], "为各分卷考纲节点提供唯一 ID；重新核对章节引用。")
                    nodes[row["id"]] = row["title"]
                    ancestors[row["id"]] = path
                walk(row.get("children"), path + (row.get("id"),))

    walk(profile.get("syllabus_tree"))
    if not concepts:
        for section in ("chapters", "levels", "graph"):
            flag(section, "CONCEPTS_EMPTY", "package", "无考点可验收；先核实是否漏生成，不能把空考点集当作章节/等级/图谱通过。")
    if concepts and (not nodes or not profile.get("syllabus_authority")):
        flag("chapters", "SYLLABUS_AUTHORITY_MISSING", "profile",
             "不要新建 profile 或改科目 ID；将已核验的 syllabus_authority 和 syllabus_tree 写入独立考纲 JSON，"
             "profile 填原基础科目 ID，打包时传 --syllabus <file>（见 references/generation-quality.md）；不可用领域列表代替考纲。")
    concept_ids = {c["id"] for c in concepts}
    evidence_by_id = {e["id"]: e for e in evidence}
    question_ids = {q["id"] for q in questions} | {
        q["id"] for c in cases for q in c["sub_questions"]}
    edges = set()
    isolated = []
    levels = {}
    # Papers the package's questions really come from; a declared paper_count cannot exceed this.
    papers = {str(q.get("source_paper")).strip() for q in list(questions or []) + list(cases or [])
              if isinstance(q, dict) and str(q.get("source_paper") or "").strip()}
    for c in concepts:
        cid = c["id"]
        chapter = c.get("chapter")
        if not isinstance(chapter, str) or not chapter.strip() or chapter not in nodes:
            flag("chapters", "CONCEPT_CHAPTER_UNMATCHED", cid,
                 "chapter 填权威 syllabus_tree 节点 ID；无法对应时保留缺口，不得猜章节。")
        elif profile.get("syllabus_authority"):
            if c.get("chapter_title") != nodes[chapter]:
                if "chapter_title" in c:
                    flag("chapters", "CHAPTER_TITLE_CORRECTED", cid,
                         f"{chapter} 已按考纲从 {c['chapter_title']} 改为 {nodes[chapter]}；请同步修正输入。")
                c["chapter_title"] = nodes[chapter]
            # Literal matches are review hints, never inferred assignments.
            for candidate, title in nodes.items():
                if (candidate != chapter and candidate not in ancestors[chapter]
                        and chapter not in ancestors[candidate] and title in str(c.get("title", ""))):
                    cross_topics.append(dict(concept_id=cid, chapter=chapter, candidate=candidate, title=title))
                    flag("chapters", "CROSS_CHAPTER_TOPIC", cid,
                         f"跨章主题：当前 {chapter}；对照 {candidate} {title} 核实最具体的主归属。")
        advice = c.get("study_advice")
        if (not isinstance(advice, dict) or not isinstance(advice.get("kind"), str)
                or advice["kind"] not in LABELS
                or advice.get("label") != LABELS.get(advice["kind"])):
            flag("levels", "STUDY_ADVICE_MISSING_OR_INVALID", cid,
                 "填写 study_advice 的四档 kind/label；difficulty_level 不是优先等级。")
        basis = advice.get("evidence") if isinstance(advice, dict) else None
        valid_basis = isinstance(basis, list) and bool(basis)
        for b in basis if isinstance(basis, list) else []:
            if not isinstance(b, dict) or not isinstance(b.get("reason"), str) or not b["reason"].strip():
                valid_basis = False
                continue
            kind = b.get("type")
            if kind == "question_frequency":
                ids = b.get("question_ids")
                valid_basis &= (isinstance(ids, list) and bool(ids)
                                and all(isinstance(i, str) and i in question_ids and i in c.get("source_questions", []) for i in ids)
                                and type(b.get("count")) is int and b["count"] == len(set(ids))
                                and isinstance(b.get("scope"), str) and bool(b["scope"].strip()))
            elif kind == "syllabus_weight":
                node = b.get("node_id")
                valid_basis &= (isinstance(node, str) and node in nodes
                                and bool(profile.get("syllabus_authority"))
                                and isinstance(b.get("locator"), str) and bool(b["locator"].strip())
                                and isinstance(b.get("value"), (str, int, float)) and not isinstance(b.get("value"), bool)
                                and bool(str(b["value"]).strip()))
            elif kind == "exam_focus":
                valid_basis &= b.get("area") in {a["id"] for a in _focus_areas(profile, c)}
            elif kind == "source_evidence":
                ids = b.get("evidence_ids")
                valid_basis &= (isinstance(ids, list) and bool(ids)
                                and all(isinstance(i, str) and i in evidence_by_id
                                        and cid in evidence_by_id[i].get("concept_ids", []) for i in ids))
            else:
                valid_basis = False
        if not valid_basis:
            flag("levels", "STUDY_ADVICE_BASIS_MISSING_OR_INVALID", cid,
                 "逐档说明依据并定位真题 ID/统计范围、考纲权重、考试重点领域或本卡证据 ID；不能为过校验随填。")
        level = advice.get("kind") if isinstance(advice, dict) and isinstance(advice.get("kind"), str) and advice["kind"] in RANK else None
        if level:
            levels[level] = levels.get(level, 0) + 1
            floor, cap = _focus_bounds(_focus_areas(profile, c))
            if floor and RANK[level] > RANK[floor["min"]]:
                flag("levels", "LEVEL_BELOW_EXAM_FOCUS", cid,
                     f"属于考试重点「{floor['id']}」（{floor.get('reason', '')}），至少定为 {LABELS[floor['min']]}；"
                     "真题样本少不能把它降下来。确有理由更低时在交付报告说明。")
            if cap and RANK[level] < RANK[cap["max"]]:
                flag("levels", "LEVEL_ABOVE_EXAM_FOCUS_CAP", cid,
                     f"属于「{cap['id']}」（{cap.get('reason', '')}），最高定为 {LABELS[cap['max']]}；"
                     "不要因为一卷固定几道题就定成重点。")
            # A small sample cannot make a concept core: core needs an exam-focus area whose floor is core,
            # an official syllabus weight, or frequency counted over at least 5 papers that are really in the package.
            bases = [b for b in basis if isinstance(b, dict)] if isinstance(basis, list) else []
            core_floor = floor is not None and floor["min"] == "core"
            counted = any(b.get("type") == "question_frequency" and type(b.get("paper_count")) is int
                          and min(b["paper_count"], len(papers)) >= 5 for b in bases)
            if (level == "core" and not cap and not core_floor and not counted
                    and not any(b.get("type") == "syllabus_weight" for b in bases)):
                flag("levels", "LEVEL_FREQUENCY_SAMPLE_SMALL", cid,
                     f"定为核心必背需要：考试重点领域的下限就是核心必背、官方考纲权重，或统计至少 5 套试卷"
                     f"（question_frequency.paper_count ≥ 5，且本包题目确实来自这么多套卷；"
                     + (f"当前 {len(papers)} 套）。" if papers else "本包题目没有标注 source_paper，无法按套数定核心必背）。")
                     + "其他依据（如教辅里反复出现）最高定为必背。")
        relations = c.get("learning_relations")
        local = 0
        if "learning_relations" in c and not isinstance(relations, dict):
            flag("graph", "LEARNING_RELATION_INVALID", cid, "learning_relations 必须为关系对象，不能用字符串/数组替代。")
        if isinstance(relations, dict):
            if set(relations) - set(RELATIONS):
                flag("graph", "LEARNING_RELATION_UNSUPPORTED", cid, "沿用 prerequisites/next_concepts/related_concepts；包含/对比/易混用 related_concepts 并写明学习理由。")
            for kind in RELATIONS:
                values = relations.get(kind, [])
                if not isinstance(values, list):
                    flag("graph", "LEARNING_RELATION_INVALID", cid, "关系值必须为现有考点 ID 数组。")
                    continue
                for target in values:
                    if not isinstance(target, str) or target not in concept_ids or target == cid:
                        flag("graph", "LEARNING_RELATION_INVALID", cid, "删除自环/悬空关系；对照原件核对两端与学习理由。")
                    else:
                        edges.add((cid, kind, target))
                        local += 1
        if not local:
            isolated.append(cid)
    if len(concepts) >= 10 and levels:
        key = levels.get("core", 0) + levels.get("required", 0)
        if key < max(1, round(len(concepts) * .15)) or levels.get("basic", 0) > len(concepts) / 2:
            flag("levels", "LEVEL_DISTRIBUTION_SKEWED", "package",
                 f"核心必背+必背 {key} 个、了解 {levels.get('basic', 0)} 个（共 {len(concepts)} 个考点）。"
                 "逐卡对照 profile.exam_focus 的考试重点复核等级；不要为凑比例改档，复核后仍如此就在交付报告说明。")
    if len(concepts) > 1 and not edges:
        flag("graph", "LEARNING_GRAPH_EMPTY", "package", "独立审阅前置/包含/对比/易混关系；不要根据章节顺序硬造边。")
    # Learning order is what the Web map draws as arrows. A package that is
    # almost all "related" edges shows no path, so ask for an explicit review.
    flow = {(a, b) if kind == "next_concepts" else (b, a)
            for a, kind, b in edges if kind in ("prerequisites", "next_concepts")}
    if len(concepts) >= 10 and len(flow) < len(concepts) // 5:
        flag("graph", "LEARNING_FLOW_SPARSE", "package",
             f"仅 {len(flow)} 条先后关系（{len(concepts)} 个考点）。逐卡复核：学它前是否必须已懂另一考点的定义/公式/产出物，"
             "或另一过程的输出是它的输入（如 章程→规划范围管理、成本基准→挣值分析）；成立则写 prerequisites 并在卡片写理由。"
             "章节相邻不算依据；复核后仍独立就在交付报告说明。")
    for cid in isolated:
        if not any(cid in (a, b) for a, _, b in edges):
            flag("graph", "LEARNING_CONCEPT_ISOLATED", cid, "检查是否遗漏学习关系；确实独立时报告原因，不要凑关系。")

    teaching = {s["id"]: s for s in sources if s.get("role") == "teaching_material"}
    linked = {sid: set() for sid in teaching}
    for e in evidence:
        if e.get("source_id") in linked:
            linked[e["source_id"]].update(set(e.get("concept_ids", [])) & concept_ids)
    files = (inventory or {}).get("files", [])
    declared = {f.get("path"): f for f in files if isinstance(f, dict)}
    confirmed = (inventory or {}).get("confirmed_materials")

    if not isinstance(confirmed, list):
        flag("teaching", "CONFIRMED_MATERIALS_UNKNOWN", "inventory", "冻结用户确认的教辅相对路径清单 confirmed_materials，包括暂缺原件；不要只从已复制目录反推。")
    else:
        for name in confirmed:
            if not isinstance(name, str) or name not in declared:
                flag("teaching", "CONFIRMED_MATERIAL_NOT_IN_INVENTORY", str(name), "补登记该教辅并取回原件；缺文件时明确报告，不得缩小用户清单。")
            elif declared[name].get("decision") != "included":
                flag("teaching", "CONFIRMED_MATERIAL_NOT_INCLUDED", name, "核对用户确认的排除理由；未读/无法解析不算完成。")
            elif declared[name].get("source_id") not in teaching:
                flag("teaching", "CONFIRMED_MATERIAL_SOURCE_MISMATCH", name, "用户确认教辅须对应 teaching_material 来源；核查错误 role/source_id，不得借题库角色跳过解析与关联核验。")

    material_rows = []
    for sid, source in teaching.items():
        entries = [f for f in files if isinstance(f, dict) and f.get("source_id") == sid and f.get("decision") == "included"]
        parse = entries[0].get("parse_review") if entries else None
        if not entries:
            flag("teaching", "TEACHING_NOT_IN_INVENTORY", sid, "在用户清单登记 included/source_id。")
        elif len(entries) != 1:
            flag("teaching", "TEACHING_INVENTORY_AMBIGUOUS", sid, "多份清单原件共用一个 source_id；逐份登记独立来源与解析状态。")
        good_parse = (isinstance(parse, dict) and isinstance(parse.get("status"), str)
                      and parse["status"] in {"text", "ocr", "visual"})
        if good_parse and isinstance(parse, dict):
            good_parse = (isinstance(parse.get("reason"), str) and bool(parse["reason"].strip())
                          and type(parse.get("pages_read")) is int and parse["pages_read"] > 0
                          and parse["pages_read"] == source.get("page_count", 1))
            if parse.get("status") in {"text", "ocr"}:
                good_parse &= type(parse.get("text_chars")) is int and parse["text_chars"] > 0
        if not good_parse:
            flag("teaching", "TEACHING_PARSE_UNVERIFIED", sid, "parse_review 写 text/ocr/visual、pages_read、text_chars（文字/OCR）和核对说明；扫描件不能以无文本过关。")
        if not linked[sid]:
            flag("teaching", "TEACHING_ZERO_CONCEPTS", sid, "回读原件并建立真实证据；不适用/证据不足时报告具体原因，不能静默通过。")
        material_rows.append({"source_id": sid, "path": source.get("path"),
                              "inventory_entries": entries,
                              "parse_review": parse, "concept_count": len(linked[sid]),
                              "concept_ids": sorted(linked[sid])})
    supported = set().union(*linked.values()) if linked else set()
    uncovered = sorted(concept_ids - supported)
    for cid in uncovered:
        flag("teaching", "CONCEPT_WITHOUT_TEACHING_EVIDENCE", cid, "核查确认清单中的教辅；没有支持时保留来源限制，不造证据。")

    figure_rows = []
    for item in questions + cases + [q for c in cases for q in c["sub_questions"]]:
        value = item.get("needs_figure")
        if type(value) is not bool:
            flag("figures", "NEEDS_FIGURE_UNKNOWN", item["id"], "对照题干/选项/案例背景原图，填写 boolean；未知保留 null，不可默认 false。")
            item["needs_figure"] = None
        figure_rows.append({"id": item["id"], "needs_figure": item.get("needs_figure")})
    sections: dict[str, Any] = {section: {"status": "review_required" if any(f["section"] == section for f in findings) else "passed"}
                for section in ("teaching", "chapters", "levels", "graph", "figures")}
    sections["teaching"]["pair_checks"] = checks
    sections["chapters"]["cross_chapter_topics"] = cross_topics
    sections["teaching"]["review_checklist"] = [
        "逐证据×考点查看原件：PDF 用从 1 起算的物理页，不用印刷页；扫描、无文字层和非 PDF 需人工定位。",
        "摘录命中不代表 supports：核对完整正文直接支持该结论，排除目录、标题、截句和超出本页的摘要。",
        "逐题检查答题结构是否给出本题判据和动作；案例依据须为能推出结论的完整事实。",
    ]
    sections["teaching"].update(materials=material_rows, concepts_without_teaching_evidence=uncovered)
    sections["graph"].update(edge_count=len(edges), flow_edge_count=len(flow), isolated_concept_ids=[c for c in isolated if not any(c in (a, b) for a, _, b in edges)])
    sections["levels"]["distribution"] = {k: levels.get(k, 0) for k in RANK}
    sections["figures"]["questions"] = figure_rows
    return {"status": "review_required" if findings else "passed",
            "validation": "deterministic_declarations_only", "semantic_verification": "not_performed",
            **sections, "findings": findings}
