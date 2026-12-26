"""Sarvam Tutor as an MCP server, so that an agent such as Sarvam Cowork can use it. The address is /mcp.

It needs no sign-in, like the website, and the same limits apply. An agent can only open notes that an agent added.
The notes stay in this server's memory only, so an agent may have to open them again after a restart.
"""

import functools
import re
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field, StringConstraints
from starlette.routing import BaseRoute

from app.config import ROOT, Settings
from app.errors import AppError
from app.limits import SUMMARY_COST, Limits
from app.llm import Language
from app.pdf import extract_pages
from app.sarvam import Sarvam, Transcript
from app.search import Notes
from app.store import Document, Store, VivaTurn, new_id, report, turn
from app.summary import write_summary
from app.tutor import answer_doubt
from app.viva import grade_answer, write_question
from app.web import MAX_TEXT, MIN_WORDS, lay_out, read_link, split

SAMPLES = [ROOT / "frontend" / d / "sample-notes.pdf" for d in ("dist", "public")]
ORIGIN = {"notes": "Your notes as a whole", "general": "Not in your notes", "chat": ""}
AGENTS = "agents"  # an agent sends no cookie. Its notes are apart from the website's, and their random id is the key to them
GUIDE = """Sarvam Tutor helps a student study from their own lecture notes, in 11 languages.
Open the notes first and keep the notes_id. If a tool says that the notes are gone, open them again.
For a viva, ask one question at a time, wait for the student's own answer, and send it to mark_viva_answer word for word.
Never answer for the student. Always tell the student the page numbers, and say so when something is not in their notes."""

NotesId = Annotated[str, Field(description="The notes_id that open_notes returned", max_length=64)]
In = Annotated[Language, Field(description="Language of the reply: en English, hi Hindi, bn Bengali, gu Gujarati, kn Kannada, "
                                           "ml Malayalam, mr Marathi, od Odia, pa Punjabi, ta Tamil, te Telugu")]
READS = ToolAnnotations(read_only_hint=True)
ADDS = ToolAnnotations(read_only_hint=False, destructive_hint=False)


def add_text(store: Store, title: str, text: str) -> Document:
    if len(text.split()) < MIN_WORDS:
        raise AppError(422, "too_little_text", f"This is too short to study from. Send at least {MIN_WORDS} words.")
    parts = [t for paragraph in re.split(r"\n\s*\n", text) for t in split(" ".join(paragraph.split()))]
    data, pages = lay_out([("h1", title), *(("p", p) for p in parts)])
    return store.add(AGENTS, title, data, pages)


def add_sample(store: Store, settings: Settings) -> Document:
    path: Path | None = next((p for p in SAMPLES if p.is_file()), None)
    if path is None:
        raise AppError(404, "no_sample", "The sample notes are missing on this server. Send a link instead.")
    data = path.read_bytes()
    return store.add(AGENTS, "Sample notes", data, extract_pages(data, settings.max_pdf_pages))


def connector(sarvam: Sarvam, store: Store, limits: Limits, settings: Settings) -> MCPServer:
    server = MCPServer("Sarvam Tutor", instructions=GUIDE, website_url=settings.public_url or None, log_level="WARNING")

    def tool(price: int, annotations: ToolAnnotations):
        """Count the use, and turn our errors into messages that the agent can read and act on."""
        def wrap(job):
            @functools.wraps(job)
            def run(*args, **kwargs):
                try:
                    if price:
                        limits.spend("connector", price)
                    return job(*args, **kwargs)
                except AppError as e:
                    raise ToolError(e.message) from e
            return server.tool(annotations=annotations)(run)
        return wrap

    def notes_of(doc: Document) -> Notes:
        return doc.notes or Notes(sarvam, doc.pages)

    @tool(1, ADDS)
    def open_notes(
        link: Annotated[str, Field(max_length=2000, description="A public PDF, web page, research paper or GitHub repository")] = "",
        text: Annotated[str, Field(max_length=MAX_TEXT, description="The notes themselves, when there is no public link. Blank lines separate paragraphs")] = "",
        title: Annotated[str, Field(max_length=120, description="A name for the text")] = "My notes",
    ) -> dict:
        """Open lecture notes to study from. Send a link or the text. With neither, it opens short sample notes about machine learning."""
        if link.strip() and text.strip():
            raise AppError(422, "both", "Send a link or the text, not both.")
        if link.strip():
            w = read_link(link, settings.max_pdf_mb * 1024 * 1024, settings.max_pdf_pages)
            doc = store.add(AGENTS, w.name[:120], w.data, w.pages, w.url, w.note)
        else:
            doc = add_text(store, title.strip() or "My notes", text) if text.strip() else add_sample(store, settings)
        readable = sum(bool(p.blocks) for p in doc.pages)
        if not readable:
            store.remove(AGENTS, doc.id)
            raise AppError(422, "scanned", "These pages are scanned images without text. Add them on the Sarvam Tutor website, which can read scans.")
        doc.notes = Notes(sarvam, doc.pages)
        return {"notes_id": doc.id, "name": doc.name, "pages": len(doc.pages), "pages_with_text": readable, **({"note": doc.note} if doc.note else {})}

    @tool(1, READS)
    def ask_notes(
        notes_id: NotesId,
        question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000), Field(description="The student's question, in their own words")],
        language: In = "en",
        detailed: Annotated[bool, Field(description="True for a longer explanation with steps")] = False,
    ) -> dict:
        """Answer a doubt from the notes. Every statement says which page it comes from, or that it is not in the notes."""
        doc = store.get(AGENTS, notes_id)
        # Many chats can share these notes, so earlier questions are not used. The agent sends complete questions.
        d = answer_doubt(sarvam, notes_of(doc), question, language, [], "detailed" if detailed else "brief")
        return {"in_notes": d.found, "some_left_out": d.partly, "answer": [
            {k: v for k, v in {"heading": s.heading, "text": s.text, "formula": s.formula, "quote": s.quote,
                               "source": f"Page {s.page}" if s.page else ORIGIN.get(s.origin, "")}.items() if v} for s in d.statements]}

    @tool(1, ADDS)
    def ask_viva_question(
        notes_id: NotesId, language: In = "en",
        page: Annotated[int | None, Field(ge=1, description="Ask about this page only, for example a weak one")] = None,
    ) -> dict:
        """Write one oral-exam question from the notes. Show it to the student and wait for their answer."""
        doc = store.get(AGENTS, notes_id)
        chosen = [p for p in doc.pages if page in (None, p.number)]
        if not chosen:
            raise AppError(422, "bad_page", f"These notes have pages 1 to {len(doc.pages)}.")
        t = VivaTurn(write_question(sarvam, chosen, language, [v.question for v in list(doc.viva.values())]))
        qid = new_id()
        doc.viva[qid] = t  # the expected points stay here until the student has answered
        return {"question_id": qid, "topic": t.question.topic, "question": t.question.question}

    @tool(1, ADDS)
    def mark_viva_answer(
        notes_id: NotesId,
        question_id: Annotated[str, Field(description="From ask_viva_question", max_length=64)],
        answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000), Field(description="The student's own answer, word for word, in any language")],
    ) -> dict:
        """Mark the student's answer against the page of the notes. It says which points were covered, partly covered or missed."""
        t = turn(store.get(AGENTS, notes_id).viva, question_id)
        grade = grade_answer(sarvam, t.question, answer)
        t.answer, t.grade = Transcript(answer, f"{t.question.language}-IN"), grade
        return {"score_percent": None if grade.score is None else round(grade.score * 100), "page": grade.page, "feedback": grade.feedback,
                "points": [{"point": p.point, "result": p.status, "notes_say": p.quote} for p in grade.points]}

    @tool(SUMMARY_COST, READS)
    def write_revision_notes(
        notes_id: NotesId, language: In = "en",
        first_page: Annotated[int, Field(ge=1)] = 1, last_page: Annotated[int | None, Field(ge=1)] = None,
    ) -> dict:
        """Write one page of revision notes. Each point has its page number. This can take half a minute."""
        doc = store.get(AGENTS, notes_id)
        chosen = [p for p in doc.pages if first_page <= p.number <= (last_page or len(doc.pages))]
        if not chosen:
            raise AppError(422, "bad_pages", f"Choose pages between 1 and {len(doc.pages)}, the smaller one first.")
        s = write_summary(sarvam, chosen, language)
        return {"sections": [{"title": x.title, "points": [{"text": p.text, "page": p.page} for p in x.points]} for x in s.sections]}

    @tool(0, READS)
    def show_weak_topics(notes_id: NotesId) -> dict:
        """What to revise next: the topics of the viva answers marked so far, weakest first."""
        rows = report(store.get(AGENTS, notes_id))
        return {"topics": [{"topic": r["topic"], "page": r["page"], "answers": r["answers"], "score_percent": round(r["score"] * 100)} for r in rows]}

    return server


def routes(server: MCPServer) -> list[BaseRoute]:
    """Its one address, /mcp. Each request stands alone, so nothing is lost when the free server restarts.

    The check of the Host header protects private servers on a local network. This one is as public as the website.
    """
    return server.streamable_http_app(stateless_http=True, json_response=True,
                                      transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False)).routes
