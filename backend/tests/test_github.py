"""Notes from a GitHub repo. No test opens the internet."""

import json

import httpx
import pymupdf
import pytest

from app import web
from app.errors import AppError
from app.github import Repo, parse
from tests.fakes import PAGE_1, make_pdf
from tests.test_web import site

README = f"<div><h1>Course notes</h1><p>{PAGE_1}</p><pre>import secret_code</pre><ul><li>Week one<pre>x = 1</pre></li></ul><table><tr><th>Day</th><th>Topic</th></tr></table></div>"


def repo(files, readme=README, pdf=lambda path: make_pdf(PAGE_1, PAGE_1)):
    def answer(r):
        host, path = r.headers["host"], r.url.path
        if host == "api.github.com" and "/readme" in path:
            return httpx.Response(200, text=readme) if readme else httpx.Response(404)
        if host == "api.github.com" and "/contents/" in path:
            return httpx.Response(200, text=README)
        if host == "api.github.com":
            return httpx.Response(200, text=json.dumps({"tree": [{"type": "blob", "path": p, "size": n} for p, n in files]})) if files is not None else httpx.Response(404)
        return httpx.Response(200, content=pdf(path))
    return answer


@pytest.mark.parametrize("url,found", [
    ("https://github.com/a/b", Repo("a", "b")), ("https://github.com/a/b.git", Repo("a", "b")), ("https://www.github.com/a/b/?x=1#y", Repo("a", "b")),
    ("https://github.com/a/b/tree/main/notes/w1", Repo("a", "b", "main", "notes/w1")),
    ("https://github.com/a/b/blob/main/notes/my%20file.pdf", Repo("a", "b", "main", file="notes/my file.pdf")),
    ("https://github.com/a", None), ("https://github.com/topics/python", None), ("https://github.com/a/b/issues/3", None),
    ("https://github.com.evil.example/a/b", None), ("https://github.com/a/b/tree/main/../../x", None)])
def test_links(url, found):
    assert parse(url) == found


def test_readme_and_pdfs_become_one_set_of_pages(monkeypatch):
    seen = site(monkeypatch, repo([("src/main.py", 10), ("deep/er/z.pdf", 10), ("a.PDF", 10)]))
    n = web.read_link("github.com/a/b", 10**7, 100)
    assert n.name == "a/b" and [p.number for p in n.pages] == [1, 2, 3, 4, 5]
    assert "README (page 1), a.PDF (pages 2 to 3), deep/er/z.pdf (pages 4 to 5)" in n.note and "left out" not in n.note
    text = " ".join(b.text for b in n.pages[0].blocks)
    assert "Course notes" in text and "Week one" in text and "Day | Topic" in text and "secret_code" not in text and "x = 1" not in text
    with pymupdf.open(stream=n.data, filetype="pdf") as doc:
        assert len(doc) == 5 and "Gradient descent" in doc[3].get_text()
    assert not any("main.py" in str(r.url) for r in seen)


def test_only_the_folder_in_the_link(monkeypatch):
    site(monkeypatch, repo([("other.pdf", 10), ("notes/a.pdf", 10), ("notes2/b.pdf", 10)], readme=None))
    n = web.read_link("https://github.com/a/b/tree/main/notes", 10**7, 100)
    assert "notes/a.pdf" in n.note and "other" not in n.note and "notes2" not in n.note


def test_what_does_not_fit_is_named(monkeypatch):
    site(monkeypatch, repo([("a.pdf", 10), ("big.pdf", 10**9), ("c.pdf", 10)], pdf=lambda p: b"version https://git-lfs" if "c.pdf" in p else make_pdf(PAGE_1)))
    n = web.read_link("https://github.com/a/b", 10**7, 100)
    assert len(n.pages) == 2 and "2 PDFs were left out" in n.note
    site(monkeypatch, repo([(f"{i}.pdf", 10) for i in range(20)]))
    assert len(web.read_link("https://github.com/a/b", 10**7, 6).pages) <= 6


def test_one_file(monkeypatch):
    seen = site(monkeypatch, repo([]))
    assert web.read_link("https://github.com/a/b/blob/main/x/My%20notes.pdf", 10**7, 100).name == "My notes.pdf"
    assert web.read_link("https://github.com/a/b/blob/main/guide.md", 10**7, 100).pages
    seen.clear()
    with pytest.raises(AppError) as e:
        web.read_link("https://github.com/a/b/blob/main/app.py", 10**7, 100)
    assert "not code" in e.value.message and not seen


def test_private_empty_and_busy(monkeypatch):
    site(monkeypatch, repo(None, readme=None))
    with pytest.raises(AppError, match="") as e:
        web.read_link("https://github.com/a/b", 10**7, 100)
    assert "private" in e.value.message
    site(monkeypatch, repo([("x.py", 1)], readme="<p>Hi</p>"))
    with pytest.raises(AppError) as e:
        web.read_link("https://github.com/a/b", 10**7, 100)
    assert "too little text" in e.value.message
    site(monkeypatch, lambda r: httpx.Response(403))
    with pytest.raises(AppError) as e:
        web.read_link("https://github.com/a/b", 10**7, 100)
    assert e.value.code == "github_busy"


def test_the_web_page_is_read_when_the_api_is_busy(monkeypatch):
    page = (f'<html><article class="markdown-body">{README}</article><script>{{"items":[{{"name":"a.pdf","path":"a.pdf","contentType":"file"}},'
            '{"name":"x.py","path":"x.py","contentType":"file"}]}</script></html>')
    def answer(r):
        if r.headers["host"] == "api.github.com":
            return httpx.Response(403)
        return httpx.Response(200, content=make_pdf(PAGE_1)) if "/raw/" in r.url.path else httpx.Response(200, text=page)
    site(monkeypatch, answer)
    n = web.read_link("https://github.com/a/b", 10**7, 100)
    assert "README (page 1), a.pdf (page 2)" in n.note and "secret_code" not in n.pages[0].text
