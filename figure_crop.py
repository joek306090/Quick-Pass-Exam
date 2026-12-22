"""Locate tables and drawings on an exam page and crop them to their real edges.

No model and no guessing about meaning: regions come from embedded images, ruled
lines and connected ink. The caller decides which region belongs to a question.
Boxes are fractions of the page, [left, top, right, bottom], origin at top left.
"""
from __future__ import annotations

from io import BytesIO
import re

DPI = 144
_INK = 150          # Text and drawn strokes. Grey watermarks stay lighter.
_RULE = 226         # Faint table rules, accepted only as long straight runs.
CROP_DPI = 220


def _masks(image):
    """Dark-ink and faint-rule masks. Red is ignored: it is stamped advertising."""
    from PIL import ImageChops
    rgb = image.convert("RGB")
    red, green, blue = rgb.split()
    stamp = ImageChops.subtract(red, ImageChops.lighter(green, blue)).point(lambda v: 255 if v > 45 else 0)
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
    crossed = [g for g in grids if any(_near(b, g, .8 * unit) and _overlap(b, g) < .8 * _area(b)
                                      and _overlap(b, g) < .8 * _area(_union(b, g)) for b in strokes)]
    grids = [g for g in grids if g not in crossed]
    strokes = [b for b in strokes if not any(_overlap(b, g) > .5 * _area(b) for g in grids)] + crossed
    drawings = [b for b in _merge(strokes, 2.2 * unit)
                if b[2] - b[0] > 8 * unit and b[3] - b[1] > 3 * unit]
    regions = [(b, "table", False) for b in grids]
    regions += [(_with_labels(b, parts, unit), "drawing", False) for b in drawings]
    out = []
    for box in _merge([list(b) for b in embedded], 1.5):
        w, h = box[2] - box[0], box[3] - box[1]
        if h < 2.2 * unit or w < 5 * unit or _area(box) > .85 * width * height:
            continue                            # Text drawn as an image, icons, full-page scans.
        inside = [r for r in regions if _overlap(r[0], box) > .8 * _area(r[0])]
        marks = [p for p in parts if _area(p) > 6 and _overlap(p, box) > .5 * _area(p)]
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

    def candidates(self):
        return [{"bbox": self._fraction(_padded(b, self.parts, self.unit, self.image.size, exact)), "kind": kind}
                for b, kind, exact in self.regions]

    def locate(self, bbox, *, exact_box=False):
        """Final box for a requested one, plus what it was matched to."""
        if exact_box:
            return list(bbox), "manual"
        w, h = self.image.size
        hint = [v * s for v, s in zip(bbox, (w, h, w, h))]
        box, kind, exact = snap(hint, self.regions, self.parts, self.unit, (w, h))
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
    """Validate figure boxes and move them to real edges. Mutates the given records."""
    from pdf_backend import PdfDocument
    paths = {s["id"]: s for s in sources}
    wanted = {}
    for item in items:
        text = item.get(text_key) or ""
        for figure in figures_of(item):
            where = f"{item['id']} 的图表"
            if "bbox" not in figure:
                if figure.get("after") and figure["after"] not in text:
                    raise ValueError(f"{where} after 必须是题干中的原句")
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
            for key in ("caption", "after", "transcript"):
                if key in figure and not isinstance(figure[key], str):
                    raise ValueError(f"{where} {key} 必须是文字")
            if figure.get("after") and figure["after"] not in text:
                raise ValueError(f"{where} after 必须是题干中的原句")
            wanted.setdefault(source["path"], {}).setdefault(page, []).append(figure)
    for path, pages in wanted.items():
        with PdfDocument(input_dir / path) as document:
            for page, figures in pages.items():
                view = open_page(document, page - 1)
                for figure in figures:
                    figure["bbox"], figure["matched"] = view.locate(
                        figure["bbox"], exact_box=figure.get("exact") is True)


_SEPARATORS = re.compile(r"[／｜|→]")


def text_findings(items):
    """Figure problems visible in the records themselves."""
    out = []
    for item in items:
        def flag(code, repair):
            out.append(dict(code=code, id=item["id"], severity="review", repair=repair))
        text = str(item.get("question_zh") or item.get("scenario") or "")
        figures = figures_of(item)
        if item.get("needs_figure") is True and not re.search(r"!\[[^\]]*\]\(", text):
            if not figures:
                flag("FIGURE_MISSING", "题目依赖图表，但没有裁图。用 scripts/crop-figures.py 选出图表，写入 diagram_images。")
            elif any("bbox" not in f and not f.get("path") for f in figures):
                flag("FIGURE_NOT_CROPPED", "图表只写了页码，会显示整页。补 bbox，只保留本题的图表。")
        if "转录" in text or len(_SEPARATORS.findall(text)) >= 8:
            flag("FIGURE_TEXT_IN_STEM", "题干里混入了表格或图的转写。题干恢复原文，表格用裁图显示，转写放到该图的 transcript。")
        if any(f.get("matched") == "unknown" for f in figures):
            flag("FIGURE_EDGE_UNCERTAIN", "没有识别到表格或图形的边界。查看裁图是否完整；确认后写 exact: true。")
    return out


def stem_findings(items, sources, input_dir):
    """Phrases in a stem that the source page's own text does not contain."""
    from pdf_backend import PdfDocument

    def plain(value):
        return re.sub(r"[\W_]+", "", value).lower()
    paths = {s["id"]: s for s in sources if s.get("page_count")}
    out, by_source = [], {}
    for item in items:
        if item.get("source_id") in paths and type(item.get("source_page")) is int:
            by_source.setdefault(item["source_id"], []).append(item)
    for sid, rows in by_source.items():
        texts = {}
        with PdfDocument(input_dir / paths[sid]["path"]) as document:
            for item in rows:
                pages = {item["source_page"] + d for d in (-1, 0, 1)}
                pages |= {f["page"] for f in figures_of(item) if type(f.get("page")) is int}
                body = ""
                for page in sorted(p for p in pages if 1 <= p <= len(document)):
                    if page not in texts:
                        texts[page] = plain(document.page_text(page - 1))
                    body += texts[page]
                phrases = [p for p in re.split(r"[，。；：？！、,;:?!\s（）()]+", str(item.get("question_zh") or "")) if len(plain(p)) >= 4]
                total = sum(len(plain(p)) for p in phrases)
                extra = [p for p in phrases if plain(p) not in body]
                missing = sum(len(plain(p)) for p in extra)
                # Scanned pages have no text to compare with; the options tell them apart.
                options = [plain(str(o.get("text") or "")) for o in item.get("options") or [] if isinstance(o, dict)]
                readable = missing < .85 * total or sum(len(o) >= 3 and o in body for o in options) >= 2
                if total and missing > .2 * total and readable:
                    out.append(dict(code="STEM_NOT_ORIGINAL", id=item["id"], severity="review", phrases=extra[:6],
                                    repair="题干中有原页查不到的内容。逐字恢复原题；补充的数据、提示和推导移到解析。"))
    return out
