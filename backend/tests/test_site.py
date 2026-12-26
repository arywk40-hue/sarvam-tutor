"""The built pages, as the server sends them."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import Site


def test_a_browser_asks_for_the_newest_page_but_keeps_the_named_files(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<p>one</p>")
    (tmp_path / "assets" / "index-abc.js").write_text("1")
    app = FastAPI()
    app.mount("/", Site(directory=tmp_path, html=True))
    c = TestClient(app)
    page = c.get("/")
    assert page.text == "<p>one</p>" and page.headers["cache-control"] == "no-cache"
    assert c.get("/", headers={"If-None-Match": page.headers["etag"]}).status_code == 304  # an unchanged page is not sent again
    assert "immutable" in c.get("/assets/index-abc.js").headers["cache-control"]
    assert c.get("/assets/index-old.js").status_code == 404
