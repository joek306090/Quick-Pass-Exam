#!/usr/bin/env python3
"""Find tables and drawings on exam pages, and show exactly what would be cropped."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from figure_crop import crop_png, open_page, preview_png, valid_bbox
from pdf_backend import PdfDocument

parser = argparse.ArgumentParser(description="列出题目页上的表格和图形，并导出预览与裁图供核对")
parser.add_argument("pdf", type=Path)
parser.add_argument("--pages", required=True, help="PDF 物理页，如 10,12-14")
parser.add_argument("--out", type=Path, required=True, help="预览目录")
parser.add_argument("--bbox", help="自行指定的框：左,上,右,下（0 到 1）。只用于单页，会自动贴边")
parser.add_argument("--exact", action="store_true", help="按 --bbox 原样裁剪，不贴边")
parser.add_argument("--remove-red", action="store_true", help="去掉压在图上的红色广告字；先确认图中没有红色正文")
args = parser.parse_args()
pages = []
for part in args.pages.split(","):
    match = re.fullmatch(r"\s*(\d+)(?:-(\d+))?\s*", part)
    first, last = (int(match[1]), int(match[2] or match[1])) if match else (1, 0)
    if first > last:
        parser.error("--pages 写物理页，如 10,12-14")
    pages.extend(range(first, last + 1))
try:
    hint = [float(v) for v in args.bbox.split(",")] if args.bbox else None
except ValueError:
    parser.error("--bbox 需要四个数字")
if hint and (len(pages) != 1 or not valid_bbox(hint)):
    parser.error("--bbox 需要单独一页和四个 0 到 1 之间的比例")
args.out.mkdir(parents=True, exist_ok=True)
rows = []
with PdfDocument(args.pdf) as document:
    for page in pages:
        if not 1 <= page <= len(document):
            parser.error(f"没有第 {page} 页")
        view = open_page(document, page - 1)
        if hint:
            box, kind = view.locate(hint, exact_box=args.exact)
            found = [{"bbox": box, "kind": kind}]
        else:
            found = view.candidates()
            preview = args.out / f"page-{page}.png"
            preview.write_bytes(preview_png(view))
        for n, item in enumerate(found, 1):
            crop = args.out / (f"page-{page}-custom.png" if hint else f"page-{page}-figure-{n}.png")
            crop.write_bytes(crop_png(document, page - 1, item["bbox"], remove_red=args.remove_red))
            rows.append({"page": page, "figure": n, **item, "crop": str(crop)})
        if not found:
            rows.append({"page": page, "figure": None, "note": "未识别到表格或图形；如页面上确有图表，请用 --bbox 指定"})
print(json.dumps(rows, ensure_ascii=False, indent=2))
