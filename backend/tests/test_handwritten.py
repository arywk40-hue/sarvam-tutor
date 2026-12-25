"""Handwritten notes and slides: short lines, formulas and open questions."""

from app.llm import SHORT_PAGE, number, supported
from app.pdf import Block, Page
from app.sarvam import ScanBlock
from tests.fakes import GOOD_ANSWER, PAGE_1, FakeSarvam, make_scan
from tests.test_study import ask, start

LINES = ["Approach 1 using linear regression", "nice convex function with unique global minimum", "Hidden nodes ??"]


def page(*lines):
    return Page(1, tuple(Block(t, (0, i * 10, 100, i * 10 + 8)) for i, t in enumerate(lines)))


def test_a_short_line_is_checked_together_with_its_page():
    cited, _ = number([page(*LINES)], 10_000)
    p = cited[2]
    assert p.text == LINES[1] and p.context.startswith(LINES[1]) and LINES[0] in p.context  # the quote stays the line itself
    long, _ = number([page(*LINES, "word " * SHORT_PAGE)], 10_000)
    assert LINES[0] not in long[2].context


def test_writer_and_checker_are_told_that_open_questions_are_not_facts():
    asked = []
    f = FakeSarvam(GOOD_ANSWER, yes=lambda text: asked.append(text) or 0.9)
    ask(f)
    assert "open questions" in f.calls[0][0]["content"] and "only asks about it" in asked[0]
    assert supported(f, []) == []


def test_an_answer_that_lost_half_of_its_statements_says_it_may_be_incomplete():
    texts = [s["text"] for s in GOOD_ANSWER["statements"]]
    assert len(texts) > 1
    d = ask(FakeSarvam(GOOD_ANSWER, yes=lambda t: 0.9 if t.endswith(texts[0]) else 0.1))
    assert d.found and len(d.statements) == 1 and d.partly


def test_formulas_of_a_scan_are_readable():
    f = FakeSarvam(blocks=[ScanBlock(1, r"Loss $L = \frac{1}{N}$ " + PAGE_1, (0.1, 0.2, 0.9, 0.5))])
    c, doc, _ = start(f, make_scan(""))
    assert c.post(f"{doc}/scan", json={}).status_code == 200
    q = c.post(f"{doc}/doubts", json={"question": "loss?"})
    assert "Loss L = 1/N" in f.calls[-1][1]["content"] and "\\frac" not in q.text
