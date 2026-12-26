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


# --- Formulas in answers. The tutor writes LaTeX, and the browser draws it like a textbook. ---

MATH = re.compile(r"(?<![\\$])\$(?![\s$])([^$\n]{1,300}?)(?<!\s)\$(?![\d$])")  # $x_i$, but not "$5 and $10"
BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
# One backslash before these is a LaTeX command that lost its second backslash in JSON. "\n", "\t", "\f", "\b", "\r" and "\u" are
# valid JSON as well, so "\frac" would silently become a form feed and "rac".
COMMANDS = ("frac text times theta tau tan tanh to top tilde triangle nabla neq ne nu neg not notin beta bar bf big Big bigg Bigg begin binom boxed "
            "bmod boldsymbol rho right rightarrow Rightarrow rangle rceil rfloor forall flat underline underbrace uparrow cup cap").split()
LOST = re.compile(rf"(?<!\\)((?:\\\\)*)\\(?=(?:{'|'.join(sorted(COMMANDS, key=len, reverse=True))})(?![a-z])|[^\"\\/bfnrtu]|u(?![0-9a-fA-F]{{4}}))")


def mend(raw: str) -> str:
    """JSON in which LaTeX backslashes were not doubled, made readable."""
    return LOST.sub(lambda m: m[1] + "\\\\", raw) if "\\" in raw else raw


def sane(latex: str) -> str:
    """The formula without its dollar signs, or nothing if it is broken."""
    latex = re.sub(r"^\s*(?:\$\$?|\\\[|\\\()|(?:\$\$?|\\\]|\\\))\s*$", "", latex).strip()
    bare = re.sub(r"\\[{}]", "", latex)
    depth = 0
    for c in bare:
        depth += (c == "{") - (c == "}")
        if depth < 0:
            return ""
    return "" if depth or "$" in latex or latex.count(r"\left") != latex.count(r"\right") - latex.count(r"\rightarrow") else latex


TERM = r"((?:\\[a-zA-Z]+|[A-Za-z0-9]+)(?:_(?:\w|\{[^{}]*\}))?)"
RELATION = re.compile(r"[=<>]|\\(?:leq?|geq?|neq?|approx|propto|equiv|to|rightarrow|sim)(?![a-z])")


BARE = re.compile(r"(?<![\\a-zA-Z])(alpha|beta|gamma|delta|epsilon|eta|theta|lambda|mu|rho|sigma|phi|omega|sum|partial|nabla|infty|sqrt|times|cdot|approx|leq|geq)"
                  r"(?![a-zA-Z])")
INNER = r"\(((?:[^()]|\([^()]*\))*)\)"  # brackets, with one more pair inside at most
NAMES = r"(new|old|max|min|train|test|total|pred|true|avg|in|out|final|initial)"


def tidy(latex: str) -> str:
    """The way a textbook prints it, also when the model wrote half of it as plain text: sum_(i=1)^N, (partial L)/(partial w), w_new."""
    if "\\begin" not in latex:  # outside a matrix, \\partial with two backslashes is one too many
        latex = re.sub(r"\\{2,}(?=[a-zA-Z]{2})", lambda _: "\\", latex)
    out = re.sub(r"\\(?:text|mathrm)\{\s*([a-zA-Z]+)\s*\}", lambda m: "\\" + m[1] + " " if m[1] in GREEK.values() else m[0], latex)
    words: list[str] = []  # \text{...} is prose: "sum" stays a word in there

    def keep(m: re.Match) -> str:
        words.append(m[0])
        return f"\x00{len(words) - 1}\x00"

    out = re.sub(r"\\(?:text|mathrm|operatorname|mathbf|begin|end)\{[^{}]*\}", keep, out)
    out = BARE.sub(r"\\\1 ", out)
    out = re.sub(rf"\\sqrt\s*{INNER}", r"\\sqrt{\1}", out)
    out = re.sub(r"([_^])\s*-\s*(\d+|[a-zA-Z])", r"\1{-\2}", out)  # ^-1 would raise only the minus sign
    out = re.sub(rf"([_^])\s*{INNER}", r"\1{\2}", out)
    out = re.sub(rf"(?<![\w}}\\]){INNER}\s*/\s*{INNER}", r"\\frac{\1}{\2}", out) if "/" in out else out
    out = re.sub(rf"_(?:\{{\s*{NAMES}\s*\}}|{NAMES}(?![a-zA-Z]))", lambda m: f"_{{\\text{{{m[1] or m[2]}}}}}", out)
    out = re.sub(r"_([A-Za-z]_(?:\w|\{[^{}]*\}))", r"_{\1}", out)  # |_w_t has two indexes in a row, which cannot be drawn
    out = re.sub(r"(?<!\|)\|\|(?!\|)", lambda _: r"\| ", out)
    out = re.sub("\x00(\\d+)\x00", lambda m: words[int(m[1])], out)
    return re.sub(r" {2,}", " ", out).strip()


WORDS = re.compile(r"[A-Za-z]{3,}(?:[ -]+[A-Za-z]{2,})+|[A-Za-z]{5,}")


def _span(m: re.Match) -> str:
    """Hindi answers sometimes put English terms between dollar signs. "Decision tree" is words, not a product of letters."""
    inner = tidy(m[1]).strip()
    return m[1].strip() if WORDS.fullmatch(m[1].strip()) and m[1].strip().casefold() not in GREEK.values() else f"${inner}$"


def display(text: str, formula: str) -> tuple[str, str]:
    """A statement and the formula under it, without showing the same thing twice."""
    text, formula = MATH.sub(_span, text), tidy(sane(formula)).strip()
    text = re.sub(r"\$\s+(?=[.,;:?!](?:\s|$))", "$", text)
    if not RELATION.search(formula):  # one symbol, or words, does not deserve a line of its own
        return text, ""
    same = lambda a, b: re.sub(r"[\s.,{}]", "", a) == re.sub(r"[\s.,{}]", "", b)  # noqa: E731
    twice = [m for m in MATH.finditer(text) if same(m[1], formula)]
    formula = re.sub(rf"(?<![\w}}\\]){TERM}\s*/\s*{TERM}(?![\w{{^(])", r"\\frac{\1}{\2}", formula)
    if twice:
        end = twice[-1]
        if len(twice) == 1 and not text[end.end():].strip(" .:") and len(text[:end.start()].split()) > 2:
            return text[:end.start()].rstrip(" :,") + ":", formula
        return text, ""
    return text, formula


def readable(text: str) -> str:
    """The same text with plain symbols, for the checking model and for translation."""
    return BOLD.sub(r"\1", MATH.sub(lambda m: plain(m[1]), text))


GREEK = dict(zip("αβγδεζηθκλμνξπρστφχψωΔΣΩ", "alpha beta gamma delta epsilon zeta eta theta kappa lambda mu nu xi pi rho sigma tau phi chi psi omega delta sigma omega".split(), strict=True))
SAID = [(r"∑\(([^()]*?)=([^()]*?) to ([^()]*?)\)", r" the sum from \1 equals \2 to \3 of "), (r"\^\(?[*]\)?", " star "), (r"\^\(?[T⊤]\)?(?![a-z])", " transpose "),
        (r"\^\(?-1\)?|⁻¹", " inverse "), (r"\^2|²", " squared "), (r"\^3|³", " cubed "), (r"\^", " to the power "), ("_", " "), ("=", " equals "),
        (r"\+", " plus "), (r"(?<=[\w)\s])-(?=[\w(\s])", " minus "), ("−", " minus "), ("/", " over "), ("√", " the square root of "), ("[×·]", " times "),
        ("≤", " is at most "), ("≥", " is at least "), ("<", " is less than "), (">", " is greater than "), ("≠", " is not equal to "), ("≈", " is about "),
        ("∂", " d "), ("∑", " the sum of "), ("∇", " the gradient of "), ("→", " goes to "), ("∞", " infinity "), ("[‖|(){}\\[\\]]", " ")]


def spoken(text: str) -> str:
    """The text as a teacher would read it aloud: $w^*$ is "w star"."""
    def say(m: re.Match) -> str:
        t = re.sub(r"(?<=\d)\s*Ω", " ohms", plain(m[1]))
        for pattern, words in SAID:
            t = re.sub(pattern, words, t)
        return " ".join("".join(f" {GREEK[c]} " if c in GREEK else c for c in t).split())
    return BOLD.sub(r"\1", MATH.sub(say, text))
