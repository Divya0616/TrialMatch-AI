"""Application logic that sits between the web routes and everything else.

Routes ask a question ("search asthma for profile 3"). This file decides which
steps answer it: check the cache, call the API, run the matching, save results.
"""

from datetime import datetime, timedelta, timezone

from src.matching import evaluate_trial
from src.models import PatientProfile
from src.ranking import rank_key
from src.trials_api import TrialNotFoundError, TrialsApiError

PAGE_SIZE = 10


class TrialService:
    """Finds trials and compares them with profiles."""

    def __init__(self, database, client, cache_hours=24):
        """client is anything with search_trials_page() and get_trial()."""
        self.database = database
        self.client = client
        self.cache_time = timedelta(hours=cache_hours)

    def _is_fresh(self, timestamp):
        age = datetime.now(timezone.utc) - datetime.fromisoformat(timestamp)
        return age < self.cache_time

    def search(self, condition, status="", page_token=""):
        """Return one page of trials, from the cache when it is recent enough.

        If the API fails, an older saved copy is returned with a notice.
        """
        key = (" ".join(condition.lower().split()), status, page_token, PAGE_SIZE)
        saved = self.database.get_search(*key)
        if saved and self._is_fresh(saved["created_at"]):
            return {**saved, "notice": None}
        try:
            page = self.client.search_trials_page(
                condition, PAGE_SIZE, page_token or None, status or None
            )
        except TrialsApiError as error:
            if saved:
                day = saved["created_at"][:10]
                return {**saved, "notice": f"{error} Showing results saved on {day}."}
            raise
        page["trials"] = [trial for trial in page["trials"] if trial.get("nct_id")]
        self.database.save_trials(page["trials"])
        self.database.save_search(*key, page)
        return {**page, "notice": None}

    def get_trial(self, nct_id):
        """Return one trial, from the database when it is recent enough."""
        trial, fetched_at = self.database.get_trial(nct_id)
        if trial and self._is_fresh(fetched_at):
            return trial
        try:
            fresh = self.client.get_trial(nct_id)
        except TrialNotFoundError:
            raise
        except TrialsApiError:
            if trial:
                return trial
            raise
        self.database.save_trials([fresh])
        return fresh

    def compare(self, profile_data, trials):
        """Evaluate trials for a saved profile, save the results and rank them.

        Returns a list of {"trial": ..., "evaluation": ...}, best to read first.
        """
        profile = PatientProfile.from_dict(profile_data)
        pairs = [
            {"trial": trial, "evaluation": evaluate_trial(profile, trial)}
            for trial in trials
        ]
        self.database.save_matches(profile.id, [pair["evaluation"] for pair in pairs])
        pairs.sort(key=lambda p: rank_key(p["trial"], p["evaluation"]["summary"]))
        return pairs
