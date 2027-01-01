"""Age, sex, condition and ranking."""

import pytest

from src.matching import check_basic_criteria, check_condition, evaluate_trial, get_basic_match_status
from src.models import PatientProfile
from src.ranking import rank_key


def outcome(key, patient, **trial):
    return check_basic_criteria(patient, trial)[key]


@pytest.mark.parametrize("age, minimum, maximum, expected", [
    (25, 18, 65, "MATCH"), (18, 18, 65, "MATCH"), (65, 18, 65, "MATCH"),
    (17, 18, 65, "NOT_MATCH"), (66, 18, 65, "NOT_MATCH"),
    (90, 18, None, "MATCH"), (10, None, 17, "MATCH"), (17, 18, None, "NOT_MATCH"),
    (25, 0.5, 3, "NOT_MATCH"),
    (None, 18, 65, "UNKNOWN"), (25, None, None, "UNKNOWN"),
])
def test_age(age, minimum, maximum, expected):
    assert outcome("age", {"age": age}, minimum_age=minimum, maximum_age=maximum) == expected


def test_unreadable_age_limit_is_unknown_not_unlimited():
    assert outcome("age", {"age": 25}, minimum_age=18, maximum_age=None,
                   maximum_age_text="about sixty") == "UNKNOWN"


@pytest.mark.parametrize("patient_sex, trial_sex, expected", [
    ("FEMALE", "FEMALE", "MATCH"), ("Female", "FEMALE", "MATCH"), ("MALE", "ALL", "MATCH"),
    ("MALE", "FEMALE", "NOT_MATCH"), (None, "ALL", "UNKNOWN"), ("MALE", None, "UNKNOWN"),
])
def test_sex(patient_sex, trial_sex, expected):
    assert outcome("sex", {"sex": patient_sex}, sex=trial_sex) == expected


def test_basic_status():
    assert get_basic_match_status({"age": "MATCH", "sex": "MATCH"}) == "BASIC_MATCH"
    assert get_basic_match_status({"age": "MATCH", "sex": "UNKNOWN"}) == "UNKNOWN"
    assert get_basic_match_status({"age": "UNKNOWN", "sex": "NOT_MATCH"}) == "NOT_MATCH"


@pytest.mark.parametrize("studied, expected", [
    (["Asthma"], "MATCH"), (["Bronchial Asthma"], "MATCH"),
    (["Severe Asthma"], "UNKNOWN"), (["Asthma in Children"], "UNKNOWN"),
    (["COPD"], "NOT_MATCH"), (["Migraine"], "UNKNOWN"), ([], "UNKNOWN"),
])
def test_condition(asthma_profile, studied, expected):
    assert check_condition(asthma_profile, {"conditions": studied})[0] == expected


def test_trial_without_criteria_is_unknown(asthma_profile):
    evaluation = evaluate_trial(asthma_profile, {"nct_id": "NCT00000001"})
    assert {result["outcome"] for result in evaluation["results"]} == {"UNKNOWN"}


def test_ranking_puts_conflicts_last_and_open_trials_first():
    def key(status, unmet, score):
        return rank_key({"status": status, "nct_id": "x"}, {"unmet": unmet, "score": score})
    open_fit, closed_fit = key("RECRUITING", 0, 50), key("COMPLETED", 0, 90)
    assert open_fit < closed_fit < key("RECRUITING", 1, 99)
    assert key("RECRUITING", 0, 80) < open_fit


def test_recruitment_status_does_not_change_the_score(asthma_profile):
    trial = {"nct_id": "x", "conditions": ["Asthma"], "sex": "ALL", "minimum_age": 18}
    scores = {
        evaluate_trial(asthma_profile, {**trial, "status": status})["summary"]["score"]
        for status in ("RECRUITING", "TERMINATED")
    }
    assert len(scores) == 1


def test_empty_profile_never_matches_criteria():
    trial = {"nct_id": "x", "sex": "ALL", "minimum_age": 18, "conditions": ["Asthma"],
             "eligibility_criteria": "Inclusion Criteria:\n* Asthma\nExclusion Criteria:\n* COPD"}
    results = evaluate_trial(PatientProfile(), trial)["results"]
    assert {result["outcome"] for result in results} == {"UNKNOWN"}
