"""Mark answers whose right marks are known, through the real viva marking. Reports how often the two agree.

Run from backend/ (this calls Sarvam and uses credits):
    .venv/bin/python ../eval/bench_viva.py --out ../eval/results/viva.json
Every answer in viva_answers.jsonl was written to state some of the points and to leave out or contradict the others.
viva_hinglish.jsonl (--answers) has answers in mixed Hindi and English, on the ten other pages of the notes. "not covered" is for a vague
answer: close or missed are both fair.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from app.config import load_settings  # noqa: E402
from app.pdf import extract_pages, passages  # noqa: E402
from app.sarvam import SarvamClient  # noqa: E402
from app.viva import Point, Question, grade_answer  # noqa: E402


def overlap(a: str, b: str) -> int:
    return len(set(a.lower().replace(".", "").split()) & set(b.lower().replace(".", "").split()))


def same(right: str, given: str) -> bool:
    return given in ("partial", "missed") if right == "not covered" else right == given


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--out", type=Path)
    args.add_argument("--answers", type=Path, default=HERE / "viva_answers.jsonl")
    args = args.parse_args()
    pages = {p.number: p for p in extract_pages((HERE / "intro_ml.pdf").read_bytes(), 60)}
    rows = [json.loads(line) for line in args.answers.read_text().splitlines()]
    sarvam = SarvamClient(load_settings())

    def mark(row: dict) -> dict:
        found = passages(pages[row["page"]])
        points = [Point(point=p, page=row["page"], quote=max(found, key=lambda x: overlap(p, x.text)).text, boxes=[]) for p in row["points"]]
        g = grade_answer(sarvam, Question(page=row["page"], language="en", topic="", question=row["question"], points=points), row["answer"])
        return {**row, "given": [p.status for p in g.points], "score": g.score}

    with ThreadPoolExecutor(3) as pool:
        done = list(pool.map(mark, rows))
    table: Counter = Counter()
    kinds = defaultdict(lambda: [0, 0])
    for r in done:
        for right, given in zip(r["marks"], r["given"], strict=True):
            table[right, given] += 1
            kinds[r["kind"]][0] += same(right, given)
            kinds[r["kind"]][1] += 1
    for right in ("covered", "missed", "not covered"):
        print(f"should be {right:11}", {g: table[right, g] for g in ("covered", "partial", "missed", "unclear")})
    print("same mark:", sum(n for (a, b), n in table.items() if same(a, b)), "of", sum(table.values()))
    print({k: f"{a} of {b}" for k, (a, b) in kinds.items()})
    for r in done:
        if not all(map(same, r["marks"], r["given"])):
            print("-", r["kind"], "|", r["answer"][:110], "|", list(zip(r["points"], r["marks"], r["given"], strict=True)))
    if args.out:
        args.out.write_text(json.dumps(done, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
