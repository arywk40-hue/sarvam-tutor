"""One real Sarvam 105B call, which spends a little credit. From backend/: .venv/bin/python scripts/first_call.py"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings  # noqa: E402
from app.errors import AppError  # noqa: E402
from app.pdf import Block, Page  # noqa: E402
from app.sarvam import SarvamClient  # noqa: E402
from app.viva import write_question  # noqa: E402

NOTES = ("Gradient descent updates the weights in small steps against the gradient of the loss. If the learning rate is "
         "too large, the updates overshoot the minimum and the loss can diverge. If the learning rate is too small, "
         "training becomes slow and may stop before it reaches a good solution.")

settings = load_settings()
page = Page(1, (Block(NOTES, (0, 0, 1, 1)),))
for language in ("en", "hi"):
    start = time.monotonic()
    try:
        q = write_question(SarvamClient(settings), [page], language, [])
    except AppError as e:
        sys.exit(f"{e.code}: {e.message}")
    print(f"\n[{settings.chat_model}, {language}, {time.monotonic() - start:.1f} s] {q.topic}\n{q.question}")
    for p in q.points:
        print(f"  - {p.point}\n    page says: \"{p.quote}\"")
