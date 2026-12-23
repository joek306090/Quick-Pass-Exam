"""Locate tables and drawings on an exam page and crop them to their real edges.

No model and no guessing about meaning: regions come from embedded images, ruled
lines and connected ink. The caller decides which region belongs to a question.
Boxes are fractions of the page, [left, top, right, bottom], origin at top left.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
import unicodedata

DPI = 144
_INK = 150          # Text and drawn strokes. Grey watermarks stay lighter.
_RULE = 226         # Faint table rules, accepted only as long straight runs.
_STAMP = 120        # Green/blue level that separates a translucent red stamp from red print.
CROP_DPI = 220


def _masks(image):
    """Dark-ink and faint-rule masks.

    Pale, translucent red is stamped advertising and is ignored. Solid red is
    printed content, such as a critical path or a highlighted row.
    """
    from PIL import ImageChops
    rgb = image.convert("RGB")
    red, green, blue = rgb.split()
    stamp = ImageChops.subtract(red, ImageChops.lighter(green, blue)).point(lambda v: 255 if v > 45 else 0)
    pale = ImageChops.lighter(green, blue).point(lambda v: 255 if v >= _STAMP else 0)
    stamp = ImageChops.darker(stamp, pale)
    grey = ImageChops.lighter(rgb.convert("L"), stamp)
    return grey.point(lambda v: v < _INK and 1), grey.point(lambda v: v < _RULE and 1)


def _runs(mask, min_length=1, join=0):
    """Horizontal runs as (row, start, stop)."""
    width, height = mask.size
    data = mask.tobytes()
    pattern = re.compile(b"\x01+(?:\x00{1,%d}\x01+)*" % join if join else b"\x01+")
    for y in range(height):
        for m in pattern.finditer(data, y * width, (y + 1) * width):
            if m.end() - m.start() >= min_length:
                yield y, m.start() - y * width, m.end() - y * width


def _components(mask):
    """8-connected ink boxes [x0, y0, x1, y1]."""
    parent, boxes, previous, row = [], [], [], None

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    current = []
    for y, a, b in _runs(mask):
        if y != row:
            previous, current, row = (current if row == y - 1 else []), [], y
        mine = None
        for pa, pb, label in previous:
            if pa <= b and a <= pb:
                label = root(label)
                if mine is None:
                    mine = label
                elif mine != label:
                    parent[label] = mine
                    boxes[mine] = _union(boxes[mine], boxes[label])
        if mine is None:
            mine = len(parent)
            parent.append(mine)
            boxes.append([a, y, b, y + 1])
        else:
            boxes[mine] = _union(boxes[mine], [a, y, b, y + 1])
        current.append((a, b, mine))
    return [boxes[i] for i in range(len(parent)) if parent[i] == i]


def _union(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _area(b):
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def _overlap(a, b):
    return _area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


def _near(a, b, gap):
    return a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]


def _merge(boxes, gap):
    boxes = [list(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(len(boxes) - 1, i, -1):
                if _near(boxes[i], boxes[j], gap):
                    boxes[i] = _union(boxes[i], boxes.pop(j))
                    changed = True
    return boxes


def _grids(rule_mask, unit):
    """Ruled tables: at least three horizontal rules crossed by vertical rules."""
    from PIL import Image
    # A character stroke is short; a rule crosses several characters.
    across = [[a, y, b, y + 1] for y, a, b in _runs(rule_mask, int(4 * unit), join=2)]
    turned = rule_mask.transpose(Image.Transpose.TRANSPOSE)
    down = [[y, a, y + 1, b] for y, a, b in _runs(turned, int(1.6 * unit), join=2)]
    # Solid shading also yields long runs. Rules are thin.
    across = [b for b in _merge_parallel(across, 0) if b[3] - b[1] <= unit * .5]
    down = [b for b in _merge_parallel(down, 1) if b[2] - b[0] <= unit * .5]
    # Join a rule only to rules it really meets, so a page header stays out.
    groups = []
    for r in across:
        groups.append(([r], []))
    for d in down:
        met = [g for g in groups if any(_near(r, d, 2) for r in g[0])]
        if not met:
            continue
        first = met[0]
        for g in met[1:]:
            first[0].extend(g[0])
            first[1].extend(g[1])
            groups = [x for x in groups if x is not g]
        first[1].append(d)
    found = []
    for h, v in groups:
        if len(h) < 2 or len(v) < 2 or len(h) + len(v) < 5:
            continue
        box = h[0]
        for r in h[1:] + v:
            box = _union(box, r)
        if box[3] - box[1] > 2 * unit and box[2] - box[0] > 5 * unit:
            found.append(box)
    return found


def _merge_parallel(lines, axis):
    """Join consecutive pixel rows (or columns) of one thick rule."""
    out = []
    key = 1 - axis
    for line in sorted(lines, key=lambda b: (b[key], b[axis])):
        for other in reversed(out[-60:]):
            if line[key] <= other[key + 2] + 1 and line[axis] < other[axis + 2] and other[axis] < line[axis + 2]:
                other[:] = _union(other, line)
                break
        else:
            out.append(list(line))
    return out


def analyse(image, embedded=(), page_height_pt=842.0):
    """Return candidate regions in pixels as (box, kind, exact)."""
    width, height = image.size
    unit = 10.5 * height / page_height_pt      # One body character.
    ink, rules = _masks(image)
    parts = _components(ink)
    grids = _grids(rules, unit)
    # Strokes far larger than a character belong to a drawing.
    strokes = [b for b in parts if b[2] - b[0] > 2.6 * unit and b[3] - b[1] > 1.6 * unit
               or b[3] - b[1] > 3.5 * unit]
    # Boxes joined by arrows form one drawing, not several small tables.
    loose = [b for b in strokes if not any(_overlap(b, g) > .8 * _area(b) for g in grids)]
    crossed = [g for g in grids if any(_near(b, g, .8 * unit) and _overlap(b, g) < .8 * _area(b)
                                      and _overlap(b, g) < .8 * _area(_union(b, g)) for b in loose)]
    grids = [g for g in grids if g not in crossed]
    strokes = [b for b in strokes if not any(_overlap(b, g) > .5 * _area(b) for g in grids)] + crossed
    drawings = [b for b in _merge(strokes, 2.2 * unit)
                if b[2] - b[0] > 8 * unit and b[3] - b[1] > 3 * unit]
    regions = [(b, "table", False) for b in grids]
    regions += [(_with_labels(b, parts, unit), "drawing", False) for b in drawings]
    regions = [(_with_ticks(b, parts, regions, unit), k, e) if k == "drawing" else (b, k, e) for b, k, e in regions]
    out = []
    for box in _merge([list(b) for b in embedded], 1.5):
        w, h = box[2] - box[0], box[3] - box[1]
        if h < 2.2 * unit or w < 5 * unit or _area(box) > .85 * width * height:
            continue                            # Text drawn as an image, icons, full-page scans.
        inside = [r for r in regions if _overlap(r[0], box) > .8 * _area(r[0])]
        # Running headers and footers may be printed across an otherwise blank picture.
        marks = [p for p in parts if _area(p) > 6 and _overlap(p, box) > .5 * _area(p)
                 and .05 * height < (p[1] + p[3]) / 2 < .95 * height]
        if inside:
            covered = _merge([r[0] for r in inside], 2.5 * unit)
            prose = [r for r in _text_rows(marks, unit) if r[2] - r[0] > 12 * unit
                     and sum(p[2] - p[0] for p in marks if _overlap(p, r) > .5 * _area(p)) > .55 * (r[2] - r[0])
                     and not any(_overlap(r, c) > .5 * _area(r) for c in covered)]
            if prose:
                continue                        # A scanned block: keep the regions found inside it.
            kind = "table" if any(r[1] == "table" for r in inside) else "drawing"
        elif len(marks) < 6 or h < 3.5 * unit:
            continue                            # Logos and single lines of text.
        else:
            rows = [r for r in _text_rows(marks, unit) if r[2] - r[0] > .6 * w
                    and sum(p[2] - p[0] for p in marks if _overlap(p, r) > .5 * _area(p)) > .55 * (r[2] - r[0])]
            if len(rows) >= 2:
                continue                        # Scanned prose.
            kind = "image"                      # Unruled: a photo, a chart or a very faint table.
        regions = [r for r in regions if r not in inside]
        out.append((box, kind, True))
    out += regions
    margin = .035 * height
    out = [r for r in out if r[0][3] > margin and r[0][1] < height - margin]
    return sorted(out, key=lambda r: (r[0][1], r[0][0])), parts, unit


def _text_rows(parts, unit):
    """Characters joined into lines. Axis numbers stay apart because of their spacing."""
    rows = []
    for p in sorted((p for p in parts if .3 * unit < p[3] - p[1] < 2.6 * unit), key=lambda p: p[0]):
        for r in rows:
            if p[0] - r[2] < 1.1 * unit and min(p[3], r[3]) - max(p[1], r[1]) > .3 * (p[3] - p[1]):
                r[:] = _union(r, p)
                break
        else:
            rows.append(list(p))
    return rows


def _with_labels(box, parts, unit):
    """Take in node names beside a drawing, but not a neighbouring line of text."""
    small = [p for p in parts if p[3] - p[1] <= 2 * unit and p[2] - p[0] <= 3 * unit and _area(p) > 6]
    changed = True
    while changed:
        changed = False
        for p in small:
            if _overlap(p, box) >= _area(p) or not _near([box[0] - 1.2 * unit, box[1], box[2] + 1.2 * unit, box[3]], p, .55 * unit):
                continue
            row = [q for q in small if min(p[3], q[3]) - max(p[1], q[1]) > .4 * min(p[3] - p[1], q[3] - q[1])
                   and _overlap(q, box) < _area(q)]
            chain, grew = list(p), True
            while grew:
                grew = False
                for q in row:
                    if _overlap(q, chain) < _area(q) and _near(chain, q, unit):
                        chain, grew = _union(chain, q), True
            if chain[2] - chain[0] > 6 * unit:
                continue                        # A sentence, not a label.
            box, changed = _union(box, chain), True
    return box


def _loose_text(box, kind, parts, regions, unit):
    """Short pieces of text just outside a figure: tick values, bar names, units.

    Position alone cannot tell them from answer options, so the caller decides.
    """
    outside = [p for p in parts if p[2] - p[0] <= 3 * unit and _area(p) > 6
               and not any(_overlap(p, r[0]) > .5 * _area(p) for r in regions) and _overlap(p, box) < .5 * _area(p)]
    rows = _text_rows(outside, unit)
    side = 0 if kind == "table" else 6 * unit       # Tables carry units above, not names beside.
    reach = [box[0] - side, box[1] - 1.7 * unit, box[2] + side, box[3] + (0 if kind == "table" else 1.7 * unit)]
    found = []
    for r in rows:
        if r[2] - r[0] > 6 * unit or r[3] - r[1] < .5 * unit or _overlap(r, reach) < .5 * _area(r):
            continue
        line = [q for q in rows if min(q[3], r[3]) - max(q[1], r[1]) > .5 * (r[3] - r[1])]
        # Punctuation leaves gaps inside a sentence; axis values are all very short.
        run, grew = [r], True
        while grew:
            more = [q for q in line if q not in run and any(_near(q, o, 2.2 * unit) for o in run)]
            run, grew = run + more, bool(more)
        wide = max(q[2] for q in run) - min(q[0] for q in run)
        if (any(q[2] - q[0] > 6 * unit for q in line)
                or wide > 6 * unit and any(q[2] - q[0] > 2.2 * unit for q in run)):
            continue                                # The rest of a sentence.
        found.append(r)
    return found


def _with_ticks(box, parts, regions, unit):
    """Take in axis values: a row or column of several very short, aligned texts.

    Exactly four are left out, because four short options look the same.
    """
    for _ in range(2):
        loose = [r for r in _loose_text(box, "drawing", parts, regions, unit) if r[2] - r[0] <= 2.2 * unit]
        below = [r for r in loose if r[1] >= box[3] - 1 and box[0] - 1.5 * unit <= r[0] and r[2] <= box[2] + 1.5 * unit]
        left = [r for r in loose if r[2] <= box[0] + 1 and box[0] - r[2] <= 1.7 * unit
                and r[1] >= box[1] - unit and r[3] <= box[3] + unit]
        for group, edge in ((below, 1), (left, 2)):
            if len(group) >= 3 and len(group) != 4 and max(r[edge] for r in group) - min(r[edge] for r in group) < .7 * unit:
                for r in group:
                    box = _union(box, r)
    return box


def snap(hint, regions, parts, unit, size):
    """Move a rough box to the edges of what it was drawn around."""
    best = max(regions, key=lambda r: _overlap(r[0], hint) / max(1, _area(_union(r[0], hint))), default=None)
    if best and _overlap(best[0], hint) > .45 * _area(_union(best[0], hint)):
        return best[0], best[1], best[2]
    inside = [r for r in regions if _overlap(r[0], hint) > .8 * _area(r[0])]
    if inside:                                  # One hint around several pieces of a figure.
        box = inside[0][0]
        for r in inside[1:]:
            box = _union(box, r[0])
        if _area(box) > .45 * _area(hint):
            return box, inside[0][1], False
    # No known structure: keep whole strokes whose centre is inside the box.
    box = None
    for p in parts:
        if hint[0] <= (p[0] + p[2]) / 2 <= hint[2] and hint[1] <= (p[1] + p[3]) / 2 <= hint[3]:
            box = _union(box, p) if box else list(p)
    return (box or list(hint)), "unknown", False


def _padded(box, parts, unit, size, exact):
    """Leave a thin white border without letting in neighbouring ink."""
    if exact:
        return list(box)
    x0, y0, x1, y1 = box
    pad = .45 * unit
    outside = [p for p in parts if _overlap(p, box) < .5 * _area(p)]
    above = [p[3] for p in outside if p[3] <= y0 + 1 and p[2] > x0 and p[0] < x1]
    below = [p[1] for p in outside if p[1] >= y1 - 1 and p[2] > x0 and p[0] < x1]
    top = max(y0 - pad, (max(above) + y0) / 2 if above else 0, 0)
    bottom = min(y1 + pad, (min(below) + y1) / 2 if below else size[1], size[1])
    return [max(0, x0 - pad), top, min(size[0], x1 + pad), bottom]


class FigurePage:
    """One physical page, analysed once."""

    def __init__(self, image, embedded=(), page_height_pt=842.0):
        self.image = image
        self.regions, self.parts, self.unit = analyse(image, embedded, page_height_pt)

    def _fraction(self, box):
        w, h = self.image.size
        return [round(max(0, min(1, v / s)), 4) for v, s in zip(box, (w, h, w, h))]

    def _loose(self, box, kind, exact):
        return [] if exact or kind == "unknown" else _loose_text(box, kind, self.parts, self.regions, self.unit)

    def candidates(self):
        out = []
        for b, kind, exact in self.regions:
            row = {"bbox": self._fraction(_padded(b, self.parts, self.unit, self.image.size, exact)), "kind": kind}
            if self._loose(b, kind, exact):
                row["check"] = "紧邻处有短文字未截入，可能是刻度、名称或单位，也可能是选项；看图后决定"
            out.append(row)
        return out

    def is_blank(self, bbox):
        w, h = self.image.size
        crop = self.image.convert("L").crop([int(v * s) for v, s in zip(bbox, (w, h, w, h))])
        low, high = crop.getextrema()
        return high - low < 24

    def locate(self, bbox, *, exact_box=False):
        """Final box for a requested one, plus what it was matched to."""
        if exact_box:
            return list(bbox), "manual"
        w, h = self.image.size
        hint = [v * s for v, s in zip(bbox, (w, h, w, h))]
        box, kind, exact = snap(hint, self.regions, self.parts, self.unit, (w, h))
        # Text the caller framed on purpose belongs to the figure; the rest is reported.
        loose = self._loose(box, kind, exact)
        framed = [r for r in loose if _overlap(r, hint) >= .98 * _area(r)]
        for r in framed:
            box = _union(box, r)
        if len(framed) < len(loose):
            kind = "uncertain"
        return self._fraction(_padded(box, self.parts, self.unit, (w, h), exact)), kind


def valid_bbox(value):
    return (isinstance(value, (list, tuple)) and len(value) == 4
            and all(type(v) in (int, float) and 0 <= v <= 1 for v in value)
            and value[2] - value[0] >= .02 and value[3] - value[1] >= .008)


def open_page(document, index):
    """Build a FigurePage from a pdf_backend.PdfDocument."""
    image, embedded, height = document.layout(index, dpi=DPI)
    return FigurePage(image, embedded, height)


def _without_stamp(image):
    """Undo a translucent red overprint. Opt-in: some questions use red for content.

    Over white paper the stamp leaves its own green level; over black print it
    leaves none. Dividing by that level restores what is underneath.
    """
    from PIL import Image, ImageChops
    red, green, blue = image.split()
    rest = ImageChops.lighter(green, blue)
    tinted = ImageChops.subtract(red, rest).point(lambda v: 255 if v > 8 else 0)
    solid = ImageChops.subtract(red, rest).point(lambda v: 255 if v > 60 else 0)
    levels = rest.histogram(ImageChops.darker(solid, red.point(lambda v: 255 if v > 225 else 0)))
    if not sum(levels):
        return image
    paper = max(40, max(range(256), key=lambda v: sum(levels[max(0, v - 3):v + 4])))
    # A little headroom keeps the stamp's own noise from showing as grey specks.
    under = rest.point(lambda v: min(255, int(v * 255 / (paper * .94)))).convert("RGB")
    return Image.composite(under, image, tinted)


def crop_png(document, index, bbox, *, dpi=CROP_DPI, remove_red=False):
    page = document.render_clean(index, dpi=dpi)
    w, h = page.size
    box = (int(bbox[0] * w), int(bbox[1] * h), min(w, int(bbox[2] * w + .999)), min(h, int(bbox[3] * h + .999)))
    out = BytesIO()
    crop = page.crop(box)
    (_without_stamp(crop) if remove_red else crop).save(out, format="PNG", optimize=True)
    return out.getvalue()


def preview_png(page: FigurePage):
    """Page with numbered candidate frames, for choosing and checking by eye."""
    from PIL import ImageDraw
    image = page.image.convert("RGB")
    draw = ImageDraw.Draw(image)
    w, h = image.size
    for n, item in enumerate(page.candidates(), 1):
        x0, y0, x1, y1 = (v * s for v, s in zip(item["bbox"], (w, h, w, h)))
        draw.rectangle((x0, y0, x1, y1), outline=(0, 90, 255), width=3)
        draw.rectangle((x0, max(0, y0 - 22), x0 + 26, y0), fill=(0, 90, 255))
        draw.text((x0 + 9, max(0, y0 - 18)), str(n), fill="white")
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


FIGURE_KEYS = {"page", "path", "bbox", "caption", "after", "transcript", "exact", "matched", "remove_red"}


def figures_of(item):
    """Declared figures as objects. Plain strings are existing image paths."""
    rows = item.get("diagram_images") or ([item["diagram_image"]] if item.get("diagram_image") else [])
    return [r if isinstance(r, dict) else {"path": r} for r in rows] if isinstance(rows, list) else []


def resolve_figures(items, sources, input_dir, text_key):
    """Validate declared figures and move boxes to real edges. Mutates the given records."""
    from pdf_backend import PdfDocument
    paths = {s["id"]: s for s in sources}
    wanted = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue                                # The record validators report these.
        text = item.get(text_key) or item.get("question_en") or ""
        for figure in figures_of(item):
            where = f"{item.get('id')} 的图表"
            for key in ("caption", "after", "transcript"):
                if key in figure and not isinstance(figure[key], str):
                    raise ValueError(f"{where} {key} 必须是文字")
            for key in ("exact", "remove_red"):
                if key in figure and type(figure[key]) is not bool:
                    raise ValueError(f"{where} {key} 必须是 true 或 false")
            count = text.count(figure["after"]) if figure.get("after") else 1
            if count == 0:
                raise ValueError(f"{where} after 必须是题干中的原句")
            if count > 1:
                raise ValueError(f"{where} after 在题干中出现 {count} 次，请改用更长、只出现一次的原句")
            if "bbox" not in figure:
                continue
            unknown = set(figure) - FIGURE_KEYS
            if unknown:
                raise ValueError(f"{where}含未知字段：{', '.join(sorted(unknown))}")
            source = paths.get(item.get("source_id"), {})
            page = figure.get("page")
            if type(page) is not int or not 1 <= page <= (source.get("page_count") or 0):
                raise ValueError(f"{where} page 必须是题目来源 PDF 的物理页")
            if not valid_bbox(figure["bbox"]):
                raise ValueError(f"{where} bbox 必须是 [左, 上, 右, 下]，取 0 到 1 之间的页面比例")
            wanted.setdefault(source["path"], {}).setdefault(page, []).append((where, figure))
    for path, pages in wanted.items():
        with PdfDocument(input_dir / path) as document:
            for page, figures in pages.items():
                view = open_page(document, page - 1)
                for where, figure in figures:
                    figure["bbox"], figure["matched"] = view.locate(
                        figure["bbox"], exact_box=figure.get("exact") is True)
                    if view.is_blank(figure["bbox"]):
                        raise ValueError(f"{where}裁出来是空白，请核对 page 和 bbox")


_SEPARATORS = re.compile(r"[／/｜|→]")
_TRANSCRIBED = re.compile(r"[图表][^，。；]{0,8}转[录写]|转[录写](?:如下|[:：])|按「[^」]*[／/|｜]")
STEM_REPAIR = "确认题干与原卷一致时，在该题写 stem_checked，说明核对的页码和差异来源。"


def checked_reason(value):
    """A usable note names where it was checked; a bare "ok" does not."""
    return (isinstance(value, str) and len(re.sub(r"[\W_]+", "", value)) >= 12
            and bool(re.search(r"第?\s*[0-9０-９]+(?:\s*[-–~～、至到]\s*[0-9０-９]+)*\s*[页节章题小]", value)))


def _stem(item):
    return str(item.get("question_zh") or item.get("scenario") or item.get("question_en") or "")


def text_findings(items, verbatim=()):
    """Figure problems visible in the records themselves."""
    out = []
    for item in items:
        def flag(code, repair):
            out.append(dict(code=code, id=item["id"], severity="review", repair=repair))
        text = _stem(item)
        figures = figures_of(item)
        if item.get("needs_figure") is True and not re.search(r"!\[[^\]]*\]\(", text):
            if not figures:
                flag("FIGURE_MISSING", "题目依赖图表，但没有裁图。用 scripts/crop-figures.py 选出图表，写入 diagram_images。")
            elif any("bbox" not in f and not f.get("path") for f in figures):
                flag("FIGURE_NOT_CROPPED", "图表只写了页码，会显示整页。补 bbox，只保留本题的图表。")
        if ((_TRANSCRIBED.search(text) or len(_SEPARATORS.findall(text)) >= 8)
                and item["id"] not in verbatim and not checked_reason(item.get("stem_checked"))):
            flag("FIGURE_TEXT_IN_STEM", "题干里混入了表格或图的转写。题干恢复原文，表格用裁图显示，转写放到该图的 transcript。" + STEM_REPAIR)
        if any(f.get("matched") in ("unknown", "uncertain") for f in figures):
            flag("FIGURE_EDGE_UNCERTAIN", "裁图边界没有把握，或旁边有短文字没有截入。打开裁图核对："
                 "缺了刻度、名称或单位就放大 bbox 把它们框进去；确认完整后写 exact: true。")
    return out


def _plain(value):
    # PDF fonts often store look-alike radicals and full-width forms.
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value)).lower()


def _present(phrase, body):
    """The phrase occurs, or occurs with one short insertion such as an advert line."""
    if phrase in body:
        return True
    for cut in range(3, len(phrase) - 2):
        at = body.find(phrase[:cut])
        if at < 0:
            return False
        while at >= 0:
            if 0 <= body.find(phrase[cut:], at + cut, at + len(phrase) + 40):
                return True
            at = body.find(phrase[:cut], at + 1)
    return False


def _missing(text, body):
    phrases = [p for p in re.split(r"[，。；：？！、,;:?!\s（）()]+", text) if len(_plain(p)) >= 4]
    extra = [p for p in phrases if not _present(_plain(p), body)]
    return sum(len(_plain(p)) for p in phrases), sum(len(_plain(p)) for p in extra), extra


def review_stems(items, sources, input_dir):
    """Compare stems and case backgrounds with the text of their own pages.

    Returns findings and the ids whose separators are printed in the original.
    Scanned pages have no text to compare with and are skipped.
    """
    from pdf_backend import PdfDocument
    paths = {s["id"]: s for s in sources if s.get("page_count")}
    findings, verbatim, by_source = [], [], {}
    for item in items:
        for figure in figures_of(item):
            path = figure.get("path")
            if "bbox" not in figure and isinstance(path, str) and not (Path(input_dir) / path).is_file():
                findings.append(dict(code="FIGURE_FILE_MISSING", id=item["id"], severity="review",
                                     repair=f"找不到图片文件 {path}。改用 page 和 bbox 从原卷裁图。"))
        pages = [p for p in [item.get("source_page"), *(item.get("source_pages") or [])] if type(p) is int]
        if item.get("source_id") in paths and pages:
            by_source.setdefault(item["source_id"], []).append((item, pages))
    for sid, rows in by_source.items():
        texts = {}
        with PdfDocument(input_dir / paths[sid]["path"]) as document:
            for item, own in rows:
                pages = {p + d for p in own for d in (-1, 0, 1)}
                pages |= {f["page"] for f in figures_of(item) if type(f.get("page")) is int}
                for page in pages:
                    if page not in texts and 1 <= page <= len(document):
                        texts[page] = unicodedata.normalize("NFKC", document.page_text(page - 1))
                raw = "".join(texts[p] for p in sorted(pages) if p in texts)
                body, text = _plain(raw), _stem(item)
                printed = "".join(texts.get(p, "") for p in own)
                signs = len(_SEPARATORS.findall(unicodedata.normalize("NFKC", text)))
                total, missing, extra = _missing(text, body)
                if signs and len(_SEPARATORS.findall(printed)) >= signs and not missing:
                    verbatim.append(item["id"])
                if _TRANSCRIBED.search(text) and not signs and not missing:
                    verbatim.append(item["id"])
                english = item.get("question_en")
                if isinstance(english, str) and english.strip():
                    whole, lost, _ = _missing(english, body)
                    if whole and lost <= .2 * whole:
                        continue                    # The original is kept beside its translation.
                # Other text of the same item tells an invented stem from an unreadable page.
                known = [_plain(str(o.get("text") or "")) for o in item.get("options") or [] if isinstance(o, dict)]
                known += [_plain(p) for q in item.get("sub_questions") or [] if isinstance(q, dict)
                          for p in re.split(r"[，。；：？！\s]+", str(q.get("question") or q.get("prompt") or ""))]
                readable = missing < .85 * total or sum(len(o) >= 3 and o in body for o in known) >= 2
                if "scenario" in item:              # A background is long enough to compare by size.
                    readable = readable or len(_plain(printed)) >= .8 * total
                # A changed figure alters the question however short the phrase is.
                number = missing < .5 * total and any(re.search(r"[0-9]", _plain(p)) for p in extra)
                if total and (missing > .2 * total and readable or number) and not checked_reason(item.get("stem_checked")):
                    findings.append(dict(code="STEM_NOT_ORIGINAL", id=item["id"], severity="review", phrases=extra[:6],
                                         repair="题干或案例背景中有原页查不到的内容。逐字恢复原文；补充的数据、提示和推导移到解析。" + STEM_REPAIR))
    return dict(findings=findings, verbatim=sorted(set(verbatim)),
                checked=sorted(i["id"] for i in items if checked_reason(i.get("stem_checked"))))
