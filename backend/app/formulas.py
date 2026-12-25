r"""Formulas in scanned notes arrive as LaTeX. Students read, and Bulbul says, plain symbols: \frac{1}{N} becomes 1/N."""

import re

SYMBOLS = {
    **dict(zip("alpha beta gamma delta epsilon varepsilon zeta eta theta kappa lambda mu nu xi pi rho sigma tau phi varphi chi psi omega".split(),
               "αβγδεεζηθκλμνξπρστφφχψω", strict=True)),
    **dict(zip("Gamma Delta Theta Lambda Pi Sigma Phi Psi Omega".split(), "ΓΔΘΛΠΣΦΨΩ", strict=True)),
    **dict(zip("sum prod int partial nabla infty times cdot div pm leq le geq ge neq ne approx equiv sim propto in notin subset subseteq cup cap forall exists".split(),
               "∑∏∫∂∇∞×·÷±≤≤≥≥≠≠≈≡~∝∈∉⊂⊆∪∩∀∃", strict=True)),
    **dict.fromkeys("rightarrow to longrightarrow mapsto longmapsto implies Rightarrow Longrightarrow".split(), "→"),
    **dict.fromkeys("leftarrow longleftarrow gets".split(), "←"), "downarrow": "↓", "uparrow": "↑", "leftrightarrow": "↔", "iff": "↔", "Leftrightarrow": "↔",
    "ldots": "...", "cdots": "...", "dots": "...", "vdots": "...", "top": "T", "|": "‖", "Vert": "‖", "prime": "′", "circ": "°", "langle": "⟨", "rangle": "⟩",
    **dict.fromkeys("left right quad qquad displaystyle limits big Big bigg Bigg".split(), " "),
}
ACCENTS = {"hat": "\u0302", "widehat": "\u0302", "bar": "\u0304", "overline": "\u0304", "tilde": "\u0303", "vec": "\u20d7", "dot": "\u0307"}
UP = str.maketrans("0123456789+-n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ")
DOWN = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")
PART = r"\s*(?:\{([^{}]*)\}|(\\[a-zA-Z]+|[^\s{}\\]))"  # one argument: {...} without braces inside, a command or one character


def _group(text: str) -> str:
    text = text.strip()
    return text if re.fullmatch(r"[^\W_]*[₀-₉⁰¹²³⁴-⁹]*", text) else f"({text})"


def _script(kind: str, text: str) -> str:
    text, table = text.strip(), UP if kind == "^" else DOWN
    if text and all(ord(c) in table for c in text):
        return text.translate(table)
    return f"{kind}{_group(text)}"


def plain(text: str) -> str:
    # Dollar signs around a formula, but not prices such as "$5 and $10".
    text = re.sub(r"\$\$?([^$]+?)\$?\$", lambda m: m[1] if re.search(r"[\\^_={}]", m[1]) or re.fullmatch(r"\s*[A-Za-z]\s*", m[1]) else m[0], text)
    if "\\" not in text and not re.search(r"[\^_]\{", text):
        return text
    text = re.sub(r"\\[()\[\]]|\\(?:begin|end)\s*\{[^{}]*\}(?:\{[lcr|]+\})?", " ", text)
    text = re.sub(r"\\\\", "; ", text).replace("&", " ")
    text = re.sub(r"\\([{}])", lambda m: "\u0001" if m[1] == "{" else "\u0002", text)  # brackets that are shown
    text = re.sub(r"\\[,;:! ]", " ", text)
    text = re.sub(r"\\(?:left|right)\s*\.?(?![a-zA-Z])", "", text)
    before = None
    while before != text:  # from the inside out
        before = text
        text = re.sub(r"\\(?:text|textbf|textit|mathrm|mathbf|mathit|mathcal|mathbb|boldsymbol|operatorname\*?)\s*\{([^{}]*)\}", r"\1", text)
        text = re.sub(rf"\\({'|'.join(ACCENTS)})(?![a-zA-Z]){PART}", lambda m: (m[2] or m[3] or "").strip() + ACCENTS[m[1]], text)
        text = re.sub(r"\\(sum|prod|int)\s*_\s*\{([^{}]*)\}\s*\^" + PART, lambda m: f"{SYMBOLS[m[1]]}({m[2]} to {m[3] or m[4]}) ", text)
        text = re.sub(rf"\\[dt]?frac{PART}{PART}", lambda m: f"{_group(m[1] or m[2] or '')}/{_group(m[3] or m[4] or '')}", text)
        text = re.sub(r"\\sqrt\s*\{([^{}]*)\}", lambda m: f"√{_group(m[1])}", text)
        text = re.sub(r"([\^_])\s*\{([^{}\\]*)\}", lambda m: _script(m[1], m[2]), text)
        text = re.sub(r"\\([a-zA-Z]+|\|)", lambda m: SYMBOLS.get(m[1], m[0]), text)
    text = re.sub(r"\^([0-9n])(?!\w)", lambda m: m[1].translate(UP), text)
    text = re.sub(r"\\([a-zA-Z]+)", r"\1", text)  # an unknown command keeps its name
    text = text.replace("{", "").replace("}", "").replace("\\", "").replace("\u0001", "{").replace("\u0002", "}")
    return re.sub(r"\s+([,.)])", r"\1", " ".join(text.split()))
