#!/usr/bin/env python3
"""Does the picture judge of a set of definitions judge right, and the same way every time?

It runs the reviewer (the Skill `image.review` of the set, with the `claude` CLI) on pictures whose verdict is known (tests/fixtures/pictures) N times each and reports
accuracy (the verdict is the expected one) and stability (the N runs agree). Run it after editing `image.review/SKILL.md`; it costs money (about 0.04 USD a call).

    python3 scripts/validate_judge.py [--definitions DIR] [--runs 3] [--out report.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["ATOM_IMAGE_REVIEW"] = "on"

from atom_media import image_review  # noqa: E402
from atom_skill.instructions import sections_of  # noqa: E402

PICTURES = ROOT / "tests" / "fixtures" / "pictures"
# The technical verdict expected from each picture: which defects a person sees in it.
TECHNICAL = {
    "words-and-two-panels": {"text-in-image", "stacked-frames"},
    "words-over-conveyor": {"text-in-image"},
    "two-panels-hands": {"stacked-frames"},
    "clean-workbench": set(),
    "conveyor-lamp": set(),
    "hall-hook": set(),
    "paper-stack-scene": set(),
    "paper-stack-hook": set(),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--definitions", default=str(ROOT / "definitions" / "newsletter-video"))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", default="")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    reviewer = Path(args.definitions) / "skills" / "media" / "image.review" / "SKILL.md"
    image_review.use_prompts(sections_of(Path(args.definitions) / "skills" / "media" / "image.generation" / "run.py", "image.review"))
    cases = [{"label": name, "kind": "technical", "file": PICTURES / f"{name}.jpg", "scene": None, "expected": sorted(expected)} for name, expected in TECHNICAL.items()]
    for item in json.loads((PICTURES / "message-cases.json").read_text(encoding="utf-8")):
        cases.append({"label": item["label"], "kind": "message", "file": PICTURES / item["file"], "scene": item["scene"], "expected": ["off-message"] if item["expected"] == "bad" else []})
    jobs = [(case, run) for case in cases for run in range(args.runs)]

    def judge(job):
        case, _ = job
        verdict = image_review.review(case["file"], case["scene"])
        if "unavailable" in verdict:
            return {"error": verdict["unavailable"], "cost": 0.0}
        kinds = {item["defect"] for item in image_review.defects_of(verdict)}
        if case["kind"] == "technical":
            kinds -= {"off-message"}
        return {"defects": sorted(kinds), "words_read": verdict.get("words_read"), "cost": float(verdict.get("cost_usd") or 0.0)}

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(judge, jobs))
    rows, correct, total, stable, cost = [], 0, 0, 0, 0.0
    for case in cases:
        mine = [result for (job_case, _), result in zip(jobs, results) if job_case is case]
        answers = [tuple(r["defects"]) for r in mine if "defects" in r]
        errors = sum(1 for r in mine if "error" in r)
        right = sum(1 for answer in answers if list(answer) == case["expected"])
        agree = len(set(answers)) <= 1 and not errors
        correct, total, stable = correct + right, total + len(mine), stable + (1 if agree else 0)
        cost += sum(r["cost"] for r in mine)
        rows.append({"case": case["label"], "kind": case["kind"], "expected": case["expected"], "answers": [list(a) for a in answers], "right": f"{right}/{len(mine)}", "stable": agree, "errors": errors, "words_read": [r.get("words_read") for r in mine]})
    report = {"runs": args.runs, "accuracy": round(correct / total, 3) if total else 0, "stable_cases": f"{stable}/{len(cases)}", "cost_usd": round(cost, 3), "reviewer": str(reviewer), "cases": rows}
    for row in rows:
        mark = "ok " if row["right"].split("/")[0] == row["right"].split("/")[1] and row["stable"] else "-- "
        print(f"{mark}{row['case']:<28} expected {row['expected']!s:<34} right {row['right']} stable {row['stable']} {'' if row['kind']=='message' else row['words_read']}")
    print(f"\naccuracy {report['accuracy']:.1%}  stable cases {report['stable_cases']}  cost {report['cost_usd']} USD")
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
