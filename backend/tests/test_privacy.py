"""Nobody can open what somebody else added, and nothing is lost when the server restarts."""

import re

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import VISITOR, create_app
from app.paper import clock
from tests.fakes import PAGE_1, make_pdf
from tests.test_clips import recording, send
from tests.test_session import Everything

PDF = {"file": ("n.pdf", make_pdf(PAGE_1, PAGE_1), "application/pdf")}
NOBODY = "0" * 32


def server(sarvam=None, key="a key"):
    return create_app(Settings(api_key=key), sarvam or Everything())


def add(c, old_id=None):
    r = c.post("/api/documents", files=PDF, data={"old_id": old_id} if old_id else {})
    assert r.status_code == 201
    return r.json()["id"]


def document_routes(app):
    return [(m, r.path) for r in app.routes if "{doc_id}" in getattr(r, "path", "") for m in r.methods - {"HEAD", "OPTIONS"}]


def test_a_stranger_cannot_use_any_route_of_somebody_elses_notes():
    sarvam = Everything()
    app = server(sarvam)
    owner, stranger, visitor = TestClient(app), TestClient(app), TestClient(app)
    doc = add(owner)
    add(stranger)  # has a cookie of their own
    q = owner.post(f"/api/documents/{doc}/questions", json={}).json()["id"]
    calls, routes = len(sarvam.calls), document_routes(app)
    assert len(routes) > 30
    for method, path in routes:
        if method == "DELETE":
            continue
        path = re.sub(r"\{(?!doc_id)[^}]+\}", q, path.replace("{n}", "0"))
        for c in (stranger, visitor):
            there = c.request(method, path.format(doc_id=doc))
            nowhere = c.request(method, path.format(doc_id=NOBODY))
            assert there.status_code in (404, 422), (method, path, there.text)
            assert (there.status_code, there.json()) == (nowhere.status_code, nowhere.json()), path  # not even whether it exists
    stranger.delete(f"/api/documents/{doc}")
    assert len(sarvam.calls) == calls and owner.get(f"/api/documents/{doc}/file").content.startswith(b"%PDF")


def test_every_route_with_a_document_asks_for_its_owner():
    """Also the ones that turn a stranger away for an empty form before they get that far."""
    unsafe = [r.path for r in server().routes if "{doc_id}" in getattr(r, "path", "") and r.methods != {"DELETE"}
              and "mine" not in [d.call.__name__ for d in r.dependant.dependencies]]
    assert unsafe == []


def test_an_id_cannot_be_taken_over():
    app = server()
    owner, stranger = TestClient(app), TestClient(app)
    doc = add(owner)
    owner.post(f"/api/documents/{doc}/questions", json={})
    assert add(stranger, old_id=doc) == doc  # their own notes, under the same name
    assert stranger.get(f"/api/documents/{doc}/session").json()["viva"] == []
    assert len(owner.get(f"/api/documents/{doc}/session").json()["viva"]) == 1


def test_the_secret_is_a_cookie_that_scripts_cannot_read():
    app = server()
    c = TestClient(app, base_url="https://testserver")
    assert VISITOR not in c.get("/api/me").headers.get("set-cookie", "")  # nothing is set before something is added
    cookie = c.post("/api/documents", files=PDF).headers["set-cookie"].lower()
    assert VISITOR in cookie and "httponly" in cookie and "samesite=lax" in cookie and "secure" in cookie
    assert "secure" not in TestClient(app).post("/api/documents", files=PDF).headers["set-cookie"].lower()  # http on your own computer
    weak = TestClient(app, cookies={VISITOR: "a"})
    weak.post("/api/documents", files=PDF)
    assert len(weak.cookies.get(VISITOR, path="/api")) >= 40  # a guessable one is replaced


def test_a_clip_opens_only_for_the_one_who_made_it():
    app = server()
    owner, stranger = TestClient(app), TestClient(app)
    name = send(owner, recording(5)).json()["id"]
    add(stranger)
    assert owner.get(f"/api/clips/{name}").status_code == 200
    for path in (name, f"{name}/media", f"{name}/subtitles", f"job-12345678.{'0' * 32}"):
        assert stranger.get(f"/api/clips/{path}").status_code == 404
    again = TestClient(server(), cookies=owner.cookies)  # after a restart
    assert again.get(f"/api/clips/{name}").status_code == 200


def test_leaving_removes_everything_of_this_browser_only():
    app = server()
    one, two = TestClient(app), TestClient(app)
    a, b, other = add(one), add(one), add(two)
    cookies = dict(one.cookies)
    assert one.post("/api/leave").status_code == 204 and VISITOR not in one.cookies
    back = TestClient(app, cookies=cookies)  # even with the old cookie
    assert [back.get(f"/api/documents/{d}/session").status_code for d in (a, b)] == [404, 404]
    assert two.get(f"/api/documents/{other}/session").status_code == 200


# --- After a restart ---

def studied(c):
    doc = add(c)
    url = f"/api/documents/{doc}"
    q = c.post(f"{url}/questions", json={}).json()["id"]
    c.post(f"{url}/questions/{q}/typed", json={"text": "The loss diverges."})
    c.post(f"{url}/questions/{q}/grade")
    quiz = c.post(f"{url}/quiz", json={}).json()
    c.post(f"{url}/quiz/{quiz[0]['id']}/answer", json={"choice": 1})
    c.post(f"{url}/lessons", json={"topic": "learning rate"})
    paper = c.post(f"{url}/papers", json={"length": "short"}).json()
    c.post(f"{url}/papers/{paper['id']}/start")
    return doc, url, q, paper["id"]


def test_vivas_quizzes_lessons_and_a_running_paper_come_back(monkeypatch):
    first = TestClient(server())
    doc, url, q, paper = studied(first)
    before, marks, sealed = first.get(f"{url}/session").json(), first.get(f"{url}/report").json(), first.get(f"{url}/work").content
    assert before["viva"][0]["grade"] and before["lesson"] and before["paper"]["started"] and marks

    later = clock() + 120
    monkeypatch.setattr("app.paper.clock", lambda: later)
    c = TestClient(server())
    assert add(c, old_id=doc) == doc and c.get(f"{url}/session").json()["viva"] == []
    assert c.put(f"{url}/work", content=sealed).json() == {"restored": True}
    assert c.get(f"{url}/session").json() == before and c.get(f"{url}/report").json() == marks
    sheet = c.post(f"{url}/papers/{paper}/start").json()
    assert 0 < sheet["seconds_left"] <= before["paper"]["cover"]["seconds"] - 119  # the clock went on
    assert c.post(f"{url}/papers/{paper}/hand-in", json={"choices": {}, "texts": {}}).status_code == 200
    assert c.post(f"{url}/questions/{q}/follow-up").status_code == 201


def test_the_file_hides_the_answers_and_cannot_be_changed():
    c = TestClient(server())
    doc, url, *_ = studied(c)
    sealed = c.get(f"{url}/work").content
    assert b"overshoot" not in sealed and b"answer" not in sealed
    middle = len(sealed) // 2
    for bad in (b"", b"nonsense", sealed[:-5], sealed[:middle] + (b"A" if sealed[middle:middle + 1] != b"A" else b"B") + sealed[middle + 1:]):
        assert c.put(f"{url}/work", content=bad).json() == {"restored": False}
    other = add(c)
    assert c.put(f"/api/documents/{other}/work", content=sealed).json() == {"restored": False}  # it belongs to other notes
    elsewhere = TestClient(server(key="another key"))
    add(elsewhere, old_id=doc)
    assert elsewhere.put(f"{url}/work", content=sealed).json() == {"restored": False}
    assert c.put(f"{url}/work", content=b"x" * 4_000_001).status_code == 413


def test_an_old_file_never_undoes_newer_work():
    c = TestClient(server())
    doc = add(c)
    url = f"/api/documents/{doc}"
    q = c.post(f"{url}/questions", json={}).json()["id"]
    old = c.get(f"{url}/work").content
    c.post(f"{url}/questions/{q}/typed", json={"text": "The loss diverges."})
    c.post(f"{url}/questions/{q}/grade")
    c.put(f"{url}/work", content=old)
    assert c.get(f"{url}/session").json()["viva"][0]["grade"]
