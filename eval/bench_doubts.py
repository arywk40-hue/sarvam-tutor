"""Ask the gold questions through the real doubt pipeline. Reports time, citations and what is outside the notes.

Run from backend/ (this calls Sarvam and uses credits):
    .venv/bin/python ../eval/bench_doubts.py --set dev --out ../eval/results/dev.json
--pad adds unrelated pages around the notes, to test a long PDF.
"""

import argparse
import json
import os
import statistics
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("APP", str(HERE.parent / "backend")))  # APP: another copy, to compare

from app import tutor  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.errors import AppError  # noqa: E402
from app.pdf import extract_pages  # noqa: E402
from app.sarvam import SarvamClient  # noqa: E402


class Timed:
    """Passes every call through and notes how long it took."""

    def __init__(self, inner):
        self._inner, self.calls, self._lock = inner, [], threading.Lock()

    def __getattr__(self, name):
        method = getattr(self._inner, name)

        def call(*args):
            t = time.monotonic()
            try:
                return method(*args)
            finally:
                with self._lock:
                    self.calls.append((name, time.monotonic() - t))
        return call


def padded(notes: bytes, pads: list[str]) -> tuple[bytes, int]:
    """Half of the padding before the notes and half after. Returns the PDF and how far the page numbers moved."""
    texts = [t for p in pads for t in (lambda s: [s[i:i + 2800] for i in range(0, len(s), 2800)])(Path(p).read_text())]
    out, src = pymupdf.open(), pymupdf.open(stream=notes, filetype="pdf")
    def add(parts):
        for t in parts:
            for n, para in enumerate(t.split("\n\n")):
                if n == 0:
                    page, y = out.new_page(), 40
                h = 12 * (len(para) // 95 + para.count("\n") + 2)
                page.insert_textbox((40, y, 570, y + h), para, fontsize=8)
                y += h
                if y > 780:
                    page, y = out.new_page(), 40
    half = len(texts) // 2
    add(texts[:half])
    shift = len(out)
    out.insert_pdf(src)
    add(texts[half:])
    return out.tobytes(), shift


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--set", choices=["dev", "heldout"], default="dev")
    a.add_argument("--limit", type=int, default=0, help="use every n-th question so that this many are asked")
    a.add_argument("--pad", nargs="*", default=[])
    a.add_argument("--gap", type=float, default=1.0, help="seconds between questions (rate limits)")
    a.add_argument("--mode", default="brief")
    a.add_argument("--out")
    o = a.parse_args()
    gold = [json.loads(x) for x in (HERE / f"{o.set}.jsonl").read_text().splitlines()]
    if o.limit and o.limit < len(gold):
        gold = [gold[i * len(gold) // o.limit] for i in range(o.limit)]
    data, shift = padded((HERE / "intro_ml.pdf").read_bytes(), o.pad)
    pages = extract_pages(data, 1000)
    client = SarvamClient(load_settings())
    prepare = None
    if hasattr(tutor, "Notes"):
        t = time.monotonic()
        notes = tutor.Notes(client, pages)
        notes.ready()
        prepare = time.monotonic() - t
        ask = lambda s, q: tutor.answer_doubt(s, notes, q, "en", [], o.mode)  # noqa: E731
    else:
        ask = lambda s, q: tutor.answer_doubt(s, pages, q, "en", [])  # noqa: E731
    print(f"{len(pages)} pages, {sum(len(p.text) for p in pages)} characters, {len(gold)} questions, prepare {prepare}")

    def one(g: dict) -> dict:
        sarvam = Timed(client)
        t = time.monotonic()
        try:
            d, error = ask(sarvam, g["question"]), None
        except AppError as e:
            d, error = None, e.code
        took = time.monotonic() - t
        time.sleep(o.gap)
        got = {s.page for s in d.statements if s.page} if d else set()
        return {"id": g["id"], "type": g["type"], "question": g["question"], "seconds": round(took, 2), "error": error,
                "found": bool(d and d.found), "want": sorted({x["page"] + shift for x in g["gold"]}), "got": sorted(got),
                "answer": [s.text for s in d.statements] if d else [], "calls": [[n, round(s, 2)] for n, s in sarvam.calls]}
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(one, gold))
    inside = [r for r in rows if r["want"]]
    vague = [r for r in rows if r["type"] == "ambiguous"]  # "Is it better?" with nothing before it
    outside = [r for r in rows if r["type"] == "off_material"]
    secs = sorted(r["seconds"] for r in rows if r["found"])
    summary = {
        "answered_from_right_page": f"{sum(bool(set(r['want']) & set(r['got'])) for r in inside)}/{len(inside)}",
        "every_gold_page_cited": f"{sum(set(r['want']) <= set(r['got']) for r in inside)}/{len(inside)}",
        "wrongly_called_outside_the_notes": f"{sum(not r['found'] and not r['error'] for r in inside)}/{len(inside)}",
        "off_material_marked_as_outside": f"{sum(not r['found'] for r in outside)}/{len(outside)}",
        "vague_answered": f"{sum(bool(r['answer']) for r in vague)}/{len(vague)}",
        "seconds_median": secs and round(statistics.median(secs), 2), "seconds_p90": secs and secs[int(.9 * (len(secs) - 1))],
        "seconds_max": secs and secs[-1], "prepare_seconds": prepare and round(prepare, 2)}
    stages = defaultdict(list)
    for r in rows:
        for n, s in r["calls"]:
            stages[n].append(s)
    summary["calls"] = {n: {"count": len(v), "median": round(statistics.median(v), 2)} for n, v in stages.items()}
    summary["errors"] = f"{sum(bool(r['error']) for r in rows)}/{len(rows)}"
    print(json.dumps(summary, indent=1))
    for r in rows:
        if r["error"] or bool(r["want"]) != r["found"] or not set(r["want"]) <= set(r["got"]):
            print("CHECK", r["type"], "|", r["question"], "| want", r["want"], "got", r["got"], r["error"] or "")
    if o.out:
        Path(o.out).parent.mkdir(parents=True, exist_ok=True)
        Path(o.out).write_text(json.dumps({"set": o.set, "pages": len(pages), "summary": summary, "rows": rows}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
