"""Figure cropping on synthetic pages whose true edges are known."""
import json
from pathlib import Path
import random
import subprocess
import sys

import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_crop
from figure_crop import crop_png, open_page, resolve_figures, stem_findings, text_findings
from pdf_backend import PdfDocument
from renderer import render_package

W, H = 595, 842
STEM = "Data for each project are shown in the table below."


def lines(c, top, count=3):
    for i in range(count):
        c.drawString(60, H - top - i * 16, "This sentence is running text of the question and must stay out.")


def grid(c, x, top, cols, rows, cw=70, rh=20, shade=0):
    c.setStrokeGray(shade)
    for i in range(cols + 1):
        c.line(x + i * cw, H - top, x + i * cw, H - top - rows * rh)
    for i in range(rows + 1):
        c.line(x, H - top - i * rh, x + cols * cw, H - top - i * rh)
    for i in range(cols):
        for j in range(rows):
            c.drawString(x + i * cw + 8, H - top - j * rh - 14, f"{i}{j}")
    return [x / W, top / H, (x + cols * cw) / W, (top + rows * rh) / H]


@pytest.fixture(scope="module")
def paper(tmp_path_factory):
    folder = tmp_path_factory.mktemp("paper")
    c = canvas.Canvas(str(folder / "bank.pdf"), pagesize=(W, H))
    truth = {}
    # 1: two ruled tables, the second with pale rules, tight text around both.
    c.drawString(60, H - 80, STEM)
    truth["dark"] = (1, grid(c, 60, 92, 4, 5))
    lines(c, 206)
    truth["pale"] = (1, grid(c, 60, 300, 5, 4, shade=.82))
    lines(c, 396)
    c.showPage()
    # 2: a network whose outer labels do not touch any stroke.
    lines(c, 80)
    points = {"V1": (110, 300), "V2": (230, 220), "V3": (230, 380), "V4": (380, 300)}
    for a, b in (("V1", "V2"), ("V1", "V3"), ("V2", "V4"), ("V3", "V4"), ("V2", "V3")):
        c.line(points[a][0], H - points[a][1], points[b][0], H - points[b][1])
    for name, (x, y) in points.items():
        c.drawString(x - 20 if name == "V1" else x + 5, H - y + (6 if name == "V2" else -12 if name == "V3" else -3), name)
    lines(c, 420)
    truth["network"] = (2, [90 / W, 205 / H, 397 / W, 393 / H])
    c.showPage()
    # 3: a pasted picture under a tilted watermark.
    picture = Image.new("RGB", (900, 420), "white")
    draw = ImageDraw.Draw(picture)
    for i in range(6):
        draw.line((0, 10 + i * 80, 899, 10 + i * 80), fill="black", width=3)
        draw.line((3 + i * 178, 10, 3 + i * 178, 410), fill="black", width=3)
    lines(c, 80)
    c.drawImage(ImageReader(picture), 60, H - 340, 300, 140)
    truth["picture"] = (3, [60 / W, 200 / H, 360 / W, 340 / H])
    c.saveState(); c.translate(150, H - 380); c.rotate(35)
    c.drawImage(ImageReader(Image.new("RGB", (300, 60), (200, 200, 200))), 0, 0, 300, 60)
    c.restoreState()
    c.showPage()
    # 4: text only.
    lines(c, 80, 20)
    c.showPage(); c.save()
    return folder, truth


@pytest.mark.parametrize("name", ["dark", "pale", "network", "picture"])
def test_rough_boxes_move_to_the_real_edges(paper, name):
    folder, truth = paper
    page, box = truth[name]
    with PdfDocument(folder / "bank.pdf") as document:
        view = open_page(document, page - 1)
        rng, (w, h) = random.Random(3), (box[2] - box[0], box[3] - box[1])
        for _ in range(60):
            hint = [min(1, max(0, v + rng.uniform(-.18, .18) * s)) for v, s in zip(box, (w, h, w, h))]
            got, kind = view.locate(hint)
            assert kind != "unknown"
            assert got[0] <= box[0] + .002 and got[1] <= box[1] + .002, "cut off"
            assert got[2] >= box[2] - .002 and got[3] >= box[3] - .002, "cut off"
            assert max(abs(a - b) for a, b in zip(got, box)) < .018, "took in neighbouring text"
        assert view.locate(got)[0] == got


def test_text_only_page_has_no_figures_and_unknown_is_reported(paper):
    folder, _ = paper
    with PdfDocument(folder / "bank.pdf") as document:
        view = open_page(document, 3)
        assert view.candidates() == []
        assert view.locate([.1, .1, .6, .2])[1] == "unknown"
        assert view.locate([.1, .1, .6, .2], exact_box=True) == ([.1, .1, .6, .2], "manual")
    item = {"id": "q", "question_zh": "x", "needs_figure": True, "diagram_images": [{"page": 1, "bbox": [0, 0, 1, 1], "matched": "unknown"}]}
    assert [f["code"] for f in text_findings([item])] == ["FIGURE_EDGE_UNCERTAIN"]


def test_watermark_is_left_out_of_the_crop_and_the_file_is_untouched(paper):
    folder, truth = paper
    before = (folder / "bank.pdf").read_bytes()
    with PdfDocument(folder / "bank.pdf") as document:
        from io import BytesIO
        clean = Image.open(BytesIO(crop_png(document, 2, [.2, .3, .7, .6]))).convert("L")
        # Smoothed letters have a few such greys; the 300 x 60 pt watermark would add thousands.
        assert sum(clean.histogram()[190:210]) < .005 * clean.width * clean.height
    assert (folder / "bank.pdf").read_bytes() == before


def test_red_overprint_is_removed_only_on_request():
    base = Image.new("RGB", (200, 80), "white")
    draw = ImageDraw.Draw(base)
    draw.rectangle((90, 0, 100, 79), fill="black")
    printed = Image.blend(base, Image.new("RGB", base.size, (255, 0, 0)), .5)
    base.paste(printed.crop((0, 20, 200, 60)), (0, 20))
    cleaned = figure_crop._without_stamp(base)
    assert cleaned.getpixel((95, 40)) == (0, 0, 0)          # print survives
    assert min(cleaned.getpixel((20, 40))) > 245            # stamp is gone


SOURCES = [{"id": "bank", "role": "question_bank", "path": "bank.pdf", "page_count": 4}]


def question(**extra):
    return {"id": "q1", "source_id": "bank", "source_page": 1, "question_zh": STEM + " Choose one.", "needs_figure": True,
            "options": [{"label": "A", "text": "1", "is_correct": True}, {"label": "B", "text": "2"}], "concept_ids": [],
            "diagram_images": [{"page": 1, "bbox": [.08, .1, .6, .25], "after": STEM, "caption": "Data"}], **extra}


def test_package_shows_the_crop_at_its_place(paper, tmp_path):
    folder, truth = paper
    q = question()
    resolve_figures([q], SOURCES, folder, "question_zh")
    assert q["diagram_images"][0]["matched"] == "table"
    q["source_file"] = "bank.pdf"
    out = render_package([q], [], tmp_path / "web", input_dir=folder)
    asset = json.loads((out.parent / "question-assets.json").read_text())["q1"]
    [figure] = asset["stem_figures"]
    assert figure["after"] == STEM and asset["diagram_assets"] == [figure["asset"]]
    with Image.open(out.parent / figure["asset"]) as image:
        box = truth["dark"][1]
        assert abs(image.width / image.height - (box[2] - box[0]) * W / ((box[3] - box[1]) * H)) < .12
    assert "stemWithFigures" in out.read_text()


@pytest.mark.parametrize("change,message", [
    ({"page": 9}, "物理页"), ({"bbox": [0, 0, 2, 1]}, "bbox"), ({"bbox": [.5, .5, .4, .6]}, "bbox"),
    ({"after": "not in the stem"}, "原句"), ({"colour": "red"}, "未知字段"), ({"caption": 3}, "caption")])
def test_invalid_figures_are_refused(paper, change, message):
    q = question()
    q["diagram_images"][0].update(change)
    with pytest.raises(ValueError, match=message):
        resolve_figures([q], SOURCES, paper[0], "question_zh")


def test_findings_name_the_visible_problem(paper):
    codes = lambda q: [f["code"] for f in text_findings([q])]
    assert codes(question()) == []
    assert codes(question(diagram_images=[])) == ["FIGURE_MISSING"]
    assert codes(question(diagram_images=[{"page": 1}])) == ["FIGURE_NOT_CROPPED"]
    assert codes(question(question_zh="A／16／无，B／3／A，C／8／B，D／17／C，E／10／D")) == ["FIGURE_TEXT_IN_STEM"]
    assert codes(question(needs_figure=False, diagram_images=[])) == []
    assert stem_findings([question()], SOURCES, paper[0]) == []
    hinted = question(question_zh=STEM + " The earliest finish of project C is day six.")
    [found] = stem_findings([hinted], SOURCES, paper[0])
    assert found["code"] == "STEM_NOT_ORIGINAL" and "earliest" in found["phrases"]


def test_command_lists_and_exports(paper, tmp_path):
    run = subprocess.run([sys.executable, str(ROOT / "scripts/crop-figures.py"), str(paper[0] / "bank.pdf"),
                          "--pages", "1,4", "--out", str(tmp_path)], capture_output=True, text=True)
    rows = json.loads(run.stdout)
    assert [r["page"] for r in rows] == [1, 1, 4] and rows[2]["figure"] is None
    assert all(Path(r["crop"]).is_file() for r in rows[:2]) and (tmp_path / "page-1.png").is_file()
