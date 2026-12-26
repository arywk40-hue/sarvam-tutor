"""A student's vivas, quizzes, lessons and papers as one sealed file, which the student's own browser keeps.

The server forgets everything when it restarts, and a free host has no disk that lasts. So the browser brings this file back with
the notes. It holds answer keys, so it is encrypted: the browser can keep it, but nobody can read or change it there."""

import base64
import hashlib
import hmac
import secrets
import zlib

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ValidationError

from app.lesson import Lesson
from app.llm import Language
from app.paper import Paper, Scheme
from app.quiz import Mcq
from app.sarvam import Transcript
from app.store import Document, QuizTurn, VivaTurn
from app.summary import Summary
from app.viva import Grade, Question

MAX_BYTES = 4_000_000


class SavedViva(BaseModel):
    question: Question
    said: str | None
    language: str | None
    grade: Grade | None
    followed: bool


class SavedQuiz(BaseModel):
    question: Mcq
    choice: int | None


class SavedPaper(BaseModel):
    language: Language
    mcqs: dict[str, Mcq]
    written: dict[str, Question]
    scheme: Scheme
    started: float | None  # the time of day, so the clock of a running paper goes on
    result: dict | None


class Work(BaseModel):
    doc: str
    viva: dict[str, SavedViva]
    quiz: dict[str, SavedQuiz]
    quiz_now: list[str]
    lessons: dict[str, Lesson]
    summaries: dict[str, Summary]
    papers: dict[str, SavedPaper]


def _work(doc: Document) -> Work:
    return Work(
        doc=doc.id, quiz_now=list(doc.quiz_now), lessons=dict(doc.lessons), summaries=dict(doc.summaries),
        viva={i: SavedViva(question=t.question, said=t.answer and t.answer.text, language=t.answer and t.answer.language, grade=t.grade, followed=t.followed)
              for i, t in list(doc.viva.items())},
        quiz={i: SavedQuiz(question=t.question, choice=t.choice) for i, t in list(doc.quiz.items())},
        papers={i: SavedPaper(language=p.language, mcqs=p.mcqs, written=p.written, scheme=p.scheme, started=p.started, result=p.result)
                for i, p in list(doc.papers.items())})


class Seal:
    """Keys that stay the same after a restart, because they are made from a secret that the server already has."""

    def __init__(self, secret: str) -> None:
        root = secret.encode() or secrets.token_bytes(32)
        self._fernet = Fernet(base64.urlsafe_b64encode(hmac.digest(root, b"sarvam-tutor work", "sha256")))
        self._signing = hmac.digest(root, b"sarvam-tutor names", "sha256")

    def pack(self, doc: Document) -> bytes:
        return self._fernet.encrypt(zlib.compress(_work(doc).model_dump_json().encode()))

    def unpack(self, doc: Document, sealed: bytes) -> bool:
        """Put the work back. What the document already has stays as it is. False when the file is not ours or is from another time."""
        try:
            work = Work.model_validate_json(zlib.decompress(self._fernet.decrypt(sealed)))
        except (InvalidToken, ValidationError, zlib.error, ValueError):
            return False
        if work.doc != doc.id:
            return False
        for i, t in work.viva.items():
            doc.viva.setdefault(i, VivaTurn(t.question, None if t.said is None else Transcript(t.said, t.language), t.grade, t.followed))
        for i, q in work.quiz.items():
            doc.quiz.setdefault(i, QuizTurn(q.question, q.choice))
        for i, p in work.papers.items():
            doc.papers.setdefault(i, Paper(p.language, p.mcqs, p.written, p.scheme, p.started, p.result))
        for mine, saved in ((doc.lessons, work.lessons), (doc.summaries, work.summaries)):
            for i, x in saved.items():
                mine.setdefault(i, x)
        doc.quiz_now = doc.quiz_now or work.quiz_now
        return True

    def sign(self, owner: str, name: str) -> str:
        """A name that only this visitor can use, without remembering who owns what."""
        return f"{name}.{self._mark(owner, name)}"

    def check(self, owner: str, signed: str) -> str | None:
        name, _, mark = signed.rpartition(".")
        return name if name and hmac.compare_digest(mark, self._mark(owner, name)) else None

    def _mark(self, owner: str, name: str) -> str:
        return hashlib.blake2b(f"{owner}:{name}".encode(), key=self._signing, digest_size=16).hexdigest()
