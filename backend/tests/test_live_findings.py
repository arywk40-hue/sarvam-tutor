"""Problems first seen in replies from the live API."""

import random

import pytest

from app.lesson import topics
from app.llm import hindi_words
from app.pdf import Block, Page
from app.quiz import write_mcq
from app.search import Notes
from app.tutor import without_aside
from app.viva import usable_pages
from tests.fakes import GOOD_MCQ, FakeSarvam


def page(number, *lines):
    return Page(number, tuple(Block(t, (0, i * 10, 100, i * 10 + 8)) for i, t in enumerate(lines)))


BODY = "Gradient descent moves the parameters a small step in the direction opposite to the gradient. " * 4
COVER = page(1, "Machine Learning: Course Notes", "Contents. 1. Linear regression. 2. Gradient descent. " + "3. More of it. " * 12)


@pytest.mark.parametrize("said, shown", [
    ("The passage [1] states that a split holds back data.", "A split holds back data."),
    ("The notes say that loss falls.", "Loss falls."),
    ("Loss falls, as stated in passage [2].", "Loss falls."),
    ("The passage of time is a dimension.", "The passage of time is a dimension."),
])
def test_students_never_read_about_passages(said, shown):
    assert without_aside(said) == shown


def test_quiz_explanation_does_not_mention_a_passage():
    draft = {**GOOD_MCQ, "explanation": "The passage [1] states that " + GOOD_MCQ["explanation"]}
    q = write_mcq(FakeSarvam(draft), page(1, BODY), "en", [], 1)
    assert q and "passage" not in q.explanation


def test_nothing_is_asked_about_a_cover_with_contents():
    pages = [COVER, page(2, "Gradient descent", BODY), page(3, "The contents of a cell", BODY)]
    assert sorted(p.number for p in usable_pages(pages, [], random.Random(0))) == [2, 3]


def test_the_name_of_the_document_is_not_a_topic():
    assert topics(Notes(FakeSarvam(), [COVER, page(2, "Gradient descent", BODY)])) == ["Gradient descent"]


def test_hindi_words_in_english_letters_are_put_right():
    assert hindi_words("Overfitting tab होता है jab model noise सीखे।") == "Overfitting तब होता है जब model noise सीखे।"
    assert hindi_words("Open a new tab") == "Open a new tab" and hindi_words("table और tabs") == "table और tabs"
