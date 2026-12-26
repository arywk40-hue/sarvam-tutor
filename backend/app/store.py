"""In-memory storage: one process, cleared on restart. The documents that were not used for the longest time are dropped first.

Every visitor has a space of their own. A document is found only together with its owner, so knowing its id is not enough."""

import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field

from app.errors import AppError
from app.lesson import Lesson
from app.paper import Paper, cover
from app.pdf import Page
from app.quiz import Mcq
from app.sarvam import Transcript
from app.search import Notes
from app.summary import Summary
from app.tutor import Doubt
from app.viva import Grade, Question


@dataclass
class VivaTurn:
    question: Question
    answer: Transcript | None = None
    grade: Grade | None = None
    followed: bool = False  # a follow-up question was asked


@dataclass
class QuizTurn:
    question: Mcq
    choice: int | None = None


@dataclass
class DoubtTurn:
    doubt: Doubt
    texts: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # translations by BCP-47 code


@dataclass
class Document:
    owner: str
    id: str
    name: str
    data: bytes
    pages: list[Page]
    url: str = ""   # where it came from, for notes added by link
    note: str = ""  # something the student should know about that link
    read: set[int] = field(default_factory=set)  # scanned pages whose text was read
    viva: dict[str, VivaTurn] = field(default_factory=dict)
    quiz: dict[str, QuizTurn] = field(default_factory=dict)
    doubts: dict[str, DoubtTurn] = field(default_factory=dict)
    quiz_now: list[str] = field(default_factory=list)  # the questions of the latest quiz
    lessons: dict[str, Lesson] = field(default_factory=dict)
    summaries: dict[str, Summary] = field(default_factory=dict)
    papers: dict[str, Paper] = field(default_factory=dict)
    notes: Notes | None = None  # set by main; rebuilt when a scan adds text
    speech: OrderedDict[str, bytes] = field(default_factory=OrderedDict)  # a replay costs nothing

    @property
    def size(self) -> int:
        """About how many bytes of memory this takes: the PDF, the text and vectors of its pages, and saved speech."""
        return len(self.data) + 1_000_000 + 20_000 * len(self.pages) + sum(map(len, list(self.speech.values())))


class Store:
    def __init__(self, max_mb: float = 500) -> None:
        self._max = max_mb * 1_000_000
        self._docs: OrderedDict[tuple[str, str], Document] = OrderedDict()
        self._lock = threading.Lock()

    def add(self, owner: str, name: str, data: bytes, pages: list[Page], url: str = "", note: str = "",
            old_id: str | None = None) -> Document:
        """`old_id` brings back notes that a restart lost, so an open page can go on. It never replaces notes."""
        doc = Document(owner, old_id or new_id(), name, data, pages, url, note)
        with self._lock:
            if known := self._docs.get((owner, doc.id)):
                return known
            self._docs[owner, doc.id] = doc
        self.trim()
        return doc

    def trim(self) -> None:
        """Make room. The notes used last always stay, however big they are."""
        with self._lock:
            total = sum(d.size for d in self._docs.values())
            while total > self._max and len(self._docs) > 1:
                total -= self._docs.popitem(last=False)[1].size

    def get(self, owner: str, doc_id: str) -> Document:
        with self._lock:
            doc = self._docs.get((owner, doc_id))
            if doc:
                self._docs.move_to_end((owner, doc_id))  # someone is studying these: drop others first
        if doc is None:
            raise AppError(404, "notes_gone", "The server no longer has these notes. Add them again.")
        return doc

    def remove(self, owner: str, doc_id: str) -> None:
        with self._lock:
            self._docs.pop((owner, doc_id), None)

    def remove_all(self, owner: str) -> None:
        with self._lock:
            for key in [k for k in self._docs if k[0] == owner]:
                del self._docs[key]


def new_id() -> str:
    return uuid.uuid4().hex


def turn[T](turns: dict[str, T], turn_id: str) -> T:
    try:
        return turns[turn_id]
    except KeyError:
        raise AppError(404, "not_found", "The server restarted and lost this one. Start a new one.") from None


def public_question(qid: str, t: VivaTurn) -> dict:
    """The expected points stay on the server until the student answers or asks for them."""
    return {"id": qid, **t.question.model_dump(exclude={"points", "written"})}


def public_mcq(qid: str, q: Mcq) -> dict:
    return {"id": qid, "topic": q.topic, "question": q.question, "options": q.options, "language": q.language}


def mcq_result(t: QuizTurn) -> dict:
    q = t.question
    return {"choice": t.choice, "answer": q.answer, "explanation": q.explanation, "page": q.page, "quote": q.quote, "boxes": q.boxes}


def session(doc: Document) -> dict:
    """Everything a refreshed page needs to go on where the student was. No answer that was not shown yet."""
    lesson = next(reversed(list(doc.lessons.items())), None)
    paper = next(reversed(list(doc.papers.items())), None)
    quiz = [(i, doc.quiz[i]) for i in list(doc.quiz_now)]
    return {
        "doubts": [{"id": i, **t.doubt.model_dump()} for i, t in list(doc.doubts.items())],
        "viva": [{"q": public_question(i, t), "followed": t.followed, "grade": t.grade and t.grade.model_dump(),
                  "answer": t.answer and {"transcript": t.answer.text, "language": t.answer.language}} for i, t in list(doc.viva.items())],
        "quiz": {"questions": [public_mcq(i, t.question) for i, t in quiz],
                 "results": {i: mcq_result(t) for i, t in quiz if t.choice is not None}},
        "lesson": lesson and {"id": lesson[0], **lesson[1].model_dump()},
        "paper": paper and {"cover": {"id": paper[0], **cover(paper[1])}, "started": paper[1].started is not None, "result": paper[1].result},
    }


def report(doc: Document) -> list[dict]:
    """One row per page that was practised, weakest first. Doubts do not count: asking is not a mistake."""
    rows: dict[int, dict] = {}

    def add(page: int, topic: str, score: float) -> None:
        row = rows.setdefault(page, {"page": page, "topic": topic, "scores": []})
        row["scores"].append(score)
    for v in list(doc.viva.values()):
        if v.grade and v.grade.score is not None:
            add(v.question.page, v.question.topic, v.grade.score)
    for m in list(doc.quiz.values()):
        if m.choice is not None:
            add(m.question.page, m.question.topic, float(m.choice == m.question.answer))
    for p in list(doc.papers.values()):
        for r in p.result["questions"] if p.result else ():
            if r["out_of"]:
                add(r["page"], r["topic"], max(0, r["marks"]) / r["out_of"])  # a penalty is exam scoring, not negative knowledge
    return sorted(({"page": r["page"], "topic": r["topic"], "answers": len(r["scores"]),
                    "score": sum(r["scores"]) / len(r["scores"])} for r in rows.values()), key=lambda r: (r["score"], r["page"]))
