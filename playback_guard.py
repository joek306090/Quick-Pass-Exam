"""Preserve serialized methods and the source records bound to their players."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PureWindowsPath

from qp_graph_courses import check_course_source, check_source
from qp_lesson import digest, lesson_evidence


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _load(root: Path, *, baseline: bool):
    # Only open fixed paths. Never follow a path supplied by the manifest.
    def read(name, hashes=None):
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(name)
        raw = path.read_bytes()
        if hashes is not None and hashlib.sha256(raw).hexdigest() != hashes.get(name):
            raise ValueError(name)
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)

    if root.is_symlink() or (root / "data").is_symlink():
        raise ValueError("package path")
    hashes = None
    if baseline:
        manifest = read("manifest.json")
        digest(manifest)
        hashes = manifest["files"]
        if manifest["schema_version"] != "quick-pass-package-v1" or not isinstance(hashes, dict):
            raise ValueError("manifest")
        for name in hashes:
            if (PureWindowsPath(name).anchor or "\\" in name or "\x00" in name
                    or any(part in ("", ".", "..") for part in name.split("/"))):
                raise ValueError("manifest path")

    data = {k: read(f"data/{k}.json", hashes) for k in ("methods", "questions", "cases", "sources")}
    seen = set()
    for key, rows in data.items():
        if not isinstance(rows, list):
            raise ValueError(key)
        ids = set() if key == "sources" else seen
        for row in rows:
            records = [row]
            if key == "cases":
                if not isinstance(row["sub_questions"], list):
                    raise ValueError(key)
                records.extend(row["sub_questions"])
            for record in records:
                rid = record["id"]
                if not isinstance(rid, str) or not rid.strip() or rid in ids:
                    raise ValueError(key)
                ids.add(rid)
        if baseline and key != "sources":
            count = manifest.get(key[:-1] + "_count", len(rows))
            if type(count) is not int or count != len(rows):
                raise ValueError(key)
    digest(data)  # Reject non-finite numbers and invalid Unicode, even in unused records.
    data["methods"] = {m["id"]: m for m in data["methods"]}
    return data


def _bindings(data, method):
    """Compare complete records as on the WebApp, including explanations and sibling questions."""
    def source(ref):
        if ref in method.get("question_ids", []):
            stem = next(q for q in data["questions"] if q["id"] == ref)
        else:
            stem = next(c for c in data["cases"] if any(q["id"] == ref for q in c["sub_questions"]))
        origin = next(s for s in data["sources"] if s["id"] == stem["source_id"])
        return digest([stem, origin])

    result = []
    courses = method.get("graph_courses", [])
    if not isinstance(courses, list) or ("graph_courses" in method and not courses):
        raise ValueError("graph_courses")
    if "lesson" in method:
        lesson = method["lesson"]
        if "sub_question_id" in lesson:
            # Covers the complete case, exam source and decision lesson textbooks.
            result.append(digest(lesson_evidence(data, method, lesson)))
        else:
            courses = [*courses, method]
    for course in courses:
        lesson, visual = course["lesson"], course["qp_visual"]
        check_course_source(data, method, lesson, visual)
        if visual["basis"]["kind"] == "directed-weighted":
            result.append(digest([source(ref) for ref in method["question_ids"]]))
        else:
            result.append(source(lesson["question_ref"]))
    if method.get("qp_visual", {}).get("scene", {}).get("type") == "plane":
        refs = method["qp_steps"]["provenance"]["source_questions"]
        if not refs or not method["case_basis"]:
            raise ValueError("plane sources")
        for ref in refs:
            check_source(data, method, dict(question_ref=ref, sources=method["case_basis"]))
            result.append(source(ref))
    return result


_INVALID = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError, StopIteration)


def compare_playback(previous: Path, current: Path) -> dict:
    """Compare a verified baseline with staged data before the new manifest is written."""
    findings = []
    report = dict(status="blocked", findings=findings, previous_method_count=0,
                  current_method_count=0, preserved_method_count=0, bound_method_count=0)
    packages = {}
    for key, root in (("previous", previous), ("current", current)):
        try:
            packages[key] = _load(Path(root), baseline=key == "previous")
            report[key + "_method_count"] = len(packages[key]["methods"])
        except _INVALID:
            findings.append(dict(code="PLAYBACK_PACKAGE_INVALID", id=key,
                                 repair="核对包目录、原包清单和方法、题目、案例、来源文件的哈希、格式及唯一 ID。"))
            return report

    old, new = packages["previous"], packages["current"]
    for mid, method in old["methods"].items():
        if mid not in new["methods"]:
            findings.append(dict(code="PLAYBACK_METHOD_MISSING", id=mid, repair="按原 ID 恢复整张方法卡。"))
        elif digest(method) != digest(new["methods"][mid]):
            findings.append(dict(code="PLAYBACK_METHOD_CHANGED", id=mid,
                                 repair="恢复原方法的全部字段，包括标题、公式、分步、讲解和图解。"))
        else:
            try:
                bound = _bindings(old, method)
                if bound:
                    report["bound_method_count"] += 1
                if bound != _bindings(new, method):
                    raise ValueError("changed binding")
            except _INVALID:
                findings.append(dict(code="PLAYBACK_BINDING_CHANGED", id=mid,
                                     repair="按原包恢复图解绑定的完整题目、案例和来源记录，包含解析与关联小问。"))
                continue
            report["preserved_method_count"] += 1
    if not findings:
        report["status"] = "passed"
    return report
