import copy
import random
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.pdf import Block, Page, extract_pages, passages
from app.sarvam import SarvamClient
from app.viva import ask_page, write_question
from tests.fakes import GOOD, GOOD_HI, PAGE_1, FakeSarvam, make_pdf


def client(chat=None, **settings):
    return TestClient(create_app(Settings(**settings), chat or FakeSarvam()))


def upload(c, data, name="notes.pdf"):
    return c.post("/api/documents", files={"file": (name, data, "application/pdf")})


def bad(**change):
    return {**copy.deepcopy(GOOD), **change}


# --- PDF ---

def test_extracts_text_with_page_numbers():
    pages = extract_pages(make_pdf("Title", PAGE_1), 10)
    assert [p.number for p in pages] == [1, 2]
    assert "overshoot the minimum" in pages[1].text


@pytest.mark.parametrize("data,code,status", [
    (b"", "empty_file", 422),
    (b"hello", "not_pdf", 415),
    (b"%PDF-1.7 broken", "bad_pdf", 422),
    (make_pdf("", ""), "no_text", 422),
    (make_pdf(PAGE_1, password="x"), "encrypted_pdf", 422),
    (make_pdf(PAGE_1, PAGE_1, PAGE_1), "too_many_pages", 422),
])
def test_rejects_unusable_files(data, code, status):
    r = upload(client(max_pdf_pages=2), data)
    assert (r.status_code, r.json()["error"]["code"]) == (status, code)


def test_rejects_large_file():
    r = upload(client(max_pdf_mb=0), make_pdf(PAGE_1))
    assert (r.status_code, r.json()["error"]["code"]) == (413, "too_large")


# --- passages ---

def test_passages_keep_the_page_text_and_its_box():
    page = Page(3, (Block("A rate of 0.5 is fine. Is it? Yes.", (0, 0, 9, 9)), Block("\u092f\u0939 \u090f\u0915 \u0939\u0948\u0964 \u0926\u094b", (0, 20, 9, 30))))
    found = passages(page)
    assert [p.text for p in found[:3]] == ["A rate of 0.5 is fine.", "Is it?", "Yes."]
    assert len(found) == 5 and found[4].bbox == (0, 20, 9, 30)


# --- questions ---

def pages():
    return extract_pages(make_pdf("Title only", PAGE_1), 10)


def test_question_uses_a_page_with_enough_text():
    q = write_question(FakeSarvam(), pages(), "en", [])
    assert q.page == 2 and len(q.points) == 2 and all(p.boxes for p in q.points)


@pytest.mark.parametrize("reply", [
    "", "not json", bad(extra=1), bad(question=" "), bad(question="..."), bad(question="<p>Why?</p>"), bad(points=GOOD["points"][:1]),
    bad(points=[GOOD["points"][0], {"point": "Invented", "passage": 99}]),
])
def test_bad_reply_is_retried_with_the_reason(reply):
    chat = FakeSarvam(reply, GOOD)
    assert write_question(chat, pages(), "en", []).topic == "Learning rate"
    assert len(chat.calls) == 2 and "Fix this" in chat.calls[1][-1]["content"]


def test_english_parts_of_a_hindi_reply_are_translated():
    sarvam = FakeSarvam({**GOOD_HI, "points": [GOOD_HI["points"][0], GOOD["points"][1], {"point": "Learning rate", "passage": 3}]})
    q = write_question(sarvam, pages(), "hi", [])
    assert [p.point for p in q.points] == [GOOD_HI["points"][0]["point"], "hi-IN: The loss can diverge", "Learning rate"]
    assert q.question == GOOD_HI["question"] and len(sarvam.calls) == 1 and sarvam.used == [("translate", "en-IN", "hi-IN")]


def test_gives_up_after_a_bounded_number_of_calls():
    chat = FakeSarvam("nope")
    with pytest.raises(AppError) as e:
        write_question(chat, extract_pages(make_pdf(*[PAGE_1] * 6), 10), "en", [])
    assert e.value.code == "no_question" and len(chat.calls) == 9


def test_invalid_page_moves_to_the_next():
    chat = FakeSarvam("nope", "nope", "nope", GOOD)
    q = write_question(chat, extract_pages(make_pdf(PAGE_1, PAGE_1), 10), "en", [])
    assert q.question == GOOD["question"] and len(chat.calls) == 4


def test_skips_contents_and_references():
    body = Block(PAGE_1, (0, 20, 9, 30))
    listed = [Page(n, (Block(title, (0, 0, 9, 9)), body)) for n, title in enumerate(["Contents", "References:", "Index of refraction"], 1)]
    assert write_question(FakeSarvam(), listed, "en", []).page == 3


def test_prefers_pages_not_asked_yet():
    two, seen = extract_pages(make_pdf(PAGE_1, PAGE_1), 10), []
    for _ in range(2):
        seen.append(write_question(FakeSarvam({**GOOD, "question": f"{'Why?' * (len(seen) + 1)}"}), two, "en", seen, random.Random(1)))
    assert {q.page for q in seen} == {1, 2}


def test_too_little_text_spends_nothing():
    chat = FakeSarvam()
    with pytest.raises(AppError) as e:
        write_question(chat, extract_pages(make_pdf("Just a title"), 10), "en", [])
    assert e.value.code == "too_little_text" and not chat.calls


# --- API ---

def test_upload_ask_and_source():
    chat = FakeSarvam(GOOD_HI)
    c = client(chat)
    doc = upload(c, make_pdf(PAGE_1)).json()
    assert doc["pages"] == 1
    r = c.post(f"/api/documents/{doc['id']}/questions", json={"language": "hi"})
    q = r.json()
    assert r.status_code == 201 and q["page"] == 1
    assert "points" not in q  # the answer is not sent with the question
    assert "Devanagari" in chat.calls[0][1]["content"]
    src = c.get(f"/api/documents/{doc['id']}/questions/{q['id']}/source").json()
    assert "overshoot the minimum" in src["points"][0]["quote"] and src["points"][0]["boxes"]
    assert c.get(f"/api/documents/{doc['id']}/file").content.startswith(b"%PDF-")


def test_unknown_ids_and_language():
    c = client()
    assert c.post("/api/documents/nope/questions", json={}).status_code == 404
    doc = upload(c, make_pdf(PAGE_1)).json()
    assert c.get(f"/api/documents/{doc['id']}/questions/nope/source").status_code == 404
    assert c.post(f"/api/documents/{doc['id']}/questions", json={"language": "xx"}).status_code == 422


# --- Sarvam wrapper, with the SDK call replaced ---

def sarvam(result):
    chat, seen = SarvamClient(Settings(api_key="test-key")), {}

    def call(**kw):
        seen.update(kw)
        if isinstance(result, Exception):
            raise result
        return result
    chat._client = SimpleNamespace(chat=SimpleNamespace(completions_v2=call))
    return chat, seen


def test_request_sets_model_limits_and_schema():
    message = SimpleNamespace(content='{"a":1}')
    chat, seen = sarvam(SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")]))
    assert chat.json([], "x", {"type": "object"}) == '{"a":1}'
    assert seen["model"] == "sarvam-105b" and seen["max_tokens"] == 2048 and seen["reasoning_effort"] == "low"
    assert seen["response_format"]["json_schema"]["strict"] is True


@pytest.mark.parametrize("error,code", [
    (ApiError(status_code=402), "no_credits"), (ApiError(status_code=403), "bad_key"),
    (ApiError(status_code=429), "rate_limited"), (ApiError(status_code=503), "sarvam_down"),
    (ApiError(status_code=400), "sarvam_rejected"), (httpx.ConnectError("x"), "sarvam_unreachable"),
])
def test_sarvam_errors_are_mapped(error, code):
    with pytest.raises(AppError) as e:
        sarvam(error)[0].json([], "x", {})
    assert e.value.code == code


def test_missing_key_is_reported_and_never_exposed():
    c = client(chat=SarvamClient(Settings()))
    doc = upload(c, make_pdf(PAGE_1)).json()
    r = c.post(f"/api/documents/{doc['id']}/questions", json={})
    assert (r.status_code, r.json()["error"]["code"]) == (503, "no_key")
    assert "secret" not in repr(Settings(api_key="secret"))
    assert "secret" not in client(api_key="secret").get("/api/health").text


def test_points_that_do_not_answer_the_question_are_dropped():
    draft = {**GOOD, "points": [*GOOD["points"], {"point": "A common remedy is to reduce the rate", "passage": 4}]}
    s = FakeSarvam(draft)
    s.probability = lambda state, claims: {
        k: 0.1 if "in different words" in t else 0.05 if "directly answer" in t and "remedy" in state["statements"][k] else 0.9
        for k, t in claims.items()
    }
    page = extract_pages(make_pdf(PAGE_1), 5)[0]
    q = ask_page(s, page, "en", [])
    assert [p.point for p in q.points] == [p["point"] for p in GOOD["points"]]


def test_a_point_about_a_figure_caption_is_left_out():
    """Seen live: "The sigmoid curve saturates near 1 as shown by the figure caption." No student would say that."""
    caption = {"point": "The loss diverges as shown by the figure caption", "passage": 2}
    q = write_question(FakeSarvam({**GOOD, "points": [*GOOD["points"], caption]}), extract_pages(make_pdf(PAGE_1), 10), "en", [])
    assert [p.point for p in q.points] == [p["point"] for p in GOOD["points"]]
    s = FakeSarvam({**GOOD, "points": [GOOD["points"][0], caption]}, GOOD)  # one point is not enough, so it tries again
    assert len(write_question(s, extract_pages(make_pdf(PAGE_1), 10), "en", []).points) == 2 and len(s.calls) == 2


# --- typed answers ---

def test_a_typed_answer_is_marked_like_a_spoken_one():
    c = client()
    doc = f"/api/documents/{upload(c, make_pdf(PAGE_1)).json()['id']}"
    q = f"{doc}/questions/{c.post(f'{doc}/questions', json={}).json()['id']}"
    assert c.post(f"{q}/grade").status_code == 409  # nothing answered yet
    assert c.post(f"{q}/typed", json={"text": "  loss badh jaata hai  "}).json() == {"transcript": "loss badh jaata hai", "language": None}
    first = c.post(f"{q}/grade").json()
    assert first["score"] is not None and len(first["points"]) == 2
    assert c.get(f"{doc}/session").json()["viva"][0]["answer"]["transcript"] == "loss badh jaata hai"
    c.post(f"{q}/typed", json={"text": "a second try"})
    assert c.get(f"{doc}/session").json()["viva"][0]["grade"] is None  # the old marks belong to the old answer


@pytest.mark.parametrize("text", ["", "   ", "x" * 2001])
def test_a_typed_answer_needs_some_text_but_not_too_much(text):
    c = client()
    doc = f"/api/documents/{upload(c, make_pdf(PAGE_1)).json()['id']}"
    q = f"{doc}/questions/{c.post(f'{doc}/questions', json={}).json()['id']}"
    assert c.post(f"{q}/typed", json={"text": text}).status_code == 422


def test_a_question_about_the_worked_example_is_written_again():
    """Seen live: "Why is the unnormalized score calculated as 0.04 in the worked example?" Nobody can answer that by ear."""
    chat = FakeSarvam(bad(question="Why is the step 2 in the worked example?"), bad(topic="learning rate"))
    q = write_question(chat, pages(), "en", [])
    assert "example" not in q.question and len(chat.calls) == 2 and q.topic == "Learning rate"


def test_practising_one_page_gets_a_second_chance():
    chat = FakeSarvam(*[bad(points=GOOD["points"][:1])] * 3, GOOD)
    assert write_question(chat, pages()[1:], "en", []).page == 2 and len(chat.calls) == 4


@pytest.mark.parametrize("written,shown", [
    ("The loss can diverge, as stated in passage 2.", "The loss can diverge."), ("The loss can diverge (passage 2)", "The loss can diverge"),
    ("The loss can diverge (see passages 1 and 2).", "The loss can diverge."), ("The rate falls from 4 to 2", "The rate falls from 4 to 2")])
def test_a_point_never_names_a_passage(written, shown):
    sarvam = FakeSarvam({**GOOD, "points": [GOOD["points"][0], {"point": written, "passage": 2}]})
    page = extract_pages(make_pdf(PAGE_1), 5)[0]
    assert ask_page(sarvam, page, "en", []).points[1].point == shown
