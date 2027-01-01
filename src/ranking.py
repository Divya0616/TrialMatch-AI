"""Orders trials so that the most useful ones to read come first.

The review score (0 to 100) says how well a trial's checked criteria line up
with the profile. It is NOT a probability that the patient is eligible.

  up to 60 points   the share of all criteria that are met
  up to 40 points   how closely the trial's condition fits the profile
  minus 20 points   for each criterion that is not met (never below 0)

Recruitment status is never part of the score. It is used only for ordering,
because a closed trial cannot be joined however well it fits.
"""

from src.models import MATCH, NOT_MATCH, UNKNOWN

OPEN_STATUSES = {"RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION", "AVAILABLE"}

CONFLICT = "CONFLICT"
NEEDS_REVIEW = "NEEDS_REVIEW"
NO_CONFLICT = "NO_CONFLICT"


def summarise(results, relevance):
    """Count the outcomes and calculate the review score for one trial."""
    outcomes = [result.outcome for result in results]
    met, unmet, unknown = (outcomes.count(name) for name in (MATCH, NOT_MATCH, UNKNOWN))

    score = max(0, 60 * met / max(1, len(outcomes)) + 40 * relevance - 20 * unmet)
    if unmet:
        overall = CONFLICT
    elif unknown:
        overall = NEEDS_REVIEW
    else:
        overall = NO_CONFLICT
    return {
        "met": met,
        "unmet": unmet,
        "unknown": unknown,
        "total": len(outcomes),
        "condition_relevance": relevance,
        "score": round(score),
        "overall": overall,
    }


def rank_key(trial, summary):
    """Sorting key: conflicts last, then closed trials last, then best score first."""
    return (
        summary["unmet"] > 0,
        trial.get("status") not in OPEN_STATUSES,
        -summary["score"],
        trial.get("nct_id") or "",
    )
