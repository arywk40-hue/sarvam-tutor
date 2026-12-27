"""HTTP API. Run from backend/: uvicorn app.main:app --reload"""

import asyncio
import secrets
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import PurePath
from typing import Annotated, Literal

from anyio import to_thread
from fastapi import Cookie, Depends, FastAPI, Form, Query, Request, Response, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from app.accounts import DAYS, Accounts, Person, hashed
from app.awake import keep_awake
from app.clips import MAX_FILE_MB, cut
from app.config import ROOT, Settings, load_settings
from app.connector import connector, routes
from app.errors import AppError
from app.formulas import plain, spoken
from app.limits import Limits, cost
from app.lesson import heading, topics, write_lesson
from app.llm import Language, translate_all
from app.paper import SCHEMES, Length, Scheme, again, cover, hand_in, start, write_paper
from app.pdf import BBox, Block, MAX_SCAN_PAGES, Page, extract_pages, lines_of, photo_to_pdf, scan_subset
from app.pieces import pieces
from app.quiz import write_quiz
from app.sarvam import LANGUAGES, Sarvam, SarvamClient, Transcript
from app.store import Document, DoubtTurn, QuizTurn, Store, VivaTurn, new_id, mcq_result, public_mcq, public_question, report, session, turn
from app.search import Notes, spread
from app.summary import write_summary
from app.tutor import Doubt, Mode, Statement, answer_doubt, translate_answer
from app.viva import Question, askable, grade_answer, write_follow_up, write_question
from app.web import read_link
from app.work import MAX_BYTES, Seal

MAX_AUDIO_BYTES = 5 * 1024 * 1024  # a 90-second browser recording is about 1.5 MB
AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/wav"}  # what browsers record, plus WAV for testing
MAX_PHOTO_BYTES = 8 * 1024 * 1024  # the browser makes photos smaller first
MAX_CACHED_CLIPS = 60
OLD_ID = r"^[0-9a-f]{32}$"  # as new_id() makes them
SAVED_KEY = r"^(chat|notes|pdf|read):[0-9a-zA-Z.\-]{1,64}$"  # as the browser names what it saves
MAX_BODY = (MAX_FILE_MB + 1) * 1024 * 1024
JOB_ID = r"^[0-9a-zA-Z-]{8,64}\.[0-9a-f]{32}$"
CALL_CHARS = 12_000  # of the notes that the spoken tutor gets at the start of a call
COOKIE = "sarvam_tutor_sign_in"
VISITOR = "sarvam_tutor_visitor"  # a secret, so that only the browser that added some notes can open them
SITE = ROOT / "frontend" / "dist"


class Site(StaticFiles):
    """Without these headers a browser guesses how long to keep the page, and shows last week's version after an update."""

    def file_response(self, full_path, *args, **kwargs) -> Response:
        reply = super().file_response(full_path, *args, **kwargs)
        named_by_content = PurePath(full_path).parent.name == "assets"  # a changed file gets a new name
        reply.headers["Cache-Control"] = "public, max-age=31536000, immutable" if named_by_content else "no-cache"
        return reply


class LanguageIn(BaseModel):
    language: Language = "en"


class AskIn(LanguageIn):
    pages: Annotated[list[int], Field(max_length=1000)] | None = None  # only these, the first ones first, from the progress report or the study plan


class TypedIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Said(BaseModel):
    """One question of a chat and the answer it got."""
    question: Annotated[str, Field(min_length=1, max_length=1000)]
    answer: Annotated[str, Field(max_length=2000)]

    def doubt(self) -> Doubt:
        return Doubt(question=self.question, language="en", found=True, statements=[Statement(text=self.answer, origin="chat")])


class ReadBlock(BaseModel):
    text: Annotated[str, Field(max_length=8000)]
    bbox: BBox


class ReadPage(BaseModel):
    number: int
    blocks: Annotated[list[ReadBlock], Field(max_length=400)]


class ReadIn(BaseModel):
    pages: Annotated[list[ReadPage], Field(max_length=300)]


class DoubtIn(LanguageIn):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]
    mode: Mode = "brief"
    earlier: Annotated[list[Said], Field(max_length=8)] | None = None  # this chat so far. The browser keeps chats, so it knows best.


class CallIn(BaseModel):
    about: Annotated[str, Field(max_length=1000)] = ""  # the student's latest question


class LessonIn(LanguageIn):
    topic: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class RangeIn(LanguageIn):
    """Pages to ask about, both included. Pages outside the notes match nothing."""
    first: int = Field(default=1, ge=1)
    last: int | None = Field(default=None, ge=1)

    def of(self, pages: list[Page]) -> list[Page]:
        chosen = [p for p in pages if self.first <= p.number <= (self.last or len(pages))]
        if not chosen:
            raise AppError(422, "bad_pages", f"Choose pages between 1 and {len(pages)}, the smaller one first.")
        return chosen


class PaperIn(RangeIn):
    length: Length = "short"
    scheme: Scheme | None = None  # the student's own, instead of `length`


class HandIn(BaseModel):
    choices: dict[str, Annotated[int, Field(ge=0, le=3)]] = Field(default={}, max_length=20)
    texts: dict[str, Annotated[str, Field(max_length=3000)]] = Field(default={}, max_length=20)


class LinkIn(BaseModel):
    url: str = Field(min_length=4, max_length=2000)
    old_id: str | None = Field(default=None, pattern=OLD_ID)


class SignInIn(BaseModel):
    credential: str = Field(min_length=20, max_length=5000)


class ChoiceIn(BaseModel):
    choice: int = Field(ge=0, le=3)


SignIn = Annotated[str | None, Cookie(alias=COOKIE)]
Visitor = Annotated[str | None, Cookie(alias=VISITOR, max_length=200)]
SavedKey = Annotated[str, PathParam(pattern=SAVED_KEY)]
SavedAt = Annotated[int, Query(ge=0, le=10**14)]  # milliseconds, by the clock of the browser


def error_response(e: AppError) -> JSONResponse:
    return JSONResponse({"error": {"code": e.code, "message": e.message}}, status_code=e.status)


def create_app(settings: Settings | None = None, sarvam: Sarvam | None = None, accounts: Accounts | None = None) -> FastAPI:
    settings = settings or load_settings()
    sarvam = sarvam or SarvamClient(settings)
    accounts = accounts or Accounts(settings.database_url, settings.google_client_id)
    store = Store(settings.max_notes_mb)
    seal = Seal(settings.api_key)
    sign_ins = Limits(60, 0)  # checking a sign-in asks Google
    limits = Limits(settings.requests_per_minute, settings.requests_per_day)
    clip_limits = Limits(0, settings.clips_per_day)
    call_limits = Limits(0, settings.calls_per_day)
    agents = connector(sarvam, store, limits, settings)  # for agents such as Sarvam Cowork
    agent_routes = routes(agents)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        to_thread.current_default_thread_limiter().total_tokens = settings.threads
        visits = asyncio.create_task(keep_awake(settings.public_url)) if settings.public_url else None
        async with agents.session_manager.run():
            yield
        if visits:
            visits.cancel()
        accounts.close()

    app = FastAPI(title="Sarvam Tutor", lifespan=lifespan)

    @app.exception_handler(AppError)
    async def app_error(_: Request, e: AppError) -> JSONResponse:
        return error_response(e)

    @app.middleware("http")
    async def limit(request: Request, call_next: Callable) -> Response:
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return error_response(AppError(413, "too_large", f"This file is larger than {MAX_FILE_MB} MB."))
        if price := cost(request.method, request.url.path):
            try:
                limits.spend(request.client.host if request.client else "", price)
            except AppError as e:
                return error_response(e)
        return await call_next(request)

    @app.get("/api/health")
    async def health() -> dict:
        return {"ok": True, "key_configured": bool(settings.api_key), "chat_model": settings.chat_model}

    # --- Accounts. Signing in is a choice: everything else works without it. ---

    def signed_in(token: str | None) -> Person:
        if person := accounts.who(token):
            return person
        raise AppError(401, "signed_out", "You are signed out. Sign in again to save to your account.")

    @app.get("/api/me")
    def me(token: SignIn = None) -> dict:
        person = accounts.who(token)
        return {"client_id": accounts.client_id if accounts.on else "", "calls": settings.calls, "person": person and {"id": person.id, "name": person.name}}

    @app.post("/api/sign-in")
    def sign_in(body: SignInIn, request: Request, response: Response) -> dict:
        sign_ins.spend(request.client.host if request.client else "")
        person, token = accounts.sign_in(body.credential)
        response.set_cookie(COOKIE, token, max_age=DAYS * 86400, httponly=True, samesite="lax", secure=request.url.scheme == "https", path="/api")
        return {"id": person.id, "name": person.name}

    @app.post("/api/sign-out", status_code=204)
    def sign_out(response: Response, token: SignIn = None) -> None:
        accounts.sign_out(token)
        response.delete_cookie(COOKIE, path="/api")

    @app.delete("/api/me", status_code=204)
    def delete_me(response: Response, token: SignIn = None) -> None:
        accounts.delete(signed_in(token))
        response.delete_cookie(COOKIE, path="/api")

    @app.get("/api/saved")
    def saved(token: SignIn = None) -> dict:
        return accounts.shelf(signed_in(token))

    @app.get("/api/saved/{key}")
    def take_saved(key: SavedKey, token: SignIn = None) -> Response:
        return Response(accounts.take(signed_in(token), key), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

    @app.put("/api/saved/{key}", status_code=204)
    async def put_saved(key: SavedKey, at: SavedAt, request: Request, token: SignIn = None) -> None:
        person = await to_thread.run_sync(signed_in, token)
        limit, data = settings.max_pdf_mb * 1024 * 1024 if key.startswith(("pdf:", "read:")) else 2_000_000, bytearray()
        async for part in request.stream():
            data += part
            if len(data) > limit:
                raise AppError(413, "too_large", "This is too large to save in your account.")
        await to_thread.run_sync(accounts.put, person, key, at, bytes(data))

    @app.delete("/api/saved/{key}", status_code=204)
    def delete_saved(key: SavedKey, at: SavedAt, token: SignIn = None) -> None:
        accounts.put(signed_in(token), key, at, None)

    # --- Notes ---
    # `def` routes may wait for a model, so they run in threads. `async def` routes only read memory: they need no thread and
    # stay fast even when every thread is waiting.

    async def mine(doc_id: str, visitor: Visitor = None) -> Document:
        """Every route with a document goes through here. Somebody else's document looks the same as one that does not exist."""
        return store.get(hashed(visitor or ""), doc_id)

    Mine = Annotated[Document, Depends(mine)]

    async def newcomer(request: Request, response: Response, visitor: Visitor = None) -> str:
        """The owner of what is added now. The first notes give the browser its secret."""
        token = visitor if visitor and len(visitor) >= 40 else secrets.token_urlsafe(32)
        response.set_cookie(VISITOR, token, max_age=DAYS * 86400, httponly=True, samesite="lax", secure=request.url.scheme == "https", path="/api")
        return hashed(token)

    Owner = Annotated[str, Depends(newcomer)]

    @app.post("/api/leave", status_code=204)
    async def leave(response: Response, visitor: Visitor = None) -> None:
        """Forget this browser and all its notes at once, for a computer that others use too."""
        store.remove_all(hashed(visitor or ""))
        response.delete_cookie(VISITOR, path="/api")

    def describe(doc: Document) -> dict:
        return {"id": doc.id, "name": doc.name, "pages": len(doc.pages),
                "pages_with_text": sum(bool(p.blocks) for p in doc.pages),
                "scanned_pages": sum(p.scanned for p in doc.pages), "url": doc.url, "note": doc.note}

    @app.post("/api/documents", status_code=201)
    def upload(owner: Owner, file: UploadFile, old_id: Annotated[str | None, Form(pattern=OLD_ID)] = None) -> dict:
        limit = settings.max_pdf_mb * 1024 * 1024
        data = file.file.read(limit + 1)
        if not data:
            raise AppError(422, "empty_file", "This file is empty.")
        if len(data) > limit:
            raise AppError(413, "too_large", f"This PDF is larger than {settings.max_pdf_mb} MB.")
        if b"%PDF-" not in data[:1024]:
            raise AppError(415, "not_pdf", "Only PDF files are supported.")
        pages = extract_pages(data, settings.max_pdf_pages)
        doc = store.add(owner, PurePath(file.filename or "notes.pdf").name[:120], data, pages, old_id=old_id)
        doc.notes = doc.notes or Notes(sarvam, pages)
        return describe(doc)

    @app.post("/api/documents/link", status_code=201)
    def add_link(owner: Owner, body: LinkIn) -> dict:
        """A website, a research paper's page or a link to a PDF."""
        w = read_link(body.url, settings.max_pdf_mb * 1024 * 1024, settings.max_pdf_pages)
        doc = store.add(owner, w.name[:120], w.data, w.pages, w.url, w.note, body.old_id)
        doc.notes = doc.notes or Notes(sarvam, w.pages)
        return describe(doc)

    def put_text(doc: Document, read: dict[int, tuple[Block, ...]]) -> None:
        """Give scanned pages their text."""
        doc.pages = [Page(p.number, read[p.number]) if p.scanned and p.number in read else p for p in doc.pages]
        doc.read |= read.keys()
        doc.notes = Notes(sarvam, doc.pages)

    @app.get("/api/documents/{doc_id}/read")
    def get_read(doc: Mine) -> dict:
        """What was read from scanned pages. The browser keeps it, so nobody pays to read the same pages twice."""
        return {"pages": [{"number": p.number, "blocks": [{"text": b.text, "bbox": b.bbox} for b in p.blocks]} for p in doc.pages if p.number in doc.read]}

    @app.post("/api/documents/{doc_id}/read")
    def put_read(doc: Mine, body: ReadIn) -> dict:
        waiting = {p.number for p in doc.pages if p.scanned}
        if read := {p.number: tuple(Block(b.text, b.bbox) for b in p.blocks) for p in body.pages if p.number in waiting}:
            put_text(doc, read)
        return describe(doc)

    @app.post("/api/documents/{doc_id}/scan")
    def scan(doc: Mine, body: LanguageIn) -> dict:
        """Read up to 20 scanned pages. A separate step, because it is billed per page."""
        numbers = [p.number for p in doc.pages if p.scanned][:MAX_SCAN_PAGES]
        if numbers:
            pdf, sizes = scan_subset(doc.data, numbers)
            found: dict[int, list[Block]] = {}
            for b in sarvam.read_scan(pdf, f"{body.language}-IN"):
                if not 1 <= b.page <= len(numbers):
                    continue
                (w, h), (x0, y0, x1, y1) = sizes[b.page - 1], b.box
                found.setdefault(numbers[b.page - 1], []).append(
                    Block(plain(" ".join(b.text.split())), (x0 * w, y0 * h, x1 * w, y1 * h)))
            # Pages that were sent are done, even if nothing was on them: they are not billed twice.
            put_text(doc, {n: tuple(found.get(n, ())) for n in numbers})
        if not any(p.blocks for p in doc.pages):
            raise AppError(422, "no_text", "No text could be read from this scan. Try a clearer copy.")
        return describe(doc)

    @app.get("/api/documents/{doc_id}/session")
    async def saved_session(doc: Mine) -> dict:
        """What a refreshed page shows again. It calls no model."""
        return {"doc": describe(doc), **session(doc)}

    @app.get("/api/documents/{doc_id}/work")
    async def saved_work(doc: Mine) -> Response:
        """Vivas, quizzes, lessons and papers, sealed, for the browser to keep until a restart makes them needed."""
        return Response(seal.pack(doc), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

    @app.put("/api/documents/{doc_id}/work")
    async def put_work(doc: Mine, request: Request) -> dict:
        sealed = bytearray()
        async for part in request.stream():
            sealed += part
            if len(sealed) > MAX_BYTES:
                raise AppError(413, "too_large", "This is too large to bring back.")
        return {"restored": seal.unpack(doc, bytes(sealed))}

    @app.delete("/api/documents/{doc_id}", status_code=204)
    async def remove(doc_id: str, visitor: Visitor = None) -> None:
        store.remove(hashed(visitor or ""), doc_id)  # already gone is fine

    @app.get("/api/documents/{doc_id}/file")
    async def document_file(doc: Mine) -> Response:
        return Response(doc.data, media_type="application/pdf",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})

    # --- Speech ---

    def write_down(data: bytes, kind: str) -> Transcript:
        """An answer of up to 90 seconds. A long one is heard in pieces, all at the same time."""
        parts = pieces(data)
        if parts is None:
            return sarvam.transcribe(data, kind)
        with ThreadPoolExecutor(len(parts)) as pool:
            said = [t for t in pool.map(lambda part: sarvam.transcribe(part, "audio/wav"), parts) if t.text]
        return Transcript(" ".join(t.text for t in said), max(said, key=lambda t: len(t.text)).language if said else None)

    def hear(audio: UploadFile, listen: Callable[[bytes, str], Transcript] = write_down) -> Transcript:
        # Browsers send "audio/webm;codecs=opus". Sarvam rejects the codecs part.
        kind = (audio.content_type or "").split(";")[0].strip().lower()
        if kind not in AUDIO_TYPES:
            raise AppError(415, "bad_audio_type", "This browser's recording format is not supported.")
        data = audio.file.read(MAX_AUDIO_BYTES + 1)
        if not data:
            raise AppError(422, "empty_audio", "Nothing was recorded. Check your microphone and try again.")
        if len(data) > MAX_AUDIO_BYTES:
            raise AppError(413, "audio_too_large", "The recording is too large. Please make it shorter.")
        said = listen(data, kind)
        if not said.text:
            raise AppError(422, "no_speech", "No speech was heard. Move closer to the microphone and try again.")
        return said

    def say(doc: Document, key: str, text: Callable[[], str], language: str, lesson: bool = False) -> Response:
        clip = doc.speech.get(key)
        if clip is None:
            doc.speech[key] = clip = sarvam.speak(text(), language, lesson)
            while len(doc.speech) > MAX_CACHED_CLIPS:
                doc.speech.popitem(last=False)
            store.trim()
        return Response(clip, media_type="audio/mpeg", headers={"Cache-Control": "private, no-store"})

    # --- Ask a doubt ---

    @app.post("/api/documents/{doc_id}/transcribe")
    def transcribe(doc: Mine, audio: UploadFile) -> dict:
        """The exact words, for an answer that will be marked."""
        said = hear(audio)
        return {"transcript": said.text, "language": said.language}

    @app.post("/api/documents/{doc_id}/dictate")
    def dictate(doc: Mine, audio: UploadFile) -> dict:
        """The question a student meant: without "um" and changes of mind, and with terms spelled as in the notes."""
        notes = "\n".join(p.text for p in doc.pages)

        def listen(data: bytes, kind: str) -> Transcript:
            try:
                return sarvam.dictate(data, kind, notes)
            except AppError as e:
                if e.status < 500 and e.status != 429:
                    raise
                return sarvam.transcribe(data, kind)  # the plain words are still a question
        said = hear(audio, listen)
        return {"transcript": said.text, "language": said.language}

    # --- Talk with the tutor. The browser speaks with Sarvam directly, but only this server knows the key. ---

    @app.post("/api/documents/{doc_id}/call")
    def new_call(doc: Mine, body: CallIn) -> dict:
        """What the tutor should know: the parts about the latest question, or else pages from the whole notes."""
        notes = doc.notes or Notes(sarvam, doc.pages)
        pages = notes.search(body.about) if body.about.strip() else spread(notes.whole(), CALL_CHARS)
        texts = [f"Page {p.number}:\n{p.text}" for p in pages]
        if sum(map(len, texts)) + 2 * len(texts) > CALL_CHARS:  # shorten each one, so that none is lost
            texts = [t[:CALL_CHARS // len(texts) - 2] for t in texts]
        return {"notes": "\n\n".join(texts)}

    @app.get("/api/documents/{doc_id}/call/orgs/{path:path}")
    def call_address(doc: Mine, path: str) -> dict:
        """Sarvam's SDK asks here for the address of its call. The path that it adds is not used: the agent is always ours."""
        if not settings.calls:
            raise AppError(404, "no_calls", "Calls are not set up on this server.")
        try:
            call_limits.spend("")
        except AppError as e:
            raise AppError(429, "daily_limit", "Today's calls are used up. Come back tomorrow, or type your question.") from e
        return sarvam.call_address()

    @app.post("/api/documents/{doc_id}/read-photo")
    def read_photo(doc: Mine, file: UploadFile, language: Annotated[Language, Form()] = "en") -> dict:
        """The text of a photographed question. The student checks it before asking, so nothing is answered here."""
        data = file.file.read(MAX_PHOTO_BYTES + 1)
        if len(data) > MAX_PHOTO_BYTES:
            raise AppError(413, "photo_too_large", "This photo is larger than 8 MB. Try a smaller one.")
        blocks = sarvam.read_scan(photo_to_pdf(data), f"{language}-IN")
        text = " ".join(" ".join(plain(b.text) for b in blocks).split())
        if not text:
            raise AppError(422, "no_text", "No text could be read from this photo. Take it closer and in good light, or type the question.")
        return {"text": text}

    @app.post("/api/documents/{doc_id}/doubts", status_code=201)
    def ask_doubt(doc: Mine, body: DoubtIn) -> dict:
        doubt = answer_doubt(sarvam, doc.notes or Notes(sarvam, doc.pages), body.question, body.language,
                             [t.doubt for t in list(doc.doubts.values())] if body.earlier is None else [s.doubt() for s in body.earlier], body.mode)
        did = new_id()
        doc.doubts[did] = DoubtTurn(doubt)
        return {"id": did, **doubt.model_dump()}

    @app.put("/api/documents/{doc_id}/doubts/{doubt_id}", status_code=204)
    def put_doubt(doc: Mine, doubt_id: Annotated[str, PathParam(pattern=OLD_ID)], doubt: Doubt) -> None:
        """An answer from a chat that the browser kept, so that it can be heard and translated again. It never replaces one."""
        # Hearing and translating are paid by length, so this must not be a way to send in a book.
        if len(doubt.statements) > 20 or sum(len(s.text) + len(s.heading) for s in doubt.statements) > 8000 or len(doubt.model_dump_json()) > 80_000:
            raise AppError(422, "too_long", "This answer is too long to bring back.")
        doc.doubts.setdefault(doubt_id, DoubtTurn(doubt))

    def doubt_texts(doc: Document, doubt_id: str, language: str) -> dict[str, list[str]]:
        t = turn(doc.doubts, doubt_id)
        if language not in LANGUAGES:
            raise AppError(422, "bad_language", "This language is not supported.")
        if language == f"{t.doubt.language}-IN":
            return {"texts": [s.text for s in t.doubt.statements], "headings": [s.heading for s in t.doubt.statements]}
        if language not in t.texts:
            t.texts[language] = translate_answer(sarvam, t.doubt, language[:2])
        return t.texts[language]

    @app.get("/api/documents/{doc_id}/doubts/{doubt_id}/text")
    def doubt_text(doc: Mine, doubt_id: str, language: str) -> dict:
        return {"language": language, **doubt_texts(doc, doubt_id, language)}

    @app.get("/api/documents/{doc_id}/doubts/{doubt_id}/speech")
    def doubt_speech(doc: Mine, doubt_id: str, language: str) -> Response:
        texts = doubt_texts(doc, doubt_id, language)["texts"]
        if not texts:
            raise AppError(422, "nothing_to_say", "There is no answer to read aloud.")
        return say(doc, f"doubt:{doubt_id}:{language}", lambda: spoken(" ".join(texts)), language)

    # --- Video lesson ---

    @app.get("/api/documents/{doc_id}/topics")
    def lesson_topics(doc: Mine) -> list[str]:
        return topics(doc.notes) if doc.notes else []

    @app.get("/api/documents/{doc_id}/study-pages")
    def study_pages(doc: Mine) -> list[dict]:
        """What a study plan is made of: every page that has something to learn, with its heading."""
        names: dict[int, str] = {}
        for part in doc.notes.parts if doc.notes else []:
            if name := heading(part.title):
                names.setdefault(part.page, name)
        return [{"page": p.number, "title": names.get(p.number, "")} for p in askable(doc.pages)]

    @app.post("/api/documents/{doc_id}/lessons", status_code=201)
    def new_lesson(doc: Mine, body: LessonIn) -> dict:
        lesson = write_lesson(sarvam, doc.notes or Notes(sarvam, doc.pages), body.topic, body.language)
        lid = new_id()
        doc.lessons[lid] = lesson
        return {"id": lid, **lesson.model_dump()}

    @app.get("/api/documents/{doc_id}/lessons/{lesson_id}/scenes/{n}/speech")
    def scene_speech(doc: Mine, lesson_id: str, n: int) -> Response:
        lesson = turn(doc.lessons, lesson_id)
        if not 0 <= n < len(lesson.scenes):
            raise AppError(404, "not_found", "This scene does not exist.")
        return say(doc, f"lesson:{lesson_id}:{n}", lambda: lesson.scenes[n].text, f"{lesson.language}-IN", lesson=True)

    # --- Half a minute of a class, in another language ---

    async def my_clip(job: Annotated[str, PathParam(pattern=JOB_ID)], visitor: Visitor = None) -> str:
        if (name := seal.check(hashed(visitor or ""), job)) is None:
            raise AppError(404, "not_found", "This clip is not here. Make it again.")
        return name

    MyClip = Annotated[str, Depends(my_clip)]

    @app.post("/api/clips", status_code=201)
    def new_clip(owner: Owner, file: UploadFile, language: Annotated[Language, Form()], start: Annotated[float, Form(ge=0, le=86_400)] = 0) -> dict:
        clip = cut(file.file, start)
        try:
            clip_limits.spend("")
        except AppError as e:
            raise AppError(429, "daily_limit", "Today's lecture clips are used up. Come back tomorrow. Everything else still works.") from e
        return {"id": seal.sign(owner, sarvam.dub(clip, f"{language}-IN")), "video": clip.video}

    @app.get("/api/clips/{job}")
    def get_clip(job: MyClip) -> dict:
        dub = sarvam.dubbed(job)
        return {"state": dub.state, "progress": dub.progress, "subtitles": bool(dub.subtitles)}

    @app.get("/api/clips/{job}/{part}")
    def clip_file(job: MyClip, part: Literal["media", "subtitles"]) -> Response:
        """Sarvam serves these as plain downloads, and Safari does not play those."""
        dub = sarvam.dubbed(job)
        address = dub.media if part == "media" else dub.subtitles
        if not address:
            raise AppError(404, "not_ready", "This clip is not ready.")
        data = sarvam.download(address)
        kind = "text/vtt" if part == "subtitles" else "audio/wav" if data[:4] == b"RIFF" else "video/mp4"
        return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=3600"})

    # --- One-page revision notes ---

    @app.post("/api/documents/{doc_id}/summaries", status_code=201)
    def new_summary(doc: Mine, body: RangeIn) -> dict:
        s = write_summary(sarvam, body.of(doc.pages), body.language)
        sid = new_id()
        doc.summaries[sid] = s
        return {"id": sid, **s.model_dump()}

    @app.get("/api/documents/{doc_id}/summaries/{summary_id}/sections/{n}/speech")
    def section_speech(doc: Mine, summary_id: str, n: int) -> Response:
        s = turn(doc.summaries, summary_id)
        if not 0 <= n < len(s.sections):
            raise AppError(404, "not_found", "This section does not exist.")
        return say(doc, f"summary:{summary_id}:{n}", lambda: " ".join(p.text for p in s.sections[n].points), f"{s.language}-IN")

    # --- Quiz ---

    @app.post("/api/documents/{doc_id}/quiz", status_code=201)
    def quiz(doc: Mine, body: RangeIn) -> list[dict]:
        out = []
        for q in write_quiz(sarvam, body.of(doc.pages), body.language, [t.question for t in list(doc.quiz.values())]):
            qid = new_id()
            doc.quiz[qid] = QuizTurn(q)
            out.append(public_mcq(qid, q))
        doc.quiz_now = [q["id"] for q in out]
        return out

    @app.post("/api/documents/{doc_id}/quiz/{question_id}/answer")
    async def quiz_answer(doc: Mine, question_id: str, body: ChoiceIn) -> dict:
        t = turn(doc.quiz, question_id)
        if t.choice is None:  # only the first try counts
            t.choice = body.choice
        return mcq_result(t)

    # --- Mock paper ---

    @app.post("/api/documents/{doc_id}/papers", status_code=201)
    def new_paper(doc: Mine, body: PaperIn) -> dict:
        old = [*(t.question for t in list(doc.quiz.values())), *(t.question for t in list(doc.viva.values())),
               *(q for p in list(doc.papers.values()) for q in (*p.mcqs.values(), *p.written.values()))]
        p = write_paper(sarvam, body.of(doc.pages), body.language, body.scheme or SCHEMES[body.length], [q.page for q in old], [q.written for q in old], new_id)
        pid = new_id()
        doc.papers[pid] = p
        return {"id": pid, **cover(p)}

    @app.post("/api/documents/{doc_id}/papers/{paper_id}/start")
    def start_paper(doc: Mine, paper_id: str) -> dict:
        return start(turn(doc.papers, paper_id))

    @app.post("/api/documents/{doc_id}/papers/{paper_id}/again", status_code=201)
    def paper_again(doc: Mine, paper_id: str) -> dict:
        papers = doc.papers
        pid = new_id()
        papers[pid] = p = again(turn(papers, paper_id))
        return {"id": pid, **cover(p)}

    @app.post("/api/documents/{doc_id}/papers/{paper_id}/hand-in")
    def hand_in_paper(doc: Mine, paper_id: str, body: HandIn) -> dict:
        return hand_in(sarvam, turn(doc.papers, paper_id), body.choices, body.texts)

    # --- Viva Mode ---

    def pinpoint(doc: Document, q: Question) -> Question:
        """Each point gets the lines of its own sentence, so that the page can show which ones were said."""
        for p in q.points:
            p.left = p.boxes[0][0]
            p.boxes = lines_of(doc.data, p.page, p.boxes[0], p.quote)
        return q

    @app.post("/api/documents/{doc_id}/questions", status_code=201)
    def ask(doc: Mine, body: AskIn) -> dict:
        pages = [p for p in doc.pages if body.pages is None or p.number in body.pages]
        t = VivaTurn(pinpoint(doc, write_question(sarvam, pages, body.language, [v.question for v in list(doc.viva.values())], order=body.pages)))
        qid = new_id()
        doc.viva[qid] = t
        return public_question(qid, t)

    @app.post("/api/documents/{doc_id}/questions/{question_id}/follow-up", status_code=201)
    def follow_up(doc: Mine, question_id: str) -> dict:
        first = turn(doc.viva, question_id)
        if first.grade is None:
            raise AppError(409, "not_graded", "Answer this question first.")
        t = VivaTurn(pinpoint(doc, write_follow_up(sarvam, doc.pages, first.question, first.grade, [v.question for v in list(doc.viva.values())])))
        first.followed = True
        qid = new_id()
        doc.viva[qid] = t
        return public_question(qid, t)

    @app.get("/api/documents/{doc_id}/questions/{question_id}/speech")
    def question_speech(doc: Mine, question_id: str) -> Response:
        q = turn(doc.viva, question_id).question
        return say(doc, f"question:{question_id}", lambda: q.question, f"{q.language}-IN")

    @app.post("/api/documents/{doc_id}/questions/{question_id}/answer")
    def answer(doc: Mine, question_id: str, audio: UploadFile) -> dict:
        t = turn(doc.viva, question_id)
        t.answer, t.grade = hear(audio), None
        return {"transcript": t.answer.text, "language": t.answer.language}

    @app.post("/api/documents/{doc_id}/questions/{question_id}/typed")
    async def typed_answer(doc: Mine, question_id: str, body: TypedIn) -> dict:
        t = turn(doc.viva, question_id)
        t.answer, t.grade = Transcript(body.text, None), None
        return {"transcript": body.text, "language": None}

    @app.post("/api/documents/{doc_id}/questions/{question_id}/grade")
    def grade(doc: Mine, question_id: str) -> dict:
        """Separate from `answer`, so a failed grading can be tried again without recording again."""
        t = turn(doc.viva, question_id)
        if t.answer is None:
            raise AppError(409, "not_answered", "Answer this question first.")
        if t.grade is None:
            t.grade = grade_answer(sarvam, t.question, t.answer.text)
            doc.speech.pop(f"feedback:{question_id}", None)
        return t.grade.model_dump()

    @app.get("/api/documents/{doc_id}/questions/{question_id}/feedback/speech")
    def feedback_speech(doc: Mine, question_id: str) -> Response:
        t = turn(doc.viva, question_id)
        if t.grade is None:
            raise AppError(409, "not_graded", "Answer this question first.")
        feedback = t.grade.feedback
        return say(doc, f"feedback:{question_id}", lambda: feedback, f"{t.question.language}-IN")

    @app.get("/api/documents/{doc_id}/questions/{question_id}/source")
    async def question_source(doc: Mine, question_id: str) -> dict:
        q = turn(doc.viva, question_id).question
        return {"page": q.page, "points": [p.model_dump() for p in q.points]}

    # --- Progress ---

    @app.get("/api/documents/{doc_id}/report")
    async def progress(doc: Mine) -> list[dict]:
        return report(doc)

    app.router.routes.extend(agent_routes)  # /mcp

    if SITE.is_dir():  # one server for the API and the built frontend
        app.mount("/", Site(directory=SITE, html=True))
    return app


app = create_app()
