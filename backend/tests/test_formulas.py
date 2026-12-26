import pytest

from app.formulas import display, plain


@pytest.mark.parametrize("latex, shown", [
    (r"$L(w) = \frac{1}{N} \sum_{i=1}^{N} \| f_w(x_i) - y_i \|_2^2$", "L(w) = 1/N ∑(i=1 to N) ‖ f_w(x_i) - y_i ‖_2²"),
    (r"$w^* = (X^T X)^{-1} X^T y.$", "w^* = (X^T X)⁻¹ X^T y."),
    (r"$w_{t+1} = w_t - \alpha \left. \frac{\partial L}{\partial w} \right|_{w_t}$", "w_(t+1) = w_t - α (∂ L)/(∂ w) |_(w_t)"),
    (r"$D = \{ x_i, y_i \}_{i=1}^{N} \rightarrow \text{Dataset}$", "D = { x_i, y_i }_(i=1)^N → Dataset"),
    (r"Task $\longrightarrow$ Regression.", "Task → Regression."),
    (r"\sqrt{1 - x^2} \leq \hat{y}", "√(1 - x²) ≤ y\u0302"),
    (r"$\frac{\frac{a}{b}}{c}$", "(a/b)/c"),
    ("$x$ and $y$", "x and y"),
])
def test_formulas_read_as_plain_symbols(latex, shown):
    assert plain(latex) == shown


@pytest.mark.parametrize("text", ["It costs $5 and $10 today.", "Use snake_case and a^b.", "सीखने की दर 0.1 है।", "", "R&D {draft}"])
def test_other_text_is_left_alone(text):
    assert plain(text) == text


@pytest.mark.parametrize("broken", [r"\frac{1}{", r"$\sum_{i", "\\", r"\left(", "}{", r"\begin{matrix} 1 & 2 \\ 3 & 4 \end{matrix}", r"\frac" * 200, "{" * 3000])
def test_damaged_formulas_do_not_break_the_app(broken):
    assert "\\" not in plain(broken)


def test_terms_between_dollar_signs_are_shown_as_words():
    assert display("$Decision tree$ और $k$-fold $Cross-validation$ में $MSE$ और $alpha$", "")[0] == "Decision tree और $k$-fold Cross-validation में $MSE$ और $\\alpha$"
    assert display("The line $y = w x + b$ has a slope $w$.", "")[0] == "The line $y = w x + b$ has a slope $w$."
