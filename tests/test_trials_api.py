"""API integration: normal answers, missing fields and failures."""

import pytest
import requests

from src import trials_api
from src.trials_api import TrialNotFoundError, TrialsApiError, parse_age, parse_study

STUDY = {"protocolSection": {
    "identificationModule": {"nctId": "NCT00000001", "briefTitle": "A study"},
    "statusModule": {"overallStatus": "RECRUITING"},
    "eligibilityModule": {"minimumAge": "18 Years", "sex": "ALL", "eligibilityCriteria": "x"},
    "designModule": {"studyType": "INTERVENTIONAL"},
    "conditionsModule": {"conditions": ["Asthma"]},
}}


class FakeResponse:
    def __init__(self, data=None, status_code=200):
        self.data, self.status_code = data, status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        if self.data is None:
            raise ValueError("not JSON")
        return self.data


@pytest.fixture
def fake_api(monkeypatch):
    """Replace the network call and remember what was asked."""
    calls = []

    def install(answer):
        def get(url, params, timeout):
            calls.append((url, params))
            if isinstance(answer, Exception):
                raise answer
            return answer
        monkeypatch.setattr(trials_api._session, "get", get)
        return calls
    return install


@pytest.mark.parametrize("text, expected", [
    ("18 Years", 18), ("1 Year", 1), ("6 Months", 0.5), ("18 Months", 1.5), ("24 Months", 2),
    (None, None), ("", None), ("N/A", None), ("eighteen years", None), ("18", None),
])
def test_parse_age_converts_units_to_years(text, expected):
    assert parse_age(text) == expected


def test_search_returns_trials_and_page_information(fake_api):
    calls = fake_api(FakeResponse({"studies": [STUDY], "nextPageToken": "abc", "totalCount": 7}))
    page = trials_api.search_trials_page("asthma", 5, page_token="xyz", status="RECRUITING")
    assert page["trials"][0]["nct_id"] == "NCT00000001"
    assert (page["next_page_token"], page["total"]) == ("abc", 7)
    params = calls[0][1]
    assert params["query.cond"] == "asthma"
    assert params["pageToken"] == "xyz"
    assert params["filter.overallStatus"] == "RECRUITING"


def test_original_search_function_still_returns_a_list(fake_api):
    fake_api(FakeResponse({"studies": [STUDY]}))
    assert trials_api.search_trials("asthma", page_size=3)[0]["minimum_age"] == 18


@pytest.mark.parametrize("study", [{}, {"protocolSection": None}, {"protocolSection": {"designModule": None}}])
def test_missing_fields_do_not_crash(study):
    trial = parse_study(study)
    assert trial["nct_id"] is None
    assert trial["minimum_age"] is None
    assert trial["conditions"] == []


@pytest.mark.parametrize("failure", [
    requests.Timeout(), requests.ConnectionError(), FakeResponse({}, 500),
    FakeResponse(None), FakeResponse(["unexpected"]),
])
def test_every_failure_becomes_one_error_type(fake_api, failure):
    fake_api(failure)
    with pytest.raises(TrialsApiError):
        trials_api.search_trials_page("asthma")


def test_unknown_trial_has_its_own_error(fake_api):
    fake_api(FakeResponse({}, 404))
    with pytest.raises(TrialNotFoundError):
        trials_api.get_trial("NCT99999999")
