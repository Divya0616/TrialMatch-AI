"""Measures the matching rules against hand-labelled statements.

Run from the project folder:  python -m evaluation.evaluate
"""

import json
import sys
from collections import Counter
from pathlib import Path

from sklearn.metrics import classification_report

from src.criteria import Criterion
from src.matching import check_statement
from src.models import MATCH, NOT_MATCH, UNKNOWN, PatientProfile
from src.profiles import load_examples

DATASET = Path(__file__).parent / "labelled_statements.json"
LABELS = [MATCH, NOT_MATCH, UNKNOWN]


def run_evaluation():
    """Return one record per statement: the item, its prediction and the reason."""
    with open(DATASET, encoding="utf-8") as file:
        items = json.load(file)["items"]
    profiles = {name: PatientProfile.from_dict(data) for name, data in load_examples().items()}
    records = []
    for item in items:
        result = check_statement(Criterion(item["section"], item["text"]), profiles[item["profile"]])
        records.append({**item, "predicted": result.outcome, "reason": result.explanation})
    return records


def count_errors(records):
    """Separate harmful mistakes from cautious ones."""
    counts = Counter()
    for record in records:
        if record["predicted"] == record["expected"]:
            counts["correct"] += 1
        elif record["predicted"] == UNKNOWN:
            counts["too_cautious"] += 1
        else:
            counts["wrong_definite"] += 1
    return counts


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    records = run_evaluation()
    counts = count_errors(records)
    print(f"Statements:              {len(records)}")
    print(f"Correct:                 {counts['correct']}")
    print(f"Too cautious (UNKNOWN):  {counts['too_cautious']}")
    print(f"Wrong definite answers:  {counts['wrong_definite']}\n")
    print(classification_report(
        [r["expected"] for r in records], [r["predicted"] for r in records],
        labels=LABELS, digits=2, zero_division=0))
    for record in records:
        if record["predicted"] != record["expected"]:
            print(f"- [{record['profile']}, {record['section']}] {record['text']}")
            print(f"  expected {record['expected']}, got {record['predicted']}: {record['reason']}")


if __name__ == "__main__":
    main()
