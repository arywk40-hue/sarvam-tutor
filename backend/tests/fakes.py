"""Fakes used by every test: no network, no credits."""

import re
import json

import pymupdf

from app.sarvam import Dub, Transcript

PAGE_1 = ("Gradient descent updates the weights in small steps against the gradient of the loss. "
          "If the learning rate is too large, the updates overshoot the minimum and the loss can diverge. "
          "If the learning rate is too small, training becomes slow and may stop before it reaches a good solution. "
          "A common remedy is to reduce the learning rate as training goes on.")

GOOD = {
    "topic": "Learning rate", "question": "Why can a very large learning rate make training fail?",
    "points": [
        {"point": "Updates overshoot the minimum", "passage": 2},
        {"point": "The loss can diverge", "passage": 2},
    ],
}

GOOD_HI = {
    "topic": "Learning rate", "question": "Learning rate बहुत ज़्यादा होने पर training fail क्यों हो सकती है?",
    "points": [
        {"point": "Updates minimum से आगे निकल जाते हैं", "passage": 2},
        {"point": "Loss बढ़ता जा सकता है", "passage": 2},
    ],
}


GOOD_MCQ = {
    "topic": "Learning rate", "question": "What happens when the learning rate is too large?", "correct": "The loss can diverge",
    "wrong": ["Training becomes slow", "Nothing changes", "The gradient disappears"],
    "explanation": "The updates overshoot the minimum and the loss can diverge.", "passage": 2,
}

GOOD_ANSWER = {"topic": "Large learning rate", "statements": [
    {"text": "The updates overshoot the minimum.", "passage": 2}, {"text": "A common remedy is to reduce the rate.", "passage": 4}]}


class FakeSarvam:
    """Chat replies come in order and the last one repeats. An exception in the list is raised instead.
    `yes` gives Prism's probability for a yes/no question, `again` for one about a repeat, and `pick` the option it chooses."""

    def __init__(self, *replies, heard="Loss diverge हो सकता है।", yes=lambda text: 0.9, again=lambda text, state: 0.1, pick=None, blocks=(), vectors=(("learning rate", "सीखने"),)):
        self.replies = list(replies) or [GOOD]
        self.heard, self.yes, self.again, self.pick, self.blocks = heard, yes, again, pick, list(blocks)
        self.vectors = vectors
        self.calls: list[list[dict]] = []
        self.meant: dict | Exception = {}  # what the understanding step replies; empty: the question as it is
        self.read: list[str] = []          # what that step was sent
        self.cover = "full"
        self.used: list[tuple] = []

    def json(self, messages, name, schema):
        if name == "understand":
            self.read.append(messages[1]["content"])
            if isinstance(self.meant, Exception):
                raise self.meant
            return json.dumps(self.meant)
        self.calls.append(messages)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)

    def probability(self, state, claims):
        return {k: self.again(text, state) if "in different words" in text else self.yes(text) for k, text in claims.items()}

    def choose(self, state, questions):
        def one(text, options):
            if "indian" in options:  # is it English after all
                return {k: float(k == ("indian" if "kya" in str(state) else "english")) for k in options}
            if "teach" in options:  # is it small talk after all
                return {k: float(k == "talk") for k in options}
            if "none" in options:  # how much of a doubt the notes cover
                return {k: 0.9 if k == self.cover else 0.05 for k in options}
            chosen = self.pick(text) if self.pick else next(
                (k for k, v in options.items() if v == GOOD_MCQ["correct"]),
                next((k for k, v in options.items() if v in GOOD_MCQ["wrong"]), next(iter(options))))
            return {k: 0.8 if k == chosen else 0.1 for k in options} if chosen else dict.fromkeys(options, 0.3)
        return {k: one(*q) for k, q in questions.items()}

    def embed(self, texts):
        """A vector with one place per idea, so that texts about the same idea are close in any language."""
        self.used.append(("embed", len(texts)))
        if isinstance(self.vectors, Exception):
            raise self.vectors
        rows = [[float(any(w in t.casefold() for w in words)) for words in self.vectors] + [0.1] for t in texts]
        return [[x / sum(y * y for y in row) ** .5 for x in row] for row in rows]

    def transcribe(self, audio, content_type):
        self.used.append(("transcribe", audio, content_type))
        if isinstance(self.heard, Exception):
            raise self.heard
        return Transcript(self.heard, "hi-IN")

    def dictate(self, audio, content_type, reference):
        self.used.append(("dictate", content_type, reference))
        if isinstance(self.heard, Exception):
            raise self.heard
        return Transcript(self.heard, "hi-IN")

    def call_address(self):
        self.used.append(("call",))
        return {"url": "wss://calls.example/one", "reference_id": "r1"}

    def dub(self, clip, language):
        self.used.append(("dub", clip, language))
        return "job-12345678"

    def dubbed(self, job):
        return Dub("ready", 100, "https://files.example/clip.mp4", "https://files.example/clip.vtt")

    def download(self, address):
        self.used.append(("download", address))
        return b"WEBVTT" if address.endswith("vtt") else b"video"

    def speak(self, text, language, lesson=False):
        self.used.append(("speak", text, language))
        return b"mp3"

    def translate(self, text, source, target):
        self.used.append(("translate", source, target))
        if text.startswith("[["):  # several texts in one request, each behind a numbered marker
            return re.sub(r"(\[\[\d+\]\]) ", rf"\1 {target}: ", text)
        return f"{target}: {text}"

    def read_scan(self, pdf, language):
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            self.used.append(("read_scan", len(doc), language))
        return self.blocks


def make_pdf(*pages: str, password: str | None = None) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox((60, 60, 535, 780), text, fontsize=12)
    if password:
        return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    return doc.tobytes()


def make_scan(*texts: str) -> bytes:
    """Typed text for a string, or a page that is only an image for an empty one."""
    doc = pymupdf.open(stream=make_pdf(*texts), filetype="pdf")
    for page, text in zip(doc, texts, strict=True):
        if not text:
            page.insert_image(page.rect, pixmap=pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 20, 20)))
    return doc.tobytes()
