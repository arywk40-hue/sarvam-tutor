"""A question photographed from a book."""

import pymupdf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.sarvam import ScanBlock
from tests.fakes import PAGE_1, FakeSarvam, make_pdf


def photo(kind="jpeg"):
    with pymupdf.open(stream=make_pdf("Why does the loss diverge?"), filetype="pdf") as doc:
        return doc[0].get_pixmap().tobytes(kind)


def send(sarvam, data, **form):
    c = TestClient(create_app(Settings(), sarvam))
    doc = c.post("/api/documents", files={"file": ("n.pdf", make_pdf(PAGE_1), "application/pdf")}).json()["id"]
    return c.post(f"/api/documents/{doc}/read-photo", files={"file": ("q.jpg", data, "image/jpeg")}, data=form)


def test_the_text_of_a_photo_comes_back_for_checking():
    for kind in ("jpeg", "png"):
        s = FakeSarvam(blocks=[ScanBlock(1, "Why does the\nloss", (0, 0, 1, .5)), ScanBlock(1, "diverge?", (0, .5, 1, 1))])
        assert send(s, photo(kind), language="hi").json() == {"text": "Why does the loss diverge?"}
        assert ("read_scan", 1, "hi-IN") in s.used


def test_photos_that_cannot_be_used():
    for data, code in ((b"GIF89a", "not_photo"), (b"", "not_photo"), (b"\xff\xd8\xff" + b"0" * 50, "bad_photo"), (photo(), "no_text")):
        assert send(FakeSarvam(), data).json()["error"]["code"] == code
    assert send(FakeSarvam(), b"\xff\xd8\xff" + b"0" * 9_000_000).status_code == 413
