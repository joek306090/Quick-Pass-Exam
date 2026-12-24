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
from figure_crop import crop_png, open_page, resolve_figures, review_stems, text_findings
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
    page = out.read_text()
    assert "stemWithFigures" in page
    # The later pass that formats plain stems must not print a placed stem again.
    assert "if(para&&!(q.stem_figures||[]).length)" in page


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
    assert review_stems([question()], SOURCES, paper[0])["findings"] == []
    hinted = question(question_zh=STEM + " The earliest finish of project C is day six.")
    [found] = review_stems([hinted], SOURCES, paper[0])["findings"]
    assert found["code"] == "STEM_NOT_ORIGINAL" and "earliest" in found["phrases"]


def test_command_lists_and_exports(paper, tmp_path):
    run = subprocess.run([sys.executable, str(ROOT / "scripts/crop-figures.py"), str(paper[0] / "bank.pdf"),
                          "--pages", "1,4", "--out", str(tmp_path)], capture_output=True, text=True)
    rows = json.loads(run.stdout)
    assert [r["page"] for r in rows] == [1, 1, 4] and rows[2]["figure"] is None
    assert all(Path(r["crop"]).is_file() for r in rows[:2]) and (tmp_path / "page-1.png").is_file()


def page_of(tmp_path, draw, name="p.pdf", crop=None):
    c = canvas.Canvas(str(tmp_path / name), pagesize=(W, H))
    if crop:
        c.setCropBox(crop)
    draw(c)
    c.showPage(); c.save()
    return tmp_path / name


def located(path, box):
    with PdfDocument(path) as document:
        view = open_page(document, 0)
        got, kind = view.locate([box[0] / W, box[1] / H, box[2] / W, box[3] / H])
        return [got[0] * W, got[1] * H, got[2] * W, got[3] * H], kind, view


def test_solid_red_print_belongs_to_the_figure_and_pale_stamps_do_not(tmp_path):
    def draw(c):
        grid(c, 60, 150, 4, 5)
        c.setStrokeColorRGB(.85, 0, 0); c.setFillColorRGB(.85, 0, 0)
        c.line(60, H - 270, 340, H - 270)
        for i in range(5):
            c.line(60 + i * 70, H - 250, 60 + i * 70, H - 270)
        c.setFillColorRGB(1, .6, .6); c.setFont("Helvetica", 40)
        c.drawString(320, H - 230, "ADVERT")
    got, kind, _ = located(page_of(tmp_path, draw), [60, 150, 340, 270])
    assert kind == "table" and 270 <= got[3] < 277 and got[2] < 347


@pytest.mark.parametrize("gap", [4, 8, 10])
def test_axis_values_are_kept(tmp_path, gap):
    def draw(c):
        c.line(100, H - 160, 100, H - 320); c.line(100, H - 320, 400, H - 320)
        for i in range(9):
            c.line(100 + i * 30, H - (320 - i * i * 1.3), 130 + i * 30, H - (320 - (i + 1) ** 2 * 1.3))
        for i in range(10):
            c.drawString(97 + i * 30, H - 328 - gap, str(i))
    got, _, _ = located(page_of(tmp_path, draw), [95, 155, 405, 325])
    assert got[3] >= 328 + gap


def test_nearby_short_text_is_reported_until_the_caller_frames_it(tmp_path):
    def draw(c):
        for i, (s, n) in enumerate([(0, 60), (60, 90), (60, 40), (150, 70)]):
            c.rect(140 + s, H - 184 - i * 28, n, 14, fill=1)
            c.drawString(75, H - 181 - i * 28, f"Act{i}")
        c.line(140, H - 160, 140, H - 285); c.line(140, H - 285, 380, H - 285)
    path = page_of(tmp_path, draw)
    _, kind, view = located(path, [138, 158, 382, 287])
    assert kind == "uncertain" and view.candidates()[0]["check"]
    got, kind, _ = located(path, [70, 155, 385, 290])
    assert kind == "drawing" and got[0] <= 75
    again, same, _ = located(path, got)
    assert same == "drawing" and max(abs(a - b) for a, b in zip(again, got)) < 1


def test_tables_side_by_side_stay_apart(tmp_path):
    def draw(c):
        grid(c, 60, 150, 3, 5); grid(c, 276, 150, 3, 5)
    got, kind, view = located(page_of(tmp_path, draw), [60, 150, 270, 250])
    assert kind == "table" and got[2] < 276 and len(view.candidates()) == 2


def test_pasted_picture_is_exact_when_the_visible_page_is_offset(tmp_path):
    picture = Image.new("RGB", (600, 300), "white")
    draw = ImageDraw.Draw(picture)
    for i in range(4):
        for j in range(6):
            draw.text((20 + j * 98, 15 + i * 72), f"v{i}{j}", fill="black", font_size=26)
    path = page_of(tmp_path, lambda c: c.drawImage(ImageReader(picture), 100, H - 330, 300, 150), crop=(30, 40, 565, 802))
    with PdfDocument(path) as document:
        [found] = open_page(document, 0).candidates()
    want = [70 / 535, 140 / 762, 370 / 535, 290 / 762]
    assert max(abs(a - b) for a, b in zip(found["bbox"], want)) < .003


def test_a_slightly_skewed_scan_is_not_a_watermark(tmp_path):
    picture = Image.new("RGB", (600, 300), "white")
    draw = ImageDraw.Draw(picture)
    for i in range(6):
        draw.line((0, 2 + i * 59, 599, 2 + i * 59), fill="black", width=3)
    def page(c):
        c.translate(60, H - 330); c.rotate(4); c.drawImage(ImageReader(picture), 0, 0, 300, 150)
    from io import BytesIO
    with PdfDocument(page_of(tmp_path, page)) as document:
        assert Image.open(BytesIO(crop_png(document, 0, [.08, .18, .61, .4]))).convert("L").getextrema()[0] < 60


def test_repeated_anchor_blank_crop_and_wrong_types_are_refused(paper):
    q = question(question_zh=STEM + " " + STEM)
    with pytest.raises(ValueError, match="出现 2 次"):
        resolve_figures([q], SOURCES, paper[0], "question_zh")
    q = question(); q["diagram_images"][0].update(bbox=[.1, .7, .5, .8], page=2, exact=True)
    with pytest.raises(ValueError, match="空白"):
        resolve_figures([q], SOURCES, paper[0], "question_zh")
    for change in ({"exact": "true"}, {"remove_red": 1}):
        q = question(); q["diagram_images"][0].update(change)
        with pytest.raises(ValueError, match="true 或 false"):
            resolve_figures([q], SOURCES, paper[0], "question_zh")
    q = question(diagram_images=[{"path": "a.png", "after": 5}])
    with pytest.raises(ValueError, match="after 必须是文字"):
        resolve_figures([q], SOURCES, paper[0], "question_zh")


def stems(monkeypatch, printed, **item):
    class Fake:
        def __init__(self, path): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def __len__(self): return 1
        def page_text(self, index): return printed
    monkeypatch.setattr("pdf_backend.PdfDocument", Fake)
    row = {"id": "q", "source_id": "b", "source_page": 1, **item}
    r = review_stems([row], [{"id": "b", "path": "b.pdf", "page_count": 1}], Path("."))
    return [f["code"] for f in r["findings"] + text_findings([row], r["verbatim"])]


def test_faithful_stems_pass(monkeypatch):
    text = "项目经理在项目工作开始前应当首先完成立项工作并自行组织人员"
    assert stems(monkeypatch, text.replace("工", "⼯").replace("目", "⽬"), question_zh=text) == []
    assert stems(monkeypatch, "某项目ＢＡＣ为１００万元，ＥＶ为６０万元", question_zh="某项目BAC为100万元，EV为60万元") == []
    assert stems(monkeypatch, "某公司任命小张\n公众号免费领资料\n为项目经理负责管理工作", question_zh="某公司任命小张为项目经理负责管理工作") == []
    paths = "共有三条路径：A→B→D→G、A→C→E→G、A→C→F→G，关键路径是（ ）。"
    assert stems(monkeypatch, paths, question_zh=paths) == []
    voice = "系统将录音自动转录为文本后再做情感分析"
    assert stems(monkeypatch, voice, question_zh=voice) == []
    english = "The process of formalizing acceptance of the completed deliverables"
    assert stems(monkeypatch, english, question_zh="正式验收已完成可交付成果的过程", question_en=english) == []


def test_altered_stems_and_backgrounds_are_reported(monkeypatch):
    printed = "某项目的完工预算为一百万元，实际成本为75万元，挣值为60万元，则该项目的绩效状况是"
    assert stems(monkeypatch, printed, question_zh=printed.replace("75", "57")) == ["STEM_NOT_ORIGINAL"]
    assert stems(monkeypatch, printed, scenario="完全编造的案例背景，与原卷没有任何关系，丙最早完成于第六天。",
                 source_pages=[1]) == ["STEM_NOT_ORIGINAL"]
    wrong = printed + "，图中丙最早完成于第六天，丁最早完成于第十天"
    assert stems(monkeypatch, printed, question_zh=wrong) == ["STEM_NOT_ORIGINAL"]
    assert stems(monkeypatch, printed, question_zh=wrong, stem_checked="已核对") == ["STEM_NOT_ORIGINAL"]
    assert stems(monkeypatch, printed, question_zh=wrong, stem_checked="已对照原卷第 3 页图像，文字层缺少最后一行") == []
    # Table text is on the page, but the separators were added by the writer.
    assert stems(monkeypatch, "甲16无乙3甲丙8乙丁17丙", question_zh="甲／16／无，乙／3／甲，丙／8／乙，丁／17／丙") == ["FIGURE_TEXT_IN_STEM"]
    assert stems(monkeypatch, printed, question_zh=printed, diagram_images=["none.png"]) == ["FIGURE_FILE_MISSING"]
