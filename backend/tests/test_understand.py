"""Students ask in any words. These tests cover what happens after the message is understood, and when it is not."""

import pytest

from app.errors import AppError
from app.pdf import extract_pages
from app.search import Notes
from app.tutor import answer_doubt, without_aside
from app.understand import named_page, named_pages, outline, understand
from tests.fakes import GOOD_ANSWER, PAGE_1, FakeSarvam, make_pdf

FILLER = "Photosynthesis happens in green leaves and needs light."
MIXED = {"topic": "Rate", "statements": [
    {"text": "The updates overshoot the minimum.", "passage": 2}, {"text": "A gradient is a slope.", "passage": 0}]}


def pages(*texts):
    return extract_pages(make_pdf(*texts), 60)


def ask(sarvam, question, texts=(PAGE_1,), language="en", earlier=(), **kw):
    return answer_doubt(sarvam, Notes(sarvam, pages(*texts)), question, language, list(earlier), **kw)


def meaning(**meant):
    s = FakeSarvam(GOOD_ANSWER)
    s.meant = meant
    return s


def test_a_question_about_the_whole_lecture_reads_all_of_it():
    long = [f"{FILLER} Leaf {i}." for i in range(1, 21)] + [PAGE_1]
    sarvam = meaning(kind="overview", question="Explain what the notes teach.", detail=True)
    sarvam.cover = "none"  # the old check called such questions too vague
    d = ask(sarvam, "what is my professor trying to teach", long)
    sent = sarvam.calls[0][1]["content"]
    assert d.found and d.mode == "detailed" and "big picture" in sent and "page 1 to page 21" in sent
    assert all(f"Leaf {i}." in sent for i in range(1, 21)) and "overshoot" in sent


def test_a_named_page_is_the_one_that_is_read():
    texts = [f"{FILLER} Leaf {i}." for i in range(1, 13)]
    sarvam = meaning(kind="question", first_page=3, last_page=3)
    ask(sarvam, "page 3 samjhao", texts)
    sent = sarvam.calls[0][1]["content"]
    assert "Leaf 3." in sent and "Leaf 4." not in sent


@pytest.mark.parametrize("message, wanted", [
    ("Explain pages 2, 6 and 7 from the basics", [2, 6, 7]), ("explain pages 2 to 5", [2, 3, 4, 5]), ("pages 3-5, 8", [3, 4, 5, 8]),
    ("page 2 se 5 tak samjhao", [2, 3, 4, 5]), ("page 3 aur page 8 samjhao", [3, 8]), ("पेज 2 और 4 समझाओ", [2, 4]), ("slides 4 & 5", [4, 5]),
    ("pages 11, 12 and 40", [11, 12]), ("page 3 samjhao", []), ("page 3 and 2 examples", []), ("page 4, 5 marks answer", []), ("2 and 5", []),
])
def test_several_named_pages_are_read_exactly(message, wanted):
    assert named_pages(message, list(range(1, 13))) == wanted


def test_pages_between_the_named_ones_are_left_out():
    texts = [f"{FILLER} Leaf {i}." for i in range(1, 13)]
    sarvam = meaning(kind="overview", first_page=2, last_page=7)
    ask(sarvam, "Explain pages 2, 6 and 7", texts)
    sent = sarvam.calls[0][1]["content"]
    assert all(f"Leaf {i}." in sent for i in (2, 6, 7)) and not any(f"Leaf {i}." in sent for i in (3, 4, 5, 8))
    assert any("nothing cites page" in m["content"] for call in sarvam.calls[1:] for m in call)   # the first draft skipped pages


def test_a_page_that_does_not_exist_is_ignored():
    sarvam = meaning(first_page=99, last_page=99)
    assert understand(sarvam, Notes(sarvam, pages(PAGE_1)), "page 99", []).first_page == 0


def test_search_uses_the_corrected_question_and_the_doubt_before():
    texts = [f"{FILLER} Leaf {i}." for i in range(20)] + [PAGE_1]
    first = ask(FakeSarvam(GOOD_ANSWER), "Why does a large learning rate fail?")
    sarvam = meaning(question="Why does a large learning rate overshoot?", topics=["learning rate"])
    ask(sarvam, "but y", texts, earlier=[first])
    sent = sarvam.calls[0][1]["content"]
    assert "overshoot the minimum and the loss" in sent and "What the student means: Why does a large" in sent
    assert "Why does a large learning rate fail?" in sarvam.read[0] and "The updates overshoot" in sarvam.read[0]


def test_small_talk_gets_a_reply_and_costs_one_call():
    sarvam = meaning(kind="small_talk", reply="Hello! Try the Quiz tab.")
    d = ask(sarvam, "hi")
    assert [(s.text, s.origin, s.page) for s in d.statements] == [("Hello! Try the Quiz tab.", "chat", None)] and d.found and not sarvam.calls


def test_background_is_marked_and_a_wrong_fact_is_dropped():
    assert [s.origin for s in ask(FakeSarvam(MIXED, yes=lambda t: 0.9 if "overshoot" in t or "standard textbook" in t else 0.1), "why").statements] == ["page", "general"]
    assert [s.origin for s in ask(FakeSarvam(MIXED, yes=lambda t: 0.9 if "overshoot" in t else 0.1), "why").statements] == ["page"]


def test_background_that_contradicts_the_notes_is_dropped():
    yes = lambda t: 0.9 if "overshoot" in t or "standard textbook" in t or "say the opposite" in t else 0.1  # noqa: E731
    assert [s.origin for s in ask(FakeSarvam(MIXED, yes=yes), "why").statements] == ["page"]


def test_an_answer_from_outside_the_notes_says_so():
    outside = {"topic": "Kohli", "statements": [{"text": "Virat Kohli plays cricket.", "passage": 0}]}
    d = ask(FakeSarvam(outside, yes=lambda t: 0.9 if "standard textbook" in t else 0.1), "who is virat kohli")
    assert not d.found and [(s.origin, s.page) for s in d.statements] == [("general", None)]


@pytest.mark.parametrize("chosen,wrote,asked,answered", [("en", "en", "", "en"), ("en", "hi", "", "hi"), ("ta", "hi", "", "ta"), ("hi", "en", "", "hi"), ("en", "en", "ta", "ta")])
def test_the_answer_is_in_the_language_the_student_wants(chosen, wrote, asked, answered):
    assert ask(meaning(wrote=wrote, asked_language=asked), "x kya hai", language=chosen).language == answered


def test_an_english_message_taken_for_hindi_still_gets_an_english_answer():
    assert ask(meaning(wrote="hi"), "can we explain the topic from basic").language == "en"


@pytest.mark.parametrize("broken", [{"kind": "small_talk"}, {"kind": "nonsense"}])
def test_a_useless_reading_of_the_question_does_not_stop_the_answer(broken):
    d = ask(meaning(**broken), "Why does a large learning rate fail?")
    assert d.found and len(d.statements) == 2


def test_errors_of_the_service_are_still_reported():
    sarvam = FakeSarvam(GOOD_ANSWER)
    sarvam.meant = AppError(402, "no_credits", "x")
    with pytest.raises(AppError) as e:
        ask(sarvam, "why?")
    assert e.value.code == "no_credits"


def test_the_outline_of_a_long_book_stays_short():
    book = pages(*[f"{FILLER} Leaf {i}." * 6 for i in range(1, 60)])
    text = outline(Notes(FakeSarvam(), book))
    assert len(text) < 5000 and text.startswith("Page 1:") and "Page 5" in text


def test_a_passage_label_at_the_end_of_the_text_is_removed():
    assert without_aside("It projects the data onto them. passage:33,34") == "It projects the data onto them."
    assert without_aside("Current is charge divided by time. passage 8,9") == "Current is charge divided by time."
    assert without_aside("Labels are not used (passage: 0)") == "Labels are not used"


@pytest.mark.parametrize("message,page", [
    ("2nd page", 2), ("page 3 samjhao", 3), ("explain pg no. 4", 4), ("पेज 5 समझाओ", 5), ("last page explain", 6), ("first slide", 1),
    ("page 40", 0), ("compare page 2 and page 3", 0), ("what is on this page", 0), ("why 3 pages of proof", 0)])
def test_a_named_page_is_found_in_the_message(message, page):
    assert named_page(message, [1, 2, 3, 4, 5, 6]) == page


def test_a_real_question_is_not_brushed_aside_as_small_talk():
    class Second(FakeSarvam):
        def choose(self, state, questions):
            return {"kind": {"teach": 0.9, "talk": 0.05, "today": 0.03, "unclear": 0.02}}
    sarvam = Second(GOOD_ANSWER)
    sarvam.meant = {"kind": "small_talk", "reply": "Which topic do you mean?"}
    d = ask(sarvam, "photosynthesis kya hota hai")
    assert [s.origin for s in d.statements] == ["page", "page"]


def test_an_overview_that_stops_early_is_sent_back_once():
    early = {"topic": "All", "statements": [{"text": "Photosynthesis happens in green leaves.", "passage": 1}]}
    sarvam = meaning(kind="overview")
    sarvam.replies = [early]
    d = ask(sarvam, "explain all", [f"{FILLER} Leaf {i}." for i in range(1, 9)])
    assert len(sarvam.calls) == 2 and "go on to page 8" in sarvam.calls[1][-1]["content"] and d.found
