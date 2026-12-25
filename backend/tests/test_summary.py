"""One-page revision notes: sections, checks, page ranges, languages and speech."""

import itertools
import json

from fastapi.testclient import TestClient

from app.config import Settings
from app.limits import SUMMARY_COST, cost
from app.main import create_app
from app.pdf import Block, Page
from app.search import spread
from app.summary import MAX_SECTION_CHARS
from tests.fakes import PAGE_1, FakeSarvam, make_pdf

FACTS = ("Weights move against the gradient.", "Large rates overshoot badly.", "Small rates train slowly.", "Schedules lower the rate over time.",
         "Momentum smooths noisy updates.", "Batches trade speed for noise.", "Dropout hides random units.", "Early stopping avoids overfitting.",
         "Loss measures the prediction error.", "Good starts keep signals alive.")


class NotesSarvam(FakeSarvam):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.n = itertools.count()

    def json(self, messages, name, schema):
        assert name == "revision_section"
        i = next(self.n)
        self.replies = [{"title": f"Idea {i}.", "points": [{"text": FACTS[2 * i % 10], "passage": 1}, {"text": FACTS[(2 * i + 1) % 10], "passage": 2}]}]
        return super().json(messages, name, schema)


def make(sarvam, pages=12, **body):
    c = TestClient(create_app(Settings(), sarvam))
    doc = c.post("/api/documents", files={"file": ("n.pdf", make_pdf(*[PAGE_1] * pages), "application/pdf")}).json()["id"]
    return c, f"/api/documents/{doc}", c.post(f"/api/documents/{doc}/summaries", json=body)


def test_five_sections_in_reading_order_with_their_pages():
    s = NotesSarvam()
    _, _, r = make(s)
    n = r.json()
    assert r.status_code == 201 and len(n["sections"]) == 5 == len(s.calls)
    pages = [p["page"] for x in n["sections"] for p in x["points"]]
    assert pages == sorted(pages) and pages[0] == 1 and pages[-1] > 9
    assert (n["pages_read"], n["pages_asked"], n["first"], n["last"]) == (12, 12, 1, 12)
    assert all(p["quote"] and p["boxes"] for x in n["sections"] for p in x["points"]) and not n["sections"][0]["title"].endswith(".")


def test_points_the_page_does_not_state_are_left_out():
    _, _, r = make(NotesSarvam(yes=lambda t: 0.1 if "overshoot" in t else 0.9))
    text = json.dumps(r.json())
    assert "overshoot badly" not in text and "Weights move" in text


def test_nothing_true_is_an_error_not_a_guess():
    _, _, r = make(NotesSarvam(yes=lambda t: 0.1), pages=2)
    assert r.status_code == 502 and r.json()["error"]["code"] == "no_summary"


def test_repeats_across_sections_are_said_once():
    _, _, r = make(FakeSarvam({"title": "Rates", "points": [{"text": FACTS[1], "passage": 2}]}))
    assert [len(x["points"]) for x in r.json()["sections"]] == [1]


def test_only_the_chosen_pages_are_read():
    s = NotesSarvam()
    _, _, r = make(s, first=4, last=5)
    n = r.json()
    assert len(n["sections"]) == 2 and {p["page"] for x in n["sections"] for p in x["points"]} == {4, 5} and (n["first"], n["last"]) == (4, 5)


def test_other_languages_and_speech():
    s = NotesSarvam()
    c, url, r = make(s, pages=1, language="ta")
    n = r.json()
    assert n["sections"][0]["title"].startswith("ta-IN") and n["sections"][0]["points"][0]["text"].startswith("ta-IN")
    speech = f"{url}/summaries/{n['id']}/sections"
    assert [c.get(f"{speech}/0/speech").status_code for _ in range(2)] == [200, 200]
    assert [u[2] for u in s.used if u[0] == "speak"] == ["ta-IN"]  # the second time comes from memory
    assert c.get(f"{speech}/1/speech").status_code == 404 and c.get(f"{url}/summaries/nope/sections/0/speech").status_code == 404


def test_a_long_part_is_sampled_evenly():
    pages = [Page(i, (Block("x" * 3000, (0, 0, 1, 1)),)) for i in range(1, 41)]
    kept = [p.number for p in spread(pages, MAX_SECTION_CHARS)]
    assert len(kept) == MAX_SECTION_CHARS // 3000 and kept == [1, 11, 21, 31]
    assert spread(pages[:2], MAX_SECTION_CHARS) == pages[:2]


def test_cost():
    assert cost("POST", "/api/documents/x/summaries") == SUMMARY_COST and cost("GET", "/api/documents/x/summaries/y/sections/0/speech") == 1
