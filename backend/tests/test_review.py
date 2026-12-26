"""Problems found in the review of Dec 24, and quizzes and papers about chosen pages."""

import pytest

from app.errors import AppError
from app.limits import cost
from app.store import Store
from tests.test_paper import begin
from tests.test_session import Everything


def test_notes_in_use_are_not_dropped():
    store = Store(2.5)  # room for two empty documents of about 1 MB
    a, b = store.add("me", "a", b"", []), store.add("me", "b", b"", [])
    store.get("me", a.id)
    store.add("me", "c", b"", [])
    assert store.get("me", a.id) is a
    with pytest.raises(AppError):
        store.get("me", b.id)


def test_room_is_counted_in_memory_not_in_documents():
    store = Store(50)
    small = [store.add("me", "s", b"x" * 500_000, []) for _ in range(20)]
    assert all(store.get("me", d.id) for d in small)
    big = store.add("me", "b", b"x" * 40_000_000, [])
    kept = sum(("me", d.id) in store._docs for d in small)
    assert store.get("me", big.id) is big and 0 < kept < 10
    huge = store.add("me", "h", b"x" * 90_000_000, [])  # the notes just added always stay
    assert list(store._docs) == [("me", huge.id)]


def test_choosing_an_option_is_free_but_a_viva_answer_is_not():
    assert cost("POST", "/api/documents/x/quiz/y/answer") == 0
    assert cost("POST", "/api/documents/x/quiz") == 1 == cost("POST", "/api/documents/x/questions/y/answer")


def test_blank_text_is_refused():
    c, doc, _, _ = begin(Everything())
    assert c.post(f"{doc}/doubts", json={"question": "    "}).status_code == 422
    assert c.post(f"{doc}/lessons", json={"topic": "    "}).status_code == 422


def test_quiz_and_paper_stay_on_the_chosen_pages():
    c, doc, _, _ = begin(Everything())
    quiz = c.post(f"{doc}/quiz", json={"first": 3, "last": 4}).json()
    pages = {c.post(f"{doc}/quiz/{q['id']}/answer", json={"choice": 0}).json()["page"] for q in quiz}
    assert pages and pages <= {3, 4}
    paper = c.post(f"{doc}/papers", json={"first": 6, "last": 9}).json()
    c.post(f"{doc}/papers/{paper['id']}/start")
    result = c.post(f"{doc}/papers/{paper['id']}/hand-in", json={}).json()
    assert {q["page"] for q in result["questions"]} <= {6, 7, 8, 9}


@pytest.mark.parametrize("pages", [{"first": 5, "last": 2}, {"first": 99}])
def test_a_range_without_pages_is_refused(pages):
    c, doc, _, _ = begin(Everything())
    r = c.post(f"{doc}/quiz", json=pages)
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_pages"
