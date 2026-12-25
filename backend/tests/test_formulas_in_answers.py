"""Formulas in answers: LaTeX for the eye, plain symbols for the checks, words for the ear."""

import json

import pytest

from app.formulas import display, mend, readable, sane, spoken, tidy
from app.llm import keep_formulas
from app.pdf import extract_pages
from app.search import Notes
from app.tutor import answer_doubt, translate_answer
from tests.fakes import PAGE_1, FakeSarvam, make_pdf


def st(text, passage=2, **more):
    return {"heading": "", "style": "text", "text": text, "formula": "", "passage": passage, **more}


def ask(sarvam, language="en"):
    return answer_doubt(sarvam, Notes(sarvam, extract_pages(make_pdf(PAGE_1), 60)), "Why?", language, [])


@pytest.mark.parametrize("raw,text", [
    (r'"\frac{1}{2} \theta \nabla \beta \rho \nu \underline{x}"', r"\frac{1}{2} \theta \nabla \beta \rho \nu \underline{x}"),
    (r'"\\frac{1}{2} \\alpha"', r"\frac{1}{2} \alpha"),
    (r'"one\nTwo\ttab \"q\" \u0915"', 'one\nTwo\ttab "q" क')])
def test_backslashes_lost_in_json_come_back(raw, text):
    assert json.loads(mend(raw)) == text


@pytest.mark.parametrize("latex,kept", [("$$V = I R$$", "V = I R"), (r"\frac{1}{2", ""), ("a}{b", ""), (r"\left(x\right)", r"\left(x\right)"), (r"\left(x", ""),
                                        (r"a \rightarrow b", r"a \rightarrow b")])
def test_broken_formulas_are_dropped(latex, kept):
    assert sane(latex) == kept


def test_the_same_formula_is_not_shown_twice():
    assert display("The closed form solution is $w^* = X^T y$.", "w^* = X^T y") == ("The closed form solution is:", "w^* = X^T y")
    assert display("Here $a=b$ holds for all.", "a = b") == ("Here $a=b$ holds for all.", "")
    assert display("It works.", r"X \text{ invertible}") == ("It works.", "")
    assert display("Add them.", "1/R = 1/R_1 + 1/R_2")[1] == r"\frac{1}{R} = \frac{1}{R_1} + \frac{1}{R_2}"


def test_reading_and_speaking():
    text = r"The **best** weight $w^*$ is $(X^T X)^{-1} X^T y$ and costs $5 and $10."
    assert readable(text) == "The best weight w^* is (X^T X)⁻¹ X^T y and costs $5 and $10."
    assert spoken(text).startswith("The best weight w star is X transpose X inverse X transpose y and costs $5")
    assert "$" not in spoken(r"Use $\alpha \frac{\partial L}{\partial w}$.") and "\\" not in spoken(r"Use $\alpha \frac{\partial L}{\partial w}$.")


def test_translation_leaves_formulas_alone():
    texts = ["Here $w^*$ and $x_i$ matter.", "No formula."]
    assert keep_formulas(texts, lambda part: [f"ta {t}" for t in part]) == ["ta Here $w^*$ and $x_i$ matter.", "ta No formula."]
    calls = []
    def loses(part):
        calls.append(part)
        return [t.replace("(2#)", "") for t in part]
    assert keep_formulas(texts, loses)[0] == "Here w^* and x_i matter." and len(calls) == 2


def test_an_answer_has_headings_lists_and_formulas_and_the_check_reads_plain_text():
    asked = []
    sarvam = FakeSarvam({"topic": "Rate", "statements": [
        st("The updates overshoot $w^*$."), st("A lie.", heading="Danger"), st("The loss can diverge.", style="bullet", formula="w = w - g")]},
        yes=lambda t: asked.append(t) or (0.1 if "lie" in t else 0.9))
    d = ask(sarvam)
    assert [(s.text, s.heading, s.style, s.formula) for s in d.statements] == [
        ("The updates overshoot $w^*$.", "", "text", ""), ("The loss can diverge.", "Danger", "bullet", "w = w - g")]
    assert any("overshoot w^*." in t for t in asked) and any("Formula: w = w - g" in t for t in asked) and not any("$" in t for t in asked)


def test_translated_answer_keeps_headings_and_formulas():
    sarvam = FakeSarvam({"topic": "Rate", "statements": [st("The updates overshoot $w^*$.", heading="Rate"), st("The loss can diverge.")]})
    out = translate_answer(sarvam, ask(sarvam), "ta")
    assert out["texts"][0].endswith("overshoot $w^*$.") and out["headings"][0].endswith("Rate") and out["headings"][1] == ""


def test_a_list_of_exam_questions_has_no_formulas_or_headings():
    sarvam = FakeSarvam({"topic": "Exam", "statements": [st("What makes the loss diverge?", heading="Loss", formula="a = b", style="step")]})
    sarvam.meant = {"kind": "overview", "question": "List likely exam questions from these notes."}
    [s] = ask(sarvam).statements
    assert (s.heading, s.formula, s.style) == ("", "", "step") and "questions that an examiner" in sarvam.calls[0][1]["content"]


@pytest.mark.parametrize("formula_is_right", [True, False])
def test_words_keep_their_page_when_only_the_formula_is_new(formula_is_right):
    def yes(t):
        if "Formula:" not in t:
            return 0.9
        return 0.9 if formula_is_right and "standard textbook" in t else 0.1
    sarvam = FakeSarvam({"topic": "Rate", "statements": [st("The updates overshoot the minimum.", formula="w = w - g")]}, yes=yes)
    [s] = ask(sarvam).statements
    assert s.origin == "page" and s.page == 1
    assert (s.formula, s.formula_added) == (("w = w - g", True) if formula_is_right else ("", False))


@pytest.mark.parametrize("written,drawn", [
    (r"L(w) = \frac{1}{N} sum_(i=1)^N || f_w(x_i^0) - y_i^0 ||_2^2", r"L(w) = \frac{1}{N} \sum _{i=1}^N \| f_w(x_i^0) - y_i^0 \| _2^2"),
    ("w_(t+1) = w_t - alpha (partial L)/(partial w) |_w_t", r"w_{t+1} = w_t - \alpha \frac{\partial L}{\partial w} |_{w_t}"),
    ("w_new = w_old - eta * g", r"w_{\text{new}} = w_{\text{old}} - \eta * g"),
    (r"w^* = (X^T X)^{-1} X^T y", r"w^* = (X^T X)^{-1} X^T y"),
    (r"\frac{a}{b} = \sum_{i=1}^{N} x_{ij} + \beta", r"\frac{a}{b} = \sum_{i=1}^{N} x_{ij} + \beta"),
    (r"R = \text{sum of all} + \sqrt{x}", r"R = \text{sum of all} + \sqrt{x}"),
    (r"w_{t+1} = w_t - \alpha \frac{\partial L}{\partial w} \bigg|_{w_t}", r"w_{t+1} = w_t - \alpha \frac{\partial L}{\partial w} \bigg|_{w_t}"),
    (r"\alpha \frac{\partial L}{\\partial w}", r"\alpha \frac{\partial L}{\partial w}"),
    (r"\begin{matrix} a \\ab \end{matrix}", r"\begin{matrix} a \\ab \end{matrix}"),
    ("w^* = (X^T X)^-1 X^T y", "w^* = (X^T X)^{-1} X^T y"),
    ("f(x)/(2)", "f(x)/(2)")])
def test_half_written_formulas_are_completed(written, drawn):
    assert tidy(written) == drawn and tidy(drawn) == drawn


def test_a_repeat_with_a_doubled_backslash_is_still_a_repeat():
    text = r"The update rule is $w = w - \alpha \frac{\partial L}{\partial w}$."
    assert display(text, r"w = w - \alpha \frac{\partial L}{\\partial w}") == ("The update rule is:", r"w = w - \alpha \frac{\partial L}{\partial w}")
