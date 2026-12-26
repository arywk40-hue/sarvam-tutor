"""PDF -> located text blocks per page, and sentences that can be cited by number.

Extraction is adapted from the earlier project's backend/app/ingest/pdf.py (see REUSED.md).
Coordinates are PDF points with the origin at the page's top-left, the same as PDF.js.
"""

import functools
import re
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

import pymupdf

from app.errors import AppError

BBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class Block:
    text: str
    bbox: BBox


@dataclass(frozen=True)
class Page:
    number: int  # 1-based
    blocks: tuple[Block, ...]
    scanned: bool = False  # an image without a text layer

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)

    @property
    def words(self) -> int:
        return len(self.text.split())


_MUPDF = threading.RLock()


def one_at_a_time[**P, R](job: Callable[P, R]) -> Callable[P, R]:
    """PyMuPDF must not run in two threads at once, and every upload has its own thread."""
    @functools.wraps(job)
    def locked(*args: P.args, **kwargs: P.kwargs) -> R:
        with _MUPDF:
            return job(*args, **kwargs)
    return locked


def _clean(text: str) -> str:
    text = re.sub(r"-\n(?=[a-z])", "", text)  # hyphenated line breaks
    return re.sub(r"\s+", " ", text).strip()


def _valid(b: BBox) -> bool:
    return all(x == x and abs(x) < 1e6 for x in b) and b[2] > b[0] and b[3] > b[1]


@one_at_a_time
def extract_pages(data: bytes, max_pages: int) -> list[Page]:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001 - PyMuPDF raises several types for damaged files
        raise AppError(422, "bad_pdf", "This file could not be opened as a PDF.") from e
    with doc:
        if doc.needs_pass:
            raise AppError(422, "encrypted_pdf", "This PDF is password-protected. Upload an unlocked copy.")
        if doc.page_count > max_pages:
            raise AppError(422, "too_many_pages", f"This PDF has {doc.page_count} pages. The limit is {max_pages}.")
        try:
            pages = [_page(p) for p in doc]
        except Exception as e:  # noqa: BLE001
            raise AppError(422, "bad_pdf", "The text in this PDF could not be read.") from e
    if not any(p.blocks or p.scanned for p in pages):
        raise AppError(422, "no_text", "This PDF has no text or scanned pages to read.")
    return pages


def _page(page: pymupdf.Page) -> Page:
    found = [(text.strip(), (x0, y0, x1, y1)) for x0, y0, x1, y1, text, _no, kind in page.get_text("blocks", sort=True) if kind == 0]
    found = _join_lines([(text, box) for text, box in found if text and _valid(box)], page.rect.width)
    blocks = [Block(text, box) for raw, box in found if (text := _clean(raw))]
    return Page(page.number + 1, tuple(blocks), scanned=not blocks and bool(page.get_images()))


ENDS = re.compile(r"[.!?:;\u0964]['\")\]\u2019\u201d]*$")
ITEM = re.compile(r"[^\w\s\"'\u2018\u201c(\[]|\(?\w{1,3}[.)]\s")  # a bullet, "2." or "(b)"


def _join_lines(blocks: list[tuple[str, BBox]], width: float) -> list[tuple[str, BBox]]:
    """Some PDFs, such as web pages saved as PDF, give every line as its own block, which cuts sentences in half.

    A line joins the one above only if that one is full width and its sentence isn't finished, so headings and lists stay apart.
    """
    out: list[tuple[str, BBox]] = []
    last: BBox | None = None  # the box of the block added last, before joining
    tall = 0.0
    for text, box in blocks:
        height = (box[3] - box[1]) / (text.count("\n") + 1)
        if last and abs(box[0] - last[0]) < height / 2 and abs(height - tall) < height / 5 and -height / 2 < box[1] - last[3] < height:
            edge = max(b[2] for _, b in blocks if abs(b[0] - box[0]) < height / 2)
            full = last[2] - last[0] > max(width / 2, .85 * (edge - last[0]))
            above, whole = out[-1]
            if full and not ENDS.search(above) and not ITEM.match(text):
                out[-1] = (f"{above}\n{text}", (min(whole[0], box[0]), whole[1], max(whole[2], box[2]), max(whole[3], box[3])))
                last, tall = box, height
                continue
        out.append((text, box))
        last, tall = box, height
    return out


@dataclass(frozen=True)
class Passage:
    page: int
    text: str
    bbox: BBox
    context: str  # the whole block, which is also what gets highlighted


def passages(page: Page) -> list[Passage]:
    """The page as sentences, each with the box of the block it came from. A cited passage is the page's own text."""
    return [Passage(page.number, part, block.bbox, block.text) for block in page.blocks
            for part in re.split(r"(?<=[.!?\u0964])\s+(?=\S)", block.text) if part.strip()]


_LOOSE = re.compile(r"[\s\-\u00ad]+")  # line breaks and hyphens differ between the page and our clean text


def _tight(text: str) -> str:
    return _LOOSE.sub("", unicodedata.normalize("NFKC", text))  # some fonts write "fi" as one letter


@one_at_a_time
def lines_of(data: bytes, number: int, block: BBox, sentence: str) -> list[BBox]:
    """The lines on the page that hold one sentence of a block. The whole block when they cannot be found, as on a scan."""
    wanted = _tight(sentence)
    if not wanted:
        return [block]
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        x0, y0, x1, y1 = block
        words = [w for w in doc[number - 1].get_text("words")
                 if x0 - 1 <= (w[0] + w[2]) / 2 <= x1 + 1 and y0 - 1 <= (w[1] + w[3]) / 2 <= y1 + 1]
    text, ends = "", []
    for w in words:
        text += _tight(w[4])
        ends.append(len(text))
    start = text.find(wanted)
    if start < 0:
        return [block]
    lines: dict[tuple[int, int], BBox] = {}
    begin = 0
    for w, end in zip(words, ends, strict=True):
        if begin < start + len(wanted) and end > start:
            old = lines.get((w[5], w[6]))
            lines[w[5], w[6]] = (min(old[0], w[0]), min(old[1], w[1]), max(old[2], w[2]), max(old[3], w[3])) if old else (w[0], w[1], w[2], w[3])
        begin = end
    return list(lines.values()) or [block]


MAX_SCAN_PAGES = 20  # Document AI's limit for one Parse job


@one_at_a_time
def scan_subset(data: bytes, numbers: list[int]) -> tuple[bytes, list[tuple[float, float]]]:
    """A PDF with only these pages, and each page's size in points."""
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        doc.select([n - 1 for n in numbers])
        return doc.tobytes(garbage=3), [(p.rect.width, p.rect.height) for p in doc]


@one_at_a_time
def photo_to_pdf(data: bytes) -> bytes:
    """Document AI reads PDFs, so a photo becomes a PDF of one page."""
    kind = "jpeg" if data.startswith(b"\xff\xd8\xff") else "png" if data.startswith(b"\x89PNG\r\n\x1a\n") else None
    if kind is None:
        raise AppError(415, "not_photo", "Only JPG and PNG photos are supported.")
    try:
        with pymupdf.open(stream=data, filetype=kind) as photo:
            return photo.convert_to_pdf()
    except Exception as e:  # PyMuPDF raises several types for damaged files
        raise AppError(422, "bad_photo", "This photo could not be opened. Try another one.") from e
