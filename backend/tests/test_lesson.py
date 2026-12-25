"""Video lesson: scenes, checks, narration and suggested topics."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.fakes import PAGE_1, FakeSarvam, make_pdf

GOOD_LESSON = {"topic": "Learning rate", "scenes": [
    {"title": "Small steps", "say": "Gradient descent updates the weights in small steps.", "passage": 1},
    {"title": "Too large", "say": "A learning rate that is too large makes the loss diverge.", "passage": 2},
    {"title": "The remedy", "say": "A common remedy is to reduce the learning rate over time.", "passage": 4}]}


def make(sarvam, **body):
    c = TestClient(create_app(Settings(), sarvam))
    doc = c.post("/api/documents", files={"file": ("n.pdf", make_pdf(PAGE_1), "application/pdf")}).json()["id"]
    return c, f"/api/documents/{doc}", c.post(f"/api/documents/{doc}/lessons", json={"topic": "learning rate", **body})


def test_a_lesson_shows_where_each_scene_comes_from():
    s = FakeSarvam(GOOD_LESSON)
    c, url, r = make(s)
    lesson = r.json()
    assert r.status_code == 201 and lesson["found"] and [x["title"] for x in lesson["scenes"]] == ["Small steps", "Too large", "The remedy"]
    assert all(x["page"] == 1 and x["boxes"] and x["quote"] for x in lesson["scenes"])
    for _ in range(2):  # the second time comes from memory
        clip = c.get(f"{url}/lessons/{lesson['id']}/scenes/1/speech")
    assert clip.headers["content-type"] == "audio/mpeg"
    assert [u for u in s.used if u[0] == "speak"] == [("speak", GOOD_LESSON["scenes"][1]["say"], "en-IN")]
    assert c.get(f"{url}/lessons/{lesson['id']}/scenes/3/speech").status_code == 404
    assert c.get(f"{url}/lessons/nope/scenes/0/speech").status_code == 404


def test_a_scene_the_notes_do_not_state_is_left_out():
    _, _, r = make(FakeSarvam(GOOD_LESSON, yes=lambda t: 0.1 if "remedy" in t else 0.9))
    assert [x["title"] for x in r.json()["scenes"]] == ["Small steps", "Too large"]


def test_a_lesson_with_one_true_scene_is_refused():
    _, _, r = make(FakeSarvam(GOOD_LESSON, yes=lambda t: 0.9 if "remedy" in t else 0.1))
    assert r.status_code == 502 and r.json()["error"]["code"] == "no_lesson"


def test_a_topic_outside_the_notes():
    s = FakeSarvam(GOOD_LESSON)
    s.cover = "none"
    _, _, r = make(s, topic="cricket")
    assert r.json()["found"] is False and r.json()["scenes"] == []


def test_other_languages_are_translated_after_the_check():
    s = FakeSarvam(GOOD_LESSON)
    c, url, r = make(s, language="ta")
    assert r.json()["scenes"][0]["title"].startswith("ta-IN") and r.json()["scenes"][0]["text"].startswith("ta-IN")
    c.get(f"{url}/lessons/{r.json()['id']}/scenes/0/speech")
    assert s.used[-1][0] == "speak" and s.used[-1][2] == "ta-IN"


@pytest.mark.parametrize("topic", ["", "a", "a" * 201])
def test_bad_topics(topic):
    assert make(FakeSarvam(GOOD_LESSON), topic=topic)[2].status_code == 422


def test_topics_cost_nothing():
    s = FakeSarvam(GOOD_LESSON)
    c, url, _ = make(s)
    calls = len(s.calls)
    assert isinstance(c.get(f"{url}/topics").json(), list) and len(s.calls) == calls
