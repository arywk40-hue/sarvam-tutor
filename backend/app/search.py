"""Find the parts of the notes that answer a question.

Adapted from the earlier project's backend/app/retrieval.py (see REUSED.md): keyword ranking and meaning ranking are
merged with reciprocal rank fusion, and a part whose heading is named in the question is always kept. PostgreSQL full
text search became BM25 in memory, and bge-m3 on a local GPU became Sarvam's embeddings API.
"""

import logging
import math
import re
import threading
import unicodedata
from array import array
from collections import Counter
from dataclasses import dataclass

from app.errors import AppError
from app.pdf import Block, Page
from app.sarvam import Sarvam

log = logging.getLogger(__name__)

RRF_K = 60            # as in the earlier project
FINAL_K = 8           # parts given to the model
NAMED_KEEP = 4        # parts kept because the question names their heading
HEADING_WORDS = 10    # a short line that does not end a sentence is a heading
HEADING_PARTS = 3     # a heading on more parts than this is generic ("Example") and protects nothing
PART_CHARS = 1200
WHOLE_CHARS = 20_000    # of the notes read for a question about all of them
WAIT_SECONDS = 20
QUERY = "task: search result | query: "


@dataclass(frozen=True)
class Part:
    """Neighbouring blocks of one page."""
    page: int
    title: str
    blocks: tuple[Block, ...]

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


def norm(text: str) -> str:
    """Words only, case-folded, so "Gradient-Descent" matches "gradient descent". Marks stay: Hindi vowels are marks."""
    return " ".join(re.findall(r"[\w\u0900-\u0d7f]+", unicodedata.normalize("NFKC", text).casefold().replace("_", " ")))


def _heading(text: str) -> bool:
    return len(text.split()) <= HEADING_WORDS and not re.search(r"[.!?:\u0964]\s*$", text)


def _parts(page: Page) -> list[Part]:
    title = next((b.text for b in page.blocks if _heading(b.text)), "")
    out: list[list[Block]] = []
    size = 0
    for b in page.blocks:
        if not out or size + len(b.text) > PART_CHARS:
            out.append([])
            size = 0
        out[-1].append(b)
        size += len(b.text)
    return [Part(page.number, title, tuple(blocks)) for blocks in out]


def spread(pages: list[Page], max_chars: int) -> list[Page]:
    """As many whole pages as fit, spread evenly, so that a long chapter is not cut off after its start."""
    size = sum(len(b.text) for p in pages for b in p.blocks)
    keep = max(1, min(len(pages), int(len(pages) * max_chars / max(1, size))))
    return [pages[int(i * len(pages) / keep)] for i in range(keep)] if pages else []


class Notes:
    """The searchable notes of one document. Vectors are made once, in the background, while the student types."""

    def __init__(self, sarvam: Sarvam, pages: list[Page]):
        self._sarvam = sarvam
        self.pages = pages
        self.parts = [part for page in pages if page.blocks for part in _parts(page)]
        self._words = [Counter(norm(p.text).split()) for p in self.parts]
        self._lengths = [sum(w.values()) for w in self._words]
        self._seen_in = Counter(w for words in self._words for w in words)
        self._headings: dict[str, set[int]] = {}
        for i, p in enumerate(self.parts):
            for b in p.blocks:
                if _heading(b.text) and (name := re.sub(r"^(\d+ )+", "", norm(b.text))):
                    self._headings.setdefault(name, set()).add(i)
        self._vectors: list[array] | None = None  # 32-bit numbers take an eighth of the memory of a Python list
        self._thread: threading.Thread | None = None
        if len(self.parts) > FINAL_K:  # fewer parts all go to the model, so there is nothing to search
            self._thread = threading.Thread(target=self._embed, daemon=True)
            self._thread.start()

    def _embed(self) -> None:
        try:
            vectors = self._sarvam.embed([f"title: {p.title or 'none'} | text: {p.text}" for p in self.parts])
            self._vectors = [array("f", v) for v in vectors]
        except AppError as e:
            log.warning("notes were not embedded, searching by keywords only: %s", e.code)

    def ready(self) -> bool:
        """True when search by meaning works."""
        if self._thread:
            self._thread.join(WAIT_SECONDS)
        return self._vectors is not None

    def _by_words(self, question: str) -> list[int]:
        """BM25 order of the parts that share a word with the question."""
        n, average = len(self.parts), sum(self._lengths) / len(self.parts) or 1
        scores: dict[int, float] = {}
        for w in set(norm(question).split()):
            if not self._seen_in[w]:
                continue
            rare = math.log(1 + (n - self._seen_in[w] + .5) / (self._seen_in[w] + .5))
            for i, words in enumerate(self._words):
                if f := words[w]:
                    scores[i] = scores.get(i, 0) + rare * f * 2.2 / (f + 1.2 * (.25 + .75 * self._lengths[i] / average))
        return sorted(scores, key=lambda i: (-scores[i], i))

    def _by_meaning(self, questions: list[str]) -> list[list[int]]:
        if not self.ready():
            return []
        try:
            asked = self._sarvam.embed([QUERY + q for q in questions])
        except AppError as e:
            log.warning("question was not embedded, searching by keywords only: %s", e.code)
            return []
        def closeness(q: list[float], i: int) -> float:
            return sum(a * b for a, b in zip(q, self._vectors[i], strict=True))
        return [sorted(range(len(self.parts)), key=lambda i: -closeness(q, i)) for q in asked]

    def _named(self, question: str) -> list[int]:
        q = f" {norm(question)} "
        found = [i for name, ids in sorted(self._headings.items(), key=lambda x: -len(x[0]))
                 if len(name) > 2 and len(ids) <= HEADING_PARTS and f" {name} " in q for i in sorted(ids)]
        return list(dict.fromkeys(found))[:NAMED_KEEP]

    def whole(self, first: int = 0, last: int = 0, only: list[int] | None = None) -> list[Page]:
        """The notes from start to end, or the named pages, for a question about all of it."""
        pages = [p for p in self.pages if p.blocks and (not first or first <= p.number <= last) and (not only or p.number in only)]
        return spread(pages, WHOLE_CHARS)

    def search(self, *wordings: str) -> list[Page]:
        """The best parts, as pages in reading order. The same question can be given in several wordings."""
        if len(self.parts) <= FINAL_K:
            return [p for p in self.pages if p.blocks]
        texts = list(dict.fromkeys(w for w in wordings if w.strip()))
        merged: dict[int, float] = {}
        for ranks in [*(self._by_words(t) for t in texts), *self._by_meaning(texts)]:
            for place, i in enumerate(ranks[:50], 1):
                merged[i] = merged.get(i, 0) + 1 / (RRF_K + place)
        best = sorted(merged, key=lambda i: (-merged[i], i))
        chosen = list(dict.fromkeys([*self._named(" \n ".join(texts)), *best]))[:FINAL_K]
        return [Page(self.parts[i].page, self.parts[i].blocks) for i in sorted(chosen)]
