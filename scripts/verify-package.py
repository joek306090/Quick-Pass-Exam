#!/usr/bin/env python3
"""Read-only independent recheck of an existing Agent learning package."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from package_audit import audit_package
from teaching_review import review_package

parser = argparse.ArgumentParser(description="复核已生成学习包的原始资料覆盖、教学内容、页面关联和资源哈希")
parser.add_argument("package", type=Path)
parser.add_argument("--require-teaching", action="store_true", help="教学检查存在待复核项也返回失败")
parser.add_argument("--preserve-playback-from", type=Path, help="与原包逐项比较方法及已绑定题源")
args = parser.parse_args()
report = audit_package(args.package, verify_manifest=True)
try:
    teaching = review_package(args.package)
except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
    teaching = {"status": "blocked", "findings": [
        {"code": "TEACHING_DATA_UNREADABLE", "repair": "检查学习包的题目、考点、教学证据及方法数据。"}]}
report["teaching_review"] = teaching
report["structural_check_status"] = report["status"]
if args.preserve_playback_from:
    from playback_guard import compare_playback
    report["playback"] = compare_playback(args.preserve_playback_from, args.package)
if (teaching["status"] == "blocked" or (args.require_teaching and teaching["status"] != "passed")
        or report.get("playback", {}).get("status") == "blocked"):
    report["status"] = report["delivery_status"] = "blocked"
elif teaching["status"] == "review_required":
    report["limitations"].append("教学内容仍需复核，请查看 teaching_review.findings。")
print(json.dumps(report, ensure_ascii=False, indent=2))
raise SystemExit(0 if report["status"] == "passed" else 2)
