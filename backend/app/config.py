"""Settings from the environment or the repo-root `.env`. The API key never leaves the backend."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    api_key: str = field(default="", repr=False)
    chat_model: str = "sarvam-105b"
    # Reasoning tokens count toward max_tokens, so both are always sent explicitly.
    chat_reasoning_effort: str = "low"
    # A detailed answer with its reasoning can pass 1,000. The cap stops the occasional runaway reply (the Starter plan allows 4096).
    chat_max_tokens: int = 2048
    stt_model: str = "saaras:v4"
    stt_mode: str = "codemix"  # English words in English, the rest in native script
    tts_model: str = "bulbul:v4-flash"
    lesson_tts_model: str = ""  # another Sarvam voice model for video lessons; empty = the same as everywhere
    tts_speaker_en: str = "aparna_en_edtech"
    tts_speaker_hi: str = "ishita_hi_edtech"
    judge_model: str = "sarvam-prism"
    embed_model: str = "embeddinggemma-2"
    translate_model: str = "mayura:v1"
    max_pdf_mb: int = 20
    max_pdf_pages: int = 300
    max_notes_mb: int = 500      # memory for everyone's notes; the least recently used go first
    # Sarvam calls per minute that this server may make, a little under the Starter plan's 60, 120 and 120.
    # Two servers on one account need half each. 0 = no limit.
    chat_per_minute: int = 55
    judge_per_minute: int = 110
    embed_per_minute: int = 110
    # Both together switch on accounts. The client id is public; the database address holds a password.
    google_client_id: str = ""
    database_url: str = field(default="", repr=False)
    threads: int = 100            # requests that can wait for a model at the same time
    requests_per_minute: int = 0  # paid requests per visitor; 0 = no limit. Set both limits on a public server
    requests_per_day: int = 0     # paid requests for everyone together
    clips_per_day: int = 5        # lecture clips for everyone together: one can cost Rs 20 or a little more. 0 = no limit

    # The agent for spoken conversations. All four are in the Voice Agents part of the Sarvam account, which has keys of its own.
    # Together they switch calls on.
    voice_api_key: str = field(default="", repr=False)
    voice_org_id: str = ""
    voice_workspace_id: str = ""
    voice_agent_id: str = ""
    calls_per_day: int = 10       # calls for everyone together: Rs 3.50 a minute, up to three minutes. 0 = no limit

    public_url: str = ""          # Render sets this. The app visits it every minute to stay awake

    @property
    def calls(self) -> bool:
        return bool(self.voice_api_key and self.voice_org_id and self.voice_workspace_id and self.voice_agent_id)


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    env = os.environ.get
    return Settings(
        api_key=env("SARVAM_API_KEY", "").strip(),
        chat_model=env("CHAT_MODEL") or Settings.chat_model,
        chat_reasoning_effort=env("CHAT_REASONING_EFFORT") or Settings.chat_reasoning_effort,
        chat_max_tokens=int(env("CHAT_MAX_TOKENS") or Settings.chat_max_tokens),
        stt_model=env("STT_MODEL") or Settings.stt_model,
        tts_model=env("TTS_MODEL") or Settings.tts_model,
        google_client_id=env("GOOGLE_CLIENT_ID", "").strip(),
        database_url=env("DATABASE_URL", "").strip(),
        lesson_tts_model=env("LESSON_TTS_MODEL", "").strip(),
        tts_speaker_en=env("TTS_SPEAKER_EN") or Settings.tts_speaker_en,
        tts_speaker_hi=env("TTS_SPEAKER_HI") or Settings.tts_speaker_hi,
        judge_model=env("JUDGE_MODEL") or Settings.judge_model,
        embed_model=env("EMBED_MODEL") or Settings.embed_model,
        translate_model=env("TRANSLATE_MODEL") or Settings.translate_model,
        max_pdf_mb=int(env("MAX_PDF_MB") or Settings.max_pdf_mb),
        max_pdf_pages=int(env("MAX_PDF_PAGES") or Settings.max_pdf_pages),
        max_notes_mb=int(env("MAX_NOTES_MB") or Settings.max_notes_mb),
        chat_per_minute=int(env("CHAT_PER_MINUTE") or Settings.chat_per_minute),
        judge_per_minute=int(env("JUDGE_PER_MINUTE") or Settings.judge_per_minute),
        embed_per_minute=int(env("EMBED_PER_MINUTE") or Settings.embed_per_minute),
        threads=int(env("THREADS") or Settings.threads),
        requests_per_minute=int(env("REQUESTS_PER_MINUTE") or Settings.requests_per_minute),
        requests_per_day=int(env("REQUESTS_PER_DAY") or Settings.requests_per_day),
        clips_per_day=int(env("CLIPS_PER_DAY") or Settings.clips_per_day),
        voice_api_key=env("VOICE_API_KEY", "").strip(),
        voice_org_id=env("VOICE_ORG_ID", "").strip(),
        voice_workspace_id=env("VOICE_WORKSPACE_ID", "").strip(),
        voice_agent_id=env("VOICE_AGENT_ID", "").strip(),
        calls_per_day=int(env("CALLS_PER_DAY") or Settings.calls_per_day),
        public_url=env("RENDER_EXTERNAL_URL", "").strip().rstrip("/"),
    )
