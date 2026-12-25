"""Mock paper: writing, the clock, marking and the progress report."""

import itertools

import pytest
from fastapi.testclient import TestClient

from app import paper
from app.config import Settings
from app.errors import AppError
from app.limits import PAPER_COST, cost
from app.main import create_app
from tests.fakes import GOOD, GOOD_MCQ, PAGE_1, FakeSarvam, make_pdf

ORDINALS = ("Why does momentum speed up descent", "How are weights set at the start", "What limits a deep network", "When should training stop",
            "Which loss suits classes", "Who chooses the batch size", "Where do gradients vanish", "Does dropout help small data",
            "Can noise be useful", "Is a bigger model always better", "Explain early stopping", "Describe weight decay")


class PaperSarvam(FakeSarvam):
    """Gives each kind of question its own reply, with a different wording every time."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.n = itertools.count()

    def embed(self, texts):
        """Each wording is its own idea, except that "How are weights..." repeats "Why does momentum..."."""
        same = {ORDINALS[1]: ORDINALS[0]} if getattr(self, "repeat", False) else {}
        at = [ORDINALS.index(same.get(t.rstrip("?"), t.rstrip("?"))) for t in texts]
        return [[float(i == j) for j in range(len(ORDINALS))] for i in at]

    def json(self, messages, name, schema):
        base = GOOD_MCQ if name == "quiz_question" else GOOD
        self.replies = [{**base, "question": f"{ORDINALS[next(self.n) % len(ORDINALS)]}?"}]
        return super().json(messages, name, schema)


@pytest.fixture
def now(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(paper, "clock", lambda: t[0])
    return t


def begin(sarvam, **body):
    c = TestClient(create_app(Settings(), sarvam))
    doc = c.post("/api/documents", files={"file": ("n.pdf", make_pdf(*[PAGE_1] * 12), "application/pdf")}).json()["id"]
    p = c.post(f"/api/documents/{doc}/papers", json=body)
    assert p.status_code == 201, p.text
    return c, f"/api/documents/{doc}", f"/api/documents/{doc}/papers/{p.json()['id']}", p.json()


def key(q):
    return q["options"].index(GOOD_MCQ["correct"])


def test_paper_is_sized_and_hides_its_answers(now):
    c, _, url, p = begin(PaperSarvam())
    assert (p["mcqs"], p["written"], p["marks"], p["seconds"]) == (5, 3, 20, 900) and "question" not in str(p)
    sheet = c.post(f"{url}/start").json()
    assert sheet["seconds_left"] == 900 and len(sheet["mcqs"]) == 5 and len(sheet["written"]) == 3
    assert set(sheet["mcqs"][0]) == {"id", "question", "options"} and set(sheet["written"][0]) == {"id", "question"}


def test_starting_again_does_not_reset_the_clock(now):
    c, _, url, _ = begin(PaperSarvam())
    c.post(f"{url}/start")
    now[0] += 100
    assert c.post(f"{url}/start").json()["seconds_left"] == 800


def test_full_marks_half_marks_and_blanks(now):
    s = PaperSarvam()
    c, doc, url, _ = begin(s)
    sheet = c.post(f"{url}/start").json()
    s.pick = lambda t: "covered" if "say this point? Point: Updates" in t else "missed"
    now[0] += 300
    m, w = sheet["mcqs"], sheet["written"]
    r = c.post(f"{url}/hand-in", json={"choices": {m[0]["id"]: key(m[0]), m[1]["id"]: (key(m[1]) + 1) % 4}, "texts": {w[0]["id"]: "It overshoots", w[1]["id"]: "  "}}).json()
    q = {x["id"]: x for x in r["questions"]}
    assert (q[m[0]["id"]]["marks"], q[m[1]["id"]]["marks"], q[m[2]["id"]]["answered"]) == (1, 0, False)
    assert (q[w[0]["id"]]["marks"], q[w[1]["id"]]["marks"], q[w[1]["id"]]["answered"]) == (2.5, 0, False)
    assert (r["marks"], r["out_of"], r["seconds_used"], r["late"]) == (3.5, 20, 300, False)
    assert r["weak"] and len({x["page"] for x in r["weak"]}) == len(r["weak"])
    assert c.get(f"{doc}/report").json()
    # The first hand-in counts.
    assert c.post(f"{url}/hand-in", json={"choices": {x["id"]: key(x) for x in m}}).json() == r


def test_unjudged_answers_leave_the_total(now):
    s = PaperSarvam()
    c, _, url, _ = begin(s)
    sheet = c.post(f"{url}/start").json()
    s.pick = lambda t: None
    r = c.post(f"{url}/hand-in", json={"texts": {sheet["written"][0]["id"]: "hmm"}}).json()
    assert r["out_of"] == 15


@pytest.mark.parametrize("took,late", [(905, False), (1000, True)])
def test_late_papers_are_marked_and_say_so(now, took, late):
    c, _, url, _ = begin(PaperSarvam())
    c.post(f"{url}/start")
    now[0] += took
    r = c.post(f"{url}/hand-in", json={}).json()
    assert r["late"] is late and r["seconds_used"] == 900 and r["marks"] == 0


def test_failed_marking_can_be_tried_again(now, monkeypatch):
    c, _, url, _ = begin(PaperSarvam())
    assert c.post(f"{url}/hand-in", json={}).json()["error"]["code"] == "not_started"
    w = c.post(f"{url}/start").json()["written"][0]["id"]
    real = paper.grade_answer

    def broken(*_):
        raise AppError(503, "sarvam_down", "Down")
    monkeypatch.setattr(paper, "grade_answer", broken)
    assert c.post(f"{url}/hand-in", json={"texts": {w: "It overshoots"}}).status_code == 503
    monkeypatch.setattr(paper, "grade_answer", real)
    assert c.post(f"{url}/hand-in", json={"texts": {w: "It overshoots"}}).status_code == 200


def test_bad_answers_and_unknown_papers(now):
    c, doc, url, _ = begin(PaperSarvam())
    c.post(f"{url}/start")
    assert c.post(f"{url}/hand-in", json={"choices": {"x": 9}}).status_code == 422
    assert c.post(f"{url}/hand-in", json={"texts": {"x": "a" * 3001}}).status_code == 422
    assert c.post(f"{doc}/papers/nope/start").status_code == 404


def test_repeated_questions_are_dropped(now):
    s = FakeSarvam()
    s.json = lambda m, name, schema: __import__("json").dumps(GOOD_MCQ if name == "quiz_question" else GOOD)
    _, _, _, p = begin(s)
    assert (p["mcqs"], p["written"], p["seconds"]) == (1, 1, 260)


def test_reworded_questions_are_replaced(now):
    s = PaperSarvam()
    s.repeat = True
    c, _, url, p = begin(s)
    sheet = c.post(f"{url}/start").json()
    asked = {q["question"] for q in (*sheet["mcqs"], *sheet["written"])}
    assert len(asked) == p["mcqs"] + p["written"] == 8 and not {f"{ORDINALS[0]}?", f"{ORDINALS[1]}?"} <= asked


def test_paper_cost():
    assert cost("POST", "/api/documents/x/papers") == PAPER_COST and cost("POST", "/api/documents/x/papers/y/start") == 0
    assert cost("POST", "/api/documents/x/papers/y/hand-in") == 1


def test_entrance_paper_takes_marks_off_and_can_be_sat_again(now):
    c, doc, url, p = begin(PaperSarvam(), length="entrance")
    n = p["mcqs"]
    assert n > 5 and (p["written"], p["marks"], p["seconds"], p["mcq_marks"], p["penalty"]) == (0, 4 * n, 60 * n, 4, 1)
    assert c.post(f"{url}/again").json()["error"]["code"] == "not_marked"
    m = c.post(f"{url}/start").json()["mcqs"]
    wrong = {q["id"]: (key(q) + 1) % 4 for q in m[1:3]}
    r = c.post(f"{url}/hand-in", json={"choices": {m[0]["id"]: key(m[0]), **wrong}}).json()
    assert r["marks"] == 4 - 2 and [q["marks"] for q in r["questions"][:4]] == [4, -1, -1, 0]
    assert all(0 <= row["score"] <= 1 for row in c.get(f"{doc}/report").json())
    now[0] += 5000
    second = c.post(f"{url}/again").json()
    assert second["id"] not in url and second["marks"] == p["marks"]
    sheet = c.post(f"{doc}/papers/{second['id']}/start").json()
    assert sheet["seconds_left"] == p["seconds"] and [q["question"] for q in sheet["mcqs"]] == [q["question"] for q in m]
    assert c.post(f"{url}/hand-in", json={}).json() == r


def test_a_student_can_set_time_and_marks(now):
    own = {"mcqs": 3, "written": 1, "minutes": 7, "mcq_marks": 2, "penalty": 0.66, "written_marks": 8}
    c, doc, url, p = begin(PaperSarvam(), scheme=own)
    assert (p["mcqs"], p["written"], p["seconds"], p["marks"], p["penalty"], p["written_marks"]) == (3, 1, 420, 14, 0.66, 8)
    sheet = c.post(f"{url}/start").json()
    assert sheet["seconds_left"] == 420
    r = c.post(f"{url}/hand-in", json={"choices": {q["id"]: (key(q) + 1) % 4 for q in sheet["mcqs"]}}).json()
    assert r["marks"] == -1.98 and r["out_of"] == 14
    again = c.post(f"{url}/again").json()
    assert again["seconds"] == 420 and again["penalty"] == 0.66


def test_own_paper_with_one_kind_of_question(now):
    assert begin(PaperSarvam(), scheme={"mcqs": 0, "written": 2, "minutes": 5})[3]["mcqs"] == 0
    assert begin(PaperSarvam(), scheme={"mcqs": 2, "written": 0, "minutes": 5})[3]["written"] == 0


@pytest.mark.parametrize("bad", [{"mcqs": 0, "written": 0}, {"mcqs": 99}, {"minutes": 0}, {"mcq_marks": 1, "penalty": 2}, {"written_marks": 0}])
def test_schemes_that_make_no_sense_are_refused(now, bad):
    c, doc, _, _ = begin(PaperSarvam())
    assert c.post(f"{doc}/papers", json={"scheme": bad}).status_code == 422
