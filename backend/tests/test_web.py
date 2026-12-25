"""Notes from a link, and study languages that are translated from checked English. No test opens the internet."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app import web
from app.config import Settings
from app.errors import AppError
from app.llm import translate_all
from app.main import create_app
from tests.fakes import GOOD, GOOD_MCQ, PAGE_1, FakeSarvam, make_pdf

HINDI = "प्रकाश संश्लेषण में पौधे सूर्य के प्रकाश से अपना भोजन बनाते हैं। " * 12
CLIENT = httpx.Client
ARTICLE = f"<html><head><title>प्रकाश</title></head><body><nav>Menu Login</nav><article><h1>प्रकाश</h1><p>{HINDI}[1]</p><p>{HINDI}</p></article></body></html>"


def site(monkeypatch, answer, address="93.184.216.34"):
    """Serve every request from `answer` and pretend every name has this address."""
    seen = []

    def handle(request):
        seen.append(request)
        return answer(request)
    monkeypatch.setattr(web.httpx, "Client", lambda **kw: CLIENT(transport=httpx.MockTransport(handle), **{k: v for k, v in kw.items() if k != "trust_env"}))
    monkeypatch.setattr(web.socket, "getaddrinfo", lambda host, port, **_: [
        (0, 0, 0, "", (host if host[0].isdigit() or ":" in host else address, port))])
    return seen


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1",
                                     "::ffff:127.0.0.1", "fe80::1%en0", "fd00::1", "64:ff9b::7f00:1", "224.0.0.1"])
def test_private_addresses_are_refused(monkeypatch, address):
    seen = site(monkeypatch, lambda r: httpx.Response(200), address)
    with pytest.raises(AppError) as e:
        web.fetch("https://innocent.example/", 1000)
    assert e.value.code == "bad_link" and not seen


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://a.example/x", "http://a.example:8000/", "https://u:p@a.example/", "https://", "javascript:alert(1)"])
def test_only_normal_web_links(monkeypatch, url):
    seen = site(monkeypatch, lambda r: httpx.Response(200))
    with pytest.raises(AppError):
        web.fetch(url, 1000)
    assert not seen


def test_redirect_to_a_private_address_is_refused(monkeypatch):
    seen = site(monkeypatch, lambda r: httpx.Response(302, headers={"location": "http://127.0.0.1/admin"}))
    with pytest.raises(AppError):
        web.fetch("https://a.example/", 1000)
    assert len(seen) == 1


def test_connects_to_the_address_that_was_checked(monkeypatch):
    seen = site(monkeypatch, lambda r: httpx.Response(200, content=b"ok"))
    web.fetch("https://a.example/x", 1000)
    assert seen[0].url.host == "93.184.216.34" and seen[0].headers["host"] == "a.example"
    assert seen[0].extensions["sni_hostname"] == b"a.example" or seen[0].extensions["sni_hostname"] == "a.example"


def test_size_limit_and_endless_redirects(monkeypatch):
    site(monkeypatch, lambda r: httpx.Response(200, content=b"x" * 2000))
    with pytest.raises(AppError) as e:
        web.fetch("https://a.example/", 1000)
    assert e.value.code == "too_large"
    site(monkeypatch, lambda r: httpx.Response(302, headers={"location": "/again"}))
    with pytest.raises(AppError):
        web.fetch("https://a.example/", 1000)


def test_article_keeps_the_sites_own_text(monkeypatch):
    site(monkeypatch, lambda r: httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=ARTICLE.encode()))
    c = TestClient(create_app(Settings(), FakeSarvam()))
    r = c.post("/api/documents/link", json={"url": "a.example/light"})
    assert r.status_code == 201 and r.json()["name"] == "प्रकाश" and r.json()["url"] == "https://a.example/light"
    assert c.get(f"/api/documents/{r.json()['id']}/file").content.startswith(b"%PDF-")
    pages = web.read_link("https://a.example/light", 10**6, 50).pages
    text = " ".join(b.text for p in pages for b in p.blocks)
    assert HINDI.strip() in text and "Menu" not in text and "[1]" not in text
    assert all(b.bbox[1] >= web.MARGIN - 1 and b.bbox[3] <= web.PAGE.y1 - web.MARGIN + 1 for p in pages for b in p.blocks)


def test_paper_page_leads_to_its_pdf(monkeypatch):
    page = '<html><head><title>[1706.1] A Paper</title><meta name="citation_pdf_url" content="/pdf/1"></head><body><p>Abstract</p></body></html>'
    pdf = lambda r: httpx.Response(200, headers={"content-type": "application/pdf"}, content=make_pdf(PAGE_1))  # noqa: E731
    html = httpx.Response
    site(monkeypatch, lambda r: pdf(r) if r.url.path == "/pdf/1" else html(200, headers={"content-type": "text/html"}, text=page))
    got = web.read_link("https://a.example/abs/1", 10**6, 50)
    assert got.name == "A Paper" and "learning rate" in " ".join(b.text for b in got.pages[0].blocks).lower() and not got.note


def test_page_without_text_and_other_files(monkeypatch):
    site(monkeypatch, lambda r: httpx.Response(200, headers={"content-type": "text/html"}, text="<html><body><p>Hi</p></body></html>"))
    with pytest.raises(AppError, match="enough text"):
        web.read_link("https://a.example", 10**6, 50)
    site(monkeypatch, lambda r: httpx.Response(200, headers={"content-type": "image/png"}, content=b"x"))
    with pytest.raises(AppError, match="not a web page"):
        web.read_link("https://a.example", 10**6, 50)


def test_translation_goes_in_one_request_and_survives_lost_markers():
    s = FakeSarvam()
    s.translate = lambda t, a, b: (s.used.append(t), t.replace("one", "ek").replace("two", "do"))[1]
    assert translate_all(s, ["one", "two", "15"], "ta") == ["ek", "do", "15"] and len(s.used) == 1
    s.used.clear()
    s.translate = lambda t, a, b: (s.used.append(t), t.replace("[[2]]", ""))[1]
    assert translate_all(s, ["one", "two"], "ta") == ["one", "two"] and len(s.used) == 3


def test_viva_and_quiz_in_tamil():
    s = FakeSarvam(GOOD, GOOD_MCQ)
    c = TestClient(create_app(Settings(), s))
    doc = c.post("/api/documents", files={"file": ("n.pdf", make_pdf(PAGE_1), "application/pdf")}).json()["id"]
    q = c.post(f"/api/documents/{doc}/questions", json={"language": "ta"}).json()
    assert q["question"].startswith("ta-IN:") and "written" not in q
    quiz = c.post(f"/api/documents/{doc}/quiz", json={"language": "ta"}).json()
    assert quiz[0]["question"].startswith("ta-IN:") and all(o.startswith("ta-IN:") for o in quiz[0]["options"]) and "written" not in quiz[0]
