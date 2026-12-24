"""Small permissive-license PDF adapter used by the standalone package."""
from __future__ import annotations

from collections import Counter
from io import BytesIO
import math
from pathlib import Path


class PdfBackendUnavailable(ImportError):
    """Raised when optional PDF rendering dependencies are not installed."""


def _pdfium():
    try:
        import pypdfium2
    except ImportError as exc:  # pragma: no cover - depends on optional extras
        raise PdfBackendUnavailable(
            "PDF 处理需要 pypdfium2 和 Pillow；请安装 requirements-import.txt"
        ) from exc
    return pypdfium2


class PdfDocument:
    """Context-managed page count, text extraction and PNG rendering."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._document = _pdfium().PdfDocument(str(self.path))

    def __enter__(self) -> "PdfDocument":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def close(self) -> None:
        document = self._document
        if document is not None:
            document.close()
            self._document = None

    def __len__(self) -> int:
        if self._document is None:
            raise RuntimeError("PDF 文档已关闭")
        return len(self._document)

    def page_text(self, index: int) -> str:
        """Extract native text without rasterizing the page."""
        if self._document is None:
            raise RuntimeError("PDF 文档已关闭")
        page = self._document[index]
        try:
            text = page.get_textpage()
            try:
                return text.get_text_range() or ""
            finally:
                text.close()
        finally:
            page.close()

    def read_page(self, index: int, *, dpi: int) -> tuple[bytes, str]:
        """Return a zero-based physical page as PNG bytes and native text."""
        if self._document is None:
            raise RuntimeError("PDF 文档已关闭")
        page = self._document[index]
        text_page = bitmap = image = None
        try:
            text_page = page.get_textpage()
            native_text = text_page.get_text_range() or ""
            bitmap = page.render(scale=dpi / 72)
            image = bitmap.to_pil()
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            return buffer.getvalue(), native_text
        finally:
            if image is not None:
                image.close()
            if bitmap is not None:
                bitmap.close()
            if text_page is not None:
                text_page.close()
            page.close()

    @staticmethod
    def _drop_watermarks(page) -> None:
        """Remove tilted overlay images in memory. The file itself is never written.

        A slightly skewed picture is a scan, not a watermark, unless it is tiled.
        """
        raw = _pdfium().raw
        tilted = []
        for item in list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=1)):
            a, b, c, d, _, _ = item.get_matrix().get()
            angle = math.degrees(math.atan2(b, a)) % 90
            angle = min(angle, 90 - angle)          # Quarter turns are ordinary images.
            if angle > 2:
                tilted.append((item, angle, tuple(round(v) for v in (a, b, c, d))))
        copies = Counter(key for _, _, key in tilted)
        for item, angle, key in tilted:
            if angle >= 10 or copies[key] >= 3:
                page.remove_obj(item)

    @staticmethod
    def _origin(page) -> tuple[float, float]:
        """Lower-left corner of the visible page in the coordinates of its objects."""
        media, crop = page.get_mediabox(), page.get_cropbox()
        return max(media[0], crop[0]), max(media[1], crop[1])

    def render_clean(self, index: int, *, dpi: int):
        """Page image without tilted watermarks, for cropping figures."""
        if self._document is None:
            raise RuntimeError("PDF 文档已关闭")
        page = self._document[index]
        try:
            self._drop_watermarks(page)
            bitmap = page.render(scale=dpi / 72)
            image = bitmap.to_pil().convert("RGB")
            bitmap.close()
            return image
        finally:
            page.close()

    def layout(self, index: int, *, dpi: int):
        """Rendered page, embedded image boxes in its pixels, page height in points."""
        if self._document is None:
            raise RuntimeError("PDF 文档已关闭")
        raw = _pdfium().raw
        page = self._document[index]
        try:
            width, height = page.get_size()
            scale = dpi / 72
            self._drop_watermarks(page)
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil().convert("RGB")
            bitmap.close()
            boxes = []
            for item in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
                a, b, c, d, _, _ = item.get_matrix().get()
                # Tilted images are watermarks. Rotated pages use ink instead.
                if page.get_rotation() or abs(b) + abs(c) > .02 * (abs(a) + abs(d)):
                    continue
                left, bottom, right, top = item.get_bounds()
                corners = [(left, bottom), (left, top), (right, bottom), (right, top)]
                parent = item.container
                while parent is not None:       # Nested images use their form's coordinates.
                    a, b, c, d, e, f = parent.get_matrix().get()
                    corners = [(a * x + c * y + e, b * x + d * y + f) for x, y in corners]
                    parent = parent.container
                x0, y0 = self._origin(page)
                left, right = min(x for x, _ in corners) - x0, max(x for x, _ in corners) - x0
                bottom, top = min(y for _, y in corners) - y0, max(y for _, y in corners) - y0
                left, right = max(0, left), min(width, right)
                bottom, top = max(0, bottom), min(height, top)
                if right > left and top > bottom:
                    boxes.append([left * scale, (height - top) * scale, right * scale, (height - bottom) * scale])
            return image, boxes, height
        finally:
            page.close()

    def render_page(self, index: int, *, dpi: int) -> bytes:
        png, _ = self.read_page(index, dpi=dpi)
        return png


def physical_page_count(path: Path | str) -> int:
    with PdfDocument(path) as document:
        return len(document)
