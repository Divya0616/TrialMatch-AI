"""Splitting eligibility text, and deciding single statements."""

import pytest

from src.criteria import Criterion, parse_criteria
from src.matching import check_statement
from src.models import PatientProfile

TEXT = """Key Inclusion Criteria:

* Age \\>= 18 years
* Diagnosis of asthma. Must have FEV1 \\>= 50% predicted
* At least one of the following:
  * Obesity
  * Hypertension

Exclusion Criteria for Cohort B:

1. Pregnancy

EXCLUSION CRITERIA:
- COPD
- History of cancer. Patients cured for 5 years are eligible
"""


def test_sections_bullets_and_sentences():
    found = [(c.section, c.text) for c in parse_criteria(TEXT)]
    assert found == [
        ("inclusion", "Age >= 18 years"),
        ("inclusion", "Diagnosis of asthma"),
        ("inclusion", "Must have FEV1 >= 50% predicted"),
        ("inclusion", "Obesity"),
        ("inclusion", "Hypertension"),
        ("exclusion", "Pregnancy"),
        ("exclusion", "COPD"),
        ("exclusion", "History of cancer. Patients cured for 5 years are eligible"),
    ]


def test_alternatives_and_groups_are_marked():
    cautions = {c.text: c.caution for c in parse_criteria(TEXT)}
    assert "alternatives" in cautions["Obesity"]
    assert "one group" in cautions["Pregnancy"]
    assert cautions["COPD"] is None


@pytest.mark.parametrize("text", [None, "", "  \n "])
def test_empty_text(text):
    assert parse_criteria(text) == []


def test_text_without_headings_is_not_guessed(asthma_profile):
    criterion = parse_criteria("* Asthma")[0]
    assert criterion.section == "other"
    assert check_statement(criterion, asthma_profile).outcome == "UNKNOWN"


def test_one_failed_alternative_does_not_rule_a_trial_out(asthma_profile):
    asthma_profile.absent_conditions.append("obesity")
    obesity = next(c for c in parse_criteria(TEXT) if c.text == "Obesity")
    assert check_statement(obesity, asthma_profile).outcome == "UNKNOWN"


def decide(profile, section, text):
    return check_statement(Criterion(section, text), profile).outcome


@pytest.mark.parametrize("text, expected", [
    ("Diagnosis of asthma", "MATCH"),
    ("Age 18 to 65 years", "MATCH"),
    ("Aged ≥ 40 years", "NOT_MATCH"),
    ("No history of COPD", "MATCH"),
    ("No history of asthma", "NOT_MATCH"),
    ("COPD", "NOT_MATCH"),
    ("FEV1 ≥ 60% of predicted", "MATCH"),
    ("FEV1 ≥ 80% predicted", "NOT_MATCH"),
    ("Severe asthma needing hospital care", "UNKNOWN"),
    ("HbA1c ≥ 7%", "UNKNOWN"),
    ("FEV1/FVC < 0.7", "UNKNOWN"),
    ("Able to give informed consent", "UNKNOWN"),
    ("Patients with COPD must be on stable treatment", "UNKNOWN"),
    ("Asthma diagnosed before age 30", "UNKNOWN"),
    # Found by reading results for real trials:
    ("Only one smoker living in the same household", "UNKNOWN"),
    ("Child without smoking habit", "UNKNOWN"),
    ("At least one COPD associated autoantibody", "UNKNOWN"),
    ("Within the age ranges: 19-35 and above 65 years old", "UNKNOWN"),
    ("Part A: FEV1 below 60% predicted", "UNKNOWN"),
    ("FEV1 of 75% to 90% of predicted for those aged 6 to 11", "UNKNOWN"),
])
def test_inclusion(asthma_profile, text, expected):
    assert decide(asthma_profile, "inclusion", text) == expected


@pytest.mark.parametrize("text, expected", [
    ("COPD", "MATCH"),
    ("COPD or cancer", "MATCH"),
    ("COPD or stroke", "UNKNOWN"),
    ("COPD or other serious illness", "UNKNOWN"),
    ("Asthma", "NOT_MATCH"),
    ("Asthma or stroke", "NOT_MATCH"),
    ("Hay fever", "NOT_MATCH"),                         # a synonym in the profile
    ("Current smoker", "MATCH"),
    ("Pregnant or breastfeeding women", "MATCH"),
    ("Family history of cancer", "UNKNOWN"),
    ("Cancer, except basal cell carcinoma", "UNKNOWN"),
    ("Biologics within the past 6 months", "UNKNOWN"),  # only current use is known
    ("Stroke", "UNKNOWN"),
    ("Age <= 18 and > 80 years", "MATCH"),
    ("Age <= 40 and > 80 years", "NOT_MATCH"),
    ("Test results suggestive of COPD", "UNKNOWN"),
])
def test_exclusion(asthma_profile, text, expected):
    assert decide(asthma_profile, "exclusion", text) == expected


def test_broad_and_specific_conditions():
    specific = PatientProfile(condition="Type 2 diabetes")
    broad = PatientProfile(condition="Diabetes")
    assert decide(specific, "inclusion", "Diabetes mellitus") == "MATCH"
    assert decide(broad, "inclusion", "Type 2 diabetes") == "UNKNOWN"


def test_pregnancy_rules():
    pregnant = PatientProfile(sex="FEMALE", pregnant=True)
    man = PatientProfile(sex="MALE")
    rule = "Pregnant, breastfeeding, or unwilling to use contraception"
    assert decide(pregnant, "exclusion", rule) == "NOT_MATCH"
    assert decide(man, "exclusion", "Pregnant or planning to become pregnant") == "MATCH"


def test_condition_outside_the_vocabulary_is_still_found():
    profile = PatientProfile(condition="Fabry disease")
    assert decide(profile, "inclusion", "Confirmed diagnosis of Fabry disease") == "MATCH"


def test_family_history_in_a_profile_is_not_a_diagnosis():
    profile = PatientProfile(history=["family history of cancer"])
    assert decide(profile, "exclusion", "Cancer") == "UNKNOWN"
