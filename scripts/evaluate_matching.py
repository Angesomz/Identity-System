"""Evaluate configured decision thresholds against independently labeled score trials."""
import argparse
from collections import Counter
import csv
import json
import math

from services.matching.decision_engine import DecisionEngine


def flag(value):
    if value not in ("0", "1"):
        raise ValueError("Labels must be 0 or 1.")
    return value == "1"


def evaluate(rows, policy):
    counts = {"verify": Counter(), "identify": Counter()}
    for line, row in enumerate(rows, 2):
        try:
            mode = row["mode"]
            group = counts[mode]
            expected = flag(row["genuine_or_enrolled"])
            correct = expected if mode == "verify" else flag(row["correct_top1"])
            if correct and not expected:
                raise ValueError("Unknown subjects cannot have a correct top candidate.")
            runner = float(row["runner_up"]) if row.get("runner_up") else None
            score = float(row["score"])
            if runner is not None and (not math.isfinite(runner) or not -1 <= runner <= score):
                raise ValueError("Runner-up must be a valid similarity no greater than the top score.")
            decision, _ = policy.decide(score, identification=mode == "identify", runner_up=runner)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid labeled score trial on line {line}: {exc}") from exc
        accepted = decision == "MATCH_FOUND"
        group["trials"] += 1
        group["positive_trials" if expected else "negative_trials"] += 1
        group["false_accepts"] += int(not expected and accepted)
        group["misses"] += int(expected and not (accepted and correct))
        group["wrong_identity_accepts_on_enrolled"] += int(expected and accepted and not correct)
        group["manual_reviews"] += int(decision == "UNCERTAIN")
    results = {}
    for mode, group in counts.items():
        def rate(n, d):
            return group[n] / group[d] if group[d] else None
        results[mode] = {**group, "FMR" if mode == "verify" else "FPIR": rate("false_accepts", "negative_trials"),
                         "FNMR" if mode == "verify" else "FNIR": rate("misses", "positive_trials")}
    return {"policy": policy.version, "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", help="CSV with mode, genuine_or_enrolled, correct_top1, score, runner_up")
    args = parser.parse_args()
    with open(args.trials, newline="", encoding="utf-8-sig") as stream:
        print(json.dumps(evaluate(csv.DictReader(stream), DecisionEngine()), indent=2))
