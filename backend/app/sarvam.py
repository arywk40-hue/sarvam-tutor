"""The only module that talks to Sarvam. Everything else depends on the `Sarvam` protocol, so tests can use a fake."""

import base64
import io
import logging
import mimetypes
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import quote

import httpx
from pydantic import ValidationError
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from app.clips import Clip
from app.config import Settings
from app.errors import AppError
from app.pace import Pace

log = logging.getLogger(__name__)

# Bulbul v4 Flash speaks 11 languages. Malayalam and Odia have no voice of their own, but accept any v4 voice.
SPEAKERS = {"bn-IN": "roopa_bn_conversational", "gu-IN": "pooja_gu_conversational", "kn-IN": "suchitra_kn_narration",
            "mr-IN": "neha_mr_narration", "pa-IN": "harpreet_pa_narration", "ta-IN": "gokul_ta_narration",
            "te-IN": "kavitha_te_narration"}
LANGUAGES = ("en-IN", "hi-IN", "ml-IN", "od-IN", *SPEAKERS)
EMBED_URL = "https://api.sarvam.ai/v2/embeddings"  # the SDK (0.1.52) has no method for it
EMBED_BATCH = 64
CALL_URL = "https://apps.sarvam.ai/api/app-runtime/orgs/{}/workspaces/{}/apps/{}/url"
CONNECT_SECONDS = 3
MAX_SPEECH_CHARS = 2500
MAX_LESSON_CHARS = 500  # longer scenes use the usual voice
SCAN_SECONDS = 150
MAX_REFERENCE_CHARS = 20_000
# A public site must not copy a teacher's voice without asking them, so dubbing uses one of Sarvam's own voices.
DUB_VOICE = "ishita"


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None  # BCP-47 code that Saaras detected


@dataclass(frozen=True)
class ScanBlock:
    page: int  # 1-based, within the PDF that was sent
    text: str
    box: tuple[float, float, float, float]  # fractions of the page


@dataclass(frozen=True)
class Dub:
    state: str  # "working", "ready" or "failed"
    progress: int = 0
    media: str = ""      # where the finished video or sound is, for about a day
    subtitles: str = ""


class Sarvam(Protocol):
    def json(self, messages: list[dict], name: str, schema: dict) -> str:
        """Sarvam 105B. A JSON string that should follow `schema`. The caller validates it."""

    def probability(self, state: object, claims: dict[str, str]) -> dict[str, float]:
        """Sarvam Prism. How likely "yes" is for each yes/no question."""

    def choose(self, state: object, questions: dict[str, tuple[str, dict[str, str]]]) -> dict[str, dict[str, float]]:
        """Sarvam Prism. For each (question, options), a probability per option."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        """EmbeddingGemma 2 on Sarvam. One vector of length 1 per text, so a dot product compares meaning."""

    def transcribe(self, audio: bytes, content_type: str) -> Transcript:
        """Saaras. Text of one short clip, empty if there was no speech."""

    def dictate(self, audio: bytes, content_type: str, reference: str) -> Transcript:
        """Dictate. What the speaker meant to write, with terms spelled as in `reference`. Empty if there was no speech."""

    def dub(self, clip: Clip, language: str) -> str:
        """Content Studio dubbing. Starts a job that says a clip in another language, and returns the job's id."""

    def dubbed(self, job: str) -> Dub:
        """How far that job is."""

    def download(self, address: str) -> bytes:
        """A file of a finished job."""

    def call_address(self) -> dict:
        """Voice Agents. An address for one call with the tutor, in the form that Sarvam's browser SDK expects."""

    def speak(self, text: str, language: str, lesson: bool = False) -> bytes:
        """Bulbul. MP3 audio of `text` in a BCP-47 language. A lesson can have a voice model of its own."""

    def translate(self, text: str, source: str, target: str) -> str:
        """Mayura. Everyday translation between two BCP-47 languages."""

    def read_scan(self, pdf: bytes, language: str) -> list[ScanBlock]:
        """Document AI (Sarvam Vision). Text blocks of a scanned PDF of up to 20 pages."""


def api_error(e: ApiError) -> AppError:
    """Map a Sarvam status to a student-facing error. The SDK has already retried 429 and 5xx; 402 is never retried."""
    match e.status_code:
        case 402:
            return AppError(402, "no_credits", "The Sarvam account has no credits left. Add credits, then try again.")
        case 401 | 403:
            return AppError(502, "bad_key", "Sarvam rejected the API key. Check SARVAM_API_KEY on the server.")
        case 429:
            return AppError(429, "rate_limited", "Sarvam is receiving too many requests. Wait a moment, then try again.")
        case s if s and s >= 500:
            return AppError(503, "sarvam_down", "Sarvam is not available right now. Try again shortly.")
        case _:
            return AppError(502, "sarvam_rejected", "Sarvam could not process this request.")


def recording_error(e: ApiError) -> ApiError | AppError:
    if e.status_code not in (400, 413, 422):
        return e
    log.warning("Sarvam rejected a recording: %s", e.body)
    if "duration" in str(e.body).lower():
        return AppError(422, "too_long", "The recording is too long. Keep it under 28 seconds.")
    return AppError(422, "bad_audio", "The recording could not be read. Please record again.")


class QuickConnect(httpx.HTTPTransport):
    """On a poor network one connection can hang for over a minute (seen live: 76 seconds for a question). Give up on it
    early and connect again. Nothing has been sent yet at that point, so nothing is billed twice. The SDK takes a single
    timeout for connecting and for reading the reply, so the short one is set here."""

    def __init__(self) -> None:
        super().__init__(retries=3)  # httpx repeats only failed connections, never a request

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        request.extensions["timeout"] = {**request.extensions.get("timeout", {}), "connect": CONNECT_SECONDS}
        return super().handle_request(request)


class SarvamClient:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._client = SarvamAI(
            api_subscription_key=settings.api_key, timeout=90,
            httpx_client=httpx.Client(timeout=90, follow_redirects=True, transport=QuickConnect())) if settings.api_key else None
        self._pace = Pace({"chat": settings.chat_per_minute, "decisions": settings.judge_per_minute, "embeddings": settings.embed_per_minute})
        self._http = httpx.Client(timeout=15, transport=QuickConnect(), headers={"api-subscription-key": settings.api_key})

    @contextmanager
    def _call(self, what: str) -> Iterator[SarvamAI]:
        if self._client is None:
            raise AppError(503, "no_key", "The server has no Sarvam API key. Set SARVAM_API_KEY in .env and restart.")
        if what != "embeddings":  # that one sends several requests, and each waits for its own turn
            self._pace.wait(what)
        try:
            yield self._client
        except ApiError as e:
            log.warning("Sarvam %s failed: status=%s body=%s", what, e.status_code, e.body)
            raise api_error(e) from e
        except httpx.HTTPError as e:
            log.warning("Sarvam %s unreachable: %s", what, type(e).__name__)
            raise AppError(503, "sarvam_unreachable", "Could not reach Sarvam. Check the connection and try again.") from e

    def json(self, messages: list[dict], name: str, schema: dict) -> str:
        s = self._settings
        with self._call("chat") as client:
            reply = client.chat.completions_v2(
                model=s.chat_model, messages=messages, temperature=0.4,
                max_tokens=s.chat_max_tokens, reasoning_effort=s.chat_reasoning_effort,
                response_format={"type": "json_schema",
                                 "json_schema": {"name": name, "strict": True, "schema": schema}},
            )
        if not reply.choices:
            return ""
        choice = reply.choices[0]
        if choice.finish_reason == "length":
            log.warning("Sarvam chat reply was cut off at max_tokens=%s", s.chat_max_tokens)
        return choice.message.content or ""

    def _decide(self, state: object, questions: dict[str, dict]) -> dict:
        with self._call("decisions") as client:
            answers = client.decisions.create(model=self._settings.judge_model, state=state, questions=questions).answers
        if questions.keys() - answers.keys():
            raise AppError(502, "sarvam_rejected", "Sarvam could not check this. Try again.")
        return answers

    def probability(self, state: object, claims: dict[str, str]) -> dict[str, float]:
        answers = self._decide(state, {k: {"type": "noul", "instructions": q} for k, q in claims.items()})
        return {k: float(answers[k].noul) for k in claims}

    def choose(self, state: object, questions: dict[str, tuple[str, dict[str, str]]]) -> dict[str, dict[str, float]]:
        answers = self._decide(state, {k: {"type": "choice", "instructions": q, "criteria": options}
                                       for k, (q, options) in questions.items()})
        return {k: dict(answers[k].probabilities) for k in questions}

    def embed(self, texts: list[str]) -> list[list[float]]:
        def batch(part: list[str]) -> list[list[float]]:
            self._pace.wait("embeddings")
            r = self._http.post(EMBED_URL, json={"model": self._settings.embed_model, "input": part})
            if r.status_code != 200:
                raise ApiError(status_code=r.status_code, body=r.text[:500])
            return [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
        with self._call("embeddings"), ThreadPoolExecutor(4) as pool:
            batches = list(pool.map(batch, [texts[i:i + EMBED_BATCH] for i in range(0, len(texts), EMBED_BATCH)]))
        return [v for b in batches for v in b]

    def transcribe(self, audio: bytes, content_type: str) -> Transcript:
        with self._call("speech-to-text") as client:
            try:
                # No language_code: Saaras detects it, so students can answer in Hindi, English or a mix.
                reply = client.speech_to_text.transcribe(
                    file=("answer." + content_type.split("/")[-1], audio, content_type),
                    model=self._settings.stt_model, mode=self._settings.stt_mode)
            except ApiError as e:
                raise recording_error(e) from e
        return Transcript((reply.transcript or "").strip(), reply.language_code)

    def dictate(self, audio: bytes, content_type: str, reference: str) -> Transcript:
        with self._call("dictation") as client:
            try:
                reply = client.dictate.transcribe(
                    file=("question." + content_type.split("/")[-1], audio, content_type), language_code="auto",
                    mode=self._settings.stt_mode, context={"reference": reference[:MAX_REFERENCE_CHARS]})
            except ApiError as e:
                raise recording_error(e) from e
        return Transcript((reply.text or "").strip(), reply.language_code)

    def dub(self, clip: Clip, language: str) -> str:
        with self._call("dubbing") as client:
            job = client.dubbing.create(
                source_language_code="auto", target_language_codes=[language.replace("od-", "or-")],
                export_options=["video" if clip.video else "audio", "vtt"], num_speakers=1, voice_cloning=False, voice_id=DUB_VOICE,
                job_name="lecture-clip").data
            client.dubbing.upload(job.upload_url, io.BytesIO(clip.data), content_type=mimetypes.guess_type(clip.name)[0])
            with suppress(ValidationError):  # the job starts, but the SDK (0.1.52) expects other fields in the reply
                client.dubbing.start(job_id=job.job_id)
        return job.job_id

    def call_address(self) -> dict:
        s = self._settings
        ids = (quote(i, safe="") for i in (s.voice_org_id, s.voice_workspace_id, s.voice_agent_id))
        with self._call("voice agent"):
            r = self._http.get(CALL_URL.format(*ids), params={"interaction_type": "call"}, headers={"X-API-Key": s.voice_api_key})
            if r.status_code != 200:
                raise ApiError(status_code=r.status_code, body=r.text[:500])
            reply = r.json()
        if not (reply.get("url") and reply.get("reference_id")):  # an agent without a committed version has no address
            raise AppError(503, "no_tutor", "The spoken tutor is not available now. You can still type your question.")
        return {"url": reply["url"], "reference_id": reply["reference_id"]}

    def dubbed(self, job: str) -> Dub:
        with self._call("dubbing") as client:
            try:
                live = client.dubbing.get_live_status(job_id=job).data
            except ApiError as e:
                if e.status_code not in (400, 404, 422):
                    raise
                raise AppError(404, "clip_gone", "This clip is no longer available. Translate it again.") from e
            if live.status in ("failed", "deleted"):
                log.warning("Dubbing failed: %s", live.error_message)
                return Dub("failed")
            if live.status not in ("completed", "partial_failure"):
                return Dub("working", min(live.progress or 0, 99))
            # The files are made after the job itself is complete.
            files = {e.export_type: e for e in client.dubbing.get_export_status(job_id=job, limit=100).data.exports or []}
        media, text = files.get("video") or files.get("audio"), files.get("vtt")
        if media and media.status == "failed" or not media and live.status == "partial_failure":
            return Dub("failed")
        if not media or media.status != "completed" or text and text.status not in ("completed", "failed"):
            return Dub("working", 99)
        return Dub("ready", 100, media.download_url or "", (text.download_url or "") if text else "")

    def download(self, address: str) -> bytes:
        try:
            return httpx.get(address, timeout=60).raise_for_status().content  # a signed address: the key is not sent
        except httpx.HTTPError as e:
            log.warning("A dubbed file could not be loaded: %s", type(e).__name__)
            raise AppError(503, "sarvam_down", "Sarvam is not available right now. Try again shortly.") from e

    def speak(self, text: str, language: str, lesson: bool = False) -> bytes:
        s = self._settings
        if lesson and s.lesson_tts_model and len(text) <= MAX_LESSON_CHARS:
            try:
                return self._say(text, language, s.lesson_tts_model)
            except AppError as e:
                log.warning("The lesson voice failed (%s), so the usual one is used", e.code)
        return self._say(text, language, s.tts_model)

    def _say(self, text: str, language: str, model: str) -> bytes:
        s = self._settings
        speaker = {"en-IN": s.tts_speaker_en, "hi-IN": s.tts_speaker_hi, **SPEAKERS}.get(language, s.tts_speaker_en)
        with self._call("text-to-speech") as client:
            reply = client.text_to_speech.convert(text=text[:MAX_SPEECH_CHARS], language_code=language, model=model,
                                                  speaker=speaker, output_audio_codec="mp3")
        return base64.b64decode("".join(reply.audios))

    def translate(self, text: str, source: str, target: str) -> str:
        with self._call("translate") as client:
            return client.text.translate(input=text, source_language_code=source, target_language_code=target,
                                         model=self._settings.translate_model, mode="modern-colloquial").translated_text

    def read_scan(self, pdf: bytes, language: str) -> list[ScanBlock]:
        with self._call("Document AI") as client:
            job = client.doc_ai.parse(file=[("notes.pdf", pdf, "application/pdf")], language=language, output_format="json")
            deadline = time.monotonic() + SCAN_SECONDS
            while (status := client.doc_ai.get_status(job_id=job.job_id).status) not in (
                    "completed", "partially_completed", "failed", "rejected"):
                if time.monotonic() > deadline:
                    raise AppError(504, "scan_slow", "Reading the scan is taking too long. Try again with fewer pages.")
                time.sleep(2)
            if status in ("failed", "rejected"):
                raise AppError(502, "scan_failed", "The scanned pages could not be read. Try a clearer scan.")
            result = client.doc_ai.get_results(job.job_id)
        # "image" blocks hold a description the model wrote, not text from the page: citing them would be wrong.
        return [ScanBlock(page.page_num, b.text, tuple(b.bbox_norm))
                for d in result.documents for page in d.pages for b in page.blocks or []
                if b.text and b.bbox_norm and b.layout_tag != "image"]
