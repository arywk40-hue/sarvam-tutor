"""What comes back after the page is refreshed."""

import json

from tests.fakes import GOOD_ANSWER, PAGE_1, make_pdf
from tests.test_lesson import GOOD_LESSON
from tests.test_paper import PaperSarvam, begin


class Everything(PaperSarvam):
    def json(self, messages, name, schema):
        if name in ("tutor_answer", "video_lesson"):
            return json.dumps(GOOD_ANSWER if name == "tutor_answer" else GOOD_LESSON)
        return super().json(messages, name, schema)


def test_a_new_document_has_an_empty_session():
    c, doc, _, _ = begin(Everything())
    s = c.get(f"{doc}/session").json()
    assert s["doc"]["name"] == "n.pdf" and s["doubts"] == s["viva"] == [] and s["lesson"] is None
    assert s["quiz"] == {"questions": [], "results": {}} and s["paper"]["started"] is False and s["paper"]["result"] is None


def test_the_session_shows_the_work_but_no_hidden_answers():
    f = Everything()
    c, doc, paper, _ = begin(f)
    doubt = c.post(f"{doc}/doubts", json={"question": "learning rate?"}).json()
    lesson = c.post(f"{doc}/lessons", json={"topic": "learning rate"}).json()
    quiz = c.post(f"{doc}/quiz", json={}).json()
    result = c.post(f"{doc}/quiz/{quiz[0]['id']}/answer", json={"choice": 1}).json()
    asked = c.post(f"{doc}/questions", json={}).json()
    c.post(f"{paper}/start")
    calls = len(f.calls)
    s = c.get(f"{doc}/session").json()
    assert len(f.calls) == calls  # a refresh is free
    assert s["doubts"] == [doubt] and s["lesson"] == lesson and s["paper"]["started"] is True
    assert s["quiz"] == {"questions": quiz, "results": {quiz[0]["id"]: result}}
    assert s["viva"] == [{"q": asked, "followed": False, "grade": None, "answer": None}]
    # Nothing about questions that are still open.
    assert "points" not in json.dumps(s["viva"]) and "overshoot the minimum" not in json.dumps([s["viva"], s["quiz"]["questions"], s["paper"]])

    kind = {"audio": ("a.webm", b"x", "audio/webm")}
    c.post(f"{doc}/questions/{asked['id']}/answer", files=kind)
    grade = c.post(f"{doc}/questions/{asked['id']}/grade").json()
    c.post(f"{doc}/questions/{asked['id']}/follow-up")
    marked = c.post(f"{paper}/hand-in", json={}).json()
    s = c.get(f"{doc}/session").json()
    assert s["viva"][0]["grade"] == grade and s["viva"][0]["answer"]["transcript"] == f.heard and s["viva"][0]["followed"] is True
    assert s["paper"]["result"] == marked


def test_only_the_latest_quiz_comes_back():
    c, doc, _, _ = begin(Everything())
    c.post(f"{doc}/quiz", json={})
    second = c.post(f"{doc}/quiz", json={}).json()
    assert c.get(f"{doc}/session").json()["quiz"]["questions"] == second


def test_notes_the_server_forgot_have_their_own_code():
    c, _, _, _ = begin(Everything())
    r = c.get("/api/documents/gone/session")
    assert r.status_code == 404 and r.json()["error"]["code"] == "notes_gone"


def test_notes_can_be_removed():
    c, doc, _, _ = begin(Everything())
    assert c.delete(doc).status_code == 204 and c.get(f"{doc}/session").status_code == 404 and c.delete(doc).status_code == 204


def test_lost_notes_come_back_under_the_same_id():
    c, doc, _, _ = begin(Everything())
    old = doc.rsplit("/", 1)[1]
    pdf = {"file": ("n.pdf", make_pdf(PAGE_1), "application/pdf")}
    same = c.post("/api/documents", files=pdf, data={"old_id": old}).json()
    assert same["id"] == old and same["pages"] == 12  # notes that are still there are not replaced
    c.delete(doc)
    back = c.post("/api/documents", files=pdf, data={"old_id": old}).json()
    assert back["id"] == old and back["pages"] == 1 and c.get(f"{doc}/session").status_code == 200
    assert c.post("/api/documents", files=pdf, data={"old_id": "../x"}).status_code == 422
