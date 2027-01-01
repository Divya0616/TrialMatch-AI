"""Offline stand-in for ClinicalTrials.gov, using bundled FICTIONAL trials.

It has the same two functions as trials_api, so the rest of the app cannot tell
the difference. Turn it on with DEMO_MODE=1.
"""

import json
from functools import lru_cache
from pathlib import Path

from src.nlp import concept_ids
from src.trials_api import TrialNotFoundError, parse_study

DEMO_FILE = Path(__file__).parent / "data" / "demo_trials.json"


@lru_cache(maxsize=1)
def _all_trials():
    with open(DEMO_FILE, encoding="utf-8") as file:
        return [parse_study(study) for study in json.load(file)["studies"]]


def search_trials_page(condition, page_size=10, page_token=None, status=None):
    """Find fictional trials by word or by known medical concept."""
    wanted = concept_ids(condition)
    matches = []
    for trial in _all_trials():
        text = " ".join([trial["title"], *trial["conditions"]])
        found = condition.lower() in text.lower() or wanted & concept_ids(text)
        if found and (not status or trial["status"] == status):
            matches.append(trial)
    start = int(page_token) if (page_token or "").isdigit() else 0
    end = start + page_size
    return {
        "trials": matches[start:end],
        "next_page_token": str(end) if end < len(matches) else None,
        "total": len(matches),
    }


def get_trial(nct_id):
    for trial in _all_trials():
        if trial["nct_id"] == nct_id:
            return trial
    raise TrialNotFoundError("That trial is not in the demo data.")
