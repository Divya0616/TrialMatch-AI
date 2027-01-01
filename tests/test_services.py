"""Caching, saved data and the evaluation dataset."""

import pytest

from evaluation.evaluate import count_errors, run_evaluation
from src import demo_client
from src.database import Database
from src.profiles import load_examples
from src.services import TrialService
from src.trials_api import TrialsApiError


class CountingClient:
    """Demo data that counts calls and can be told to fail."""

    def __init__(self):
        self.calls, self.broken = 0, False

    def search_trials_page(self, *args):
        self.calls += 1
        if self.broken:
            raise TrialsApiError("Registry is down.")
        return demo_client.search_trials_page(*args)

    get_trial = staticmethod(demo_client.get_trial)


@pytest.fixture
def api():
    return CountingClient()


def make_service(tmp_path, api, cache_hours=24):
    return TrialService(Database(tmp_path / "test.db"), api, cache_hours)


def test_repeated_search_uses_the_cache(tmp_path, api):
    service = make_service(tmp_path, api)
    first = service.search("Asthma")
    second = service.search("  asthma ")
    assert api.calls == 1
    assert first["trials"] == second["trials"]


def test_old_results_are_shown_with_a_notice_when_the_api_fails(tmp_path, api):
    service = make_service(tmp_path, api, cache_hours=0)
    service.search("asthma")
    api.broken = True
    result = service.search("asthma")
    assert result["trials"] and "Registry is down" in result["notice"]
    with pytest.raises(TrialsApiError):
        service.search("stroke")


def test_profile_changes_remove_old_comparisons(tmp_path, api):
    service = make_service(tmp_path, api)
    database = service.database
    profile_id = database.save_profile(load_examples()["asthma"])
    service.compare(database.get_profile(profile_id), service.search("asthma")["trials"])
    assert len(database.recent_matches()) == 4
    database.save_profile({**database.get_profile(profile_id), "age": 40})
    assert database.recent_matches() == []


def test_deleting_a_profile_deletes_its_comparisons(tmp_path, api):
    service = make_service(tmp_path, api)
    database = service.database
    profile_id = database.save_profile(load_examples()["asthma"])
    service.compare(database.get_profile(profile_id), service.search("asthma")["trials"])
    database.delete_profile(profile_id)
    assert database.get_profile(profile_id) is None
    assert database.recent_matches() == []


def test_labelled_statements_have_no_wrong_definite_answers():
    """Being too cautious is allowed. A wrong MATCH or NOT_MATCH is not."""
    assert count_errors(run_evaluation())["wrong_definite"] == 0
