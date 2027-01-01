"""The matching engine: compares one patient profile with one trial.

check_basic_criteria and get_basic_match_status are the original functions.
evaluate_trial is the full pipeline: age, sex, condition, then every inclusion
and exclusion statement.

What an outcome means is the same everywhere:
  MATCH      the requirement is met (for an exclusion: the patient is NOT excluded)
  NOT_MATCH  the requirement is not met (for an exclusion: the patient IS excluded)
  UNKNOWN    the profile or the wording does not allow a firm answer
"""

from src.criteria import EXCLUSION, INCLUSION, parse_criteria
from src.models import MATCH, NOT_MATCH, UNKNOWN, CriterionResult
from src.nlp import broader_concepts, concept_ids, similarity_matrix
from src.ranking import summarise
from src.statements import evaluate_statement, look_up, resolve_term


def _as_dict(patient):
    return patient if isinstance(patient, dict) else patient.to_dict()


def check_age(patient, trial):
    """Compare age with the trial's limits. Returns (outcome, explanation)."""
    age = patient.get("age")
    minimum, maximum = trial.get("minimum_age"), trial.get("maximum_age")

    if age is None:
        return UNKNOWN, "The profile does not state an age."
    if minimum is not None and age < minimum:
        return NOT_MATCH, f"Age {age:g} is below the minimum of {minimum:g} years."
    if maximum is not None and age > maximum:
        in_years = "year" in (trial.get("maximum_age_text") or "").lower()
        if in_years and age < maximum + 1:
            return UNKNOWN, "The age is within the final year of the limit. Check with the trial team."
        return NOT_MATCH, f"Age {age:g} is above the maximum of {maximum:g} years."

    for value, name in ((minimum, "minimum"), (maximum, "maximum")):
        wording = trial.get(f"{name}_age_text")
        if value is None and wording:
            return UNKNOWN, f'The {name} age "{wording}" could not be read.'
    if minimum is None and maximum is None:
        return UNKNOWN, "The registry record does not give any age limits."

    # The registry leaves a limit out when there is none ("18 years and older").
    low = f"from {minimum:g} years" if minimum is not None else "with no minimum"
    high = f"up to {maximum:g} years" if maximum is not None else "with no maximum"
    return MATCH, f"Age {age:g} is within the limits: {low}, {high}."


def check_sex(patient, trial):
    """Compare sex with the trial's requirement. Returns (outcome, explanation)."""
    patient_sex = (patient.get("sex") or "").strip().upper()
    trial_sex = (trial.get("sex") or "").strip().upper()

    if not trial_sex:
        return UNKNOWN, "The registry record does not state which sexes can join."
    if not patient_sex:
        return UNKNOWN, "The profile does not state a sex."
    if trial_sex == "ALL":
        return MATCH, "The trial accepts all sexes."
    if patient_sex == trial_sex:
        return MATCH, f"The trial accepts {trial_sex.lower()} participants, as in the profile."
    return NOT_MATCH, (
        f"The trial accepts only {trial_sex.lower()} participants; "
        f"the profile is {patient_sex.lower()}."
    )


def check_basic_criteria(patient, trial):
    """Check age and sex. Returns e.g. {"age": "MATCH", "sex": "UNKNOWN"}."""
    return {
        "age": check_age(patient, trial)[0],
        "sex": check_sex(patient, trial)[0],
    }


def get_basic_match_status(results):
    """Combine the basic checks into NOT_MATCH, UNKNOWN or BASIC_MATCH."""
    if NOT_MATCH in results.values():
        return NOT_MATCH
    if UNKNOWN in results.values():
        return UNKNOWN
    return "BASIC_MATCH"


def check_condition(profile, trial):
    """Compare the profile's conditions with those the trial studies.

    Returns (outcome, explanation, relevance). Relevance (0 to 1) is used only
    for ranking: 1 = same condition, 0.5 = related, 0 = no link found.
    """
    studied = trial.get("conditions") or []
    if not studied:
        return UNKNOWN, "The registry record does not list the conditions studied.", 0.0
    if not profile.condition and not profile.history:
        return UNKNOWN, "The profile does not state a condition.", 0.0

    related = None
    ruled_out = []
    for name in studied:
        ids = concept_ids(name)
        # "Severe Asthma" and "Asthma in Children" are narrower than "asthma",
        # so they are only treated as related below.
        key = resolve_term(name, ignore_severity=False)
        value, evidence, _ = look_up(key, profile)
        if value is True:
            return MATCH, f'The trial studies "{name}". {evidence}', 1.0
        ruled_out.append(value is False)
        for concept_id in ids:
            concept_value, concept_evidence, _ = look_up(concept_id, profile)
            if concept_value is True or (
                concept_value is None and _is_related(concept_id, profile)
            ):
                related = related or (name, concept_evidence)
    if related:
        return UNKNOWN, (
            f'The trial studies "{related[0]}", which is related but may be more '
            f"specific. {related[1]}"
        ), 0.5
    if all(ruled_out):
        return NOT_MATCH, f"The profile rules out the studied condition ({', '.join(studied[:3])}).", 0.0
    return UNKNOWN, (
        f"The trial studies {', '.join(studied[:3])}. The profile does not mention this."
    ), 0.0


def _is_related(concept_id, profile):
    """True when a profile condition and a concept share a broader term."""
    for term in [profile.condition, *profile.history]:
        key = resolve_term(term) if term else "text:"
        if not key.startswith("text:") and broader_concepts(key) & broader_concepts(concept_id):
            return True
    return False


def profile_facts(profile):
    """Describe the profile as short sentences, used for similarity search."""
    facts = []
    if profile.condition:
        facts.append(f"Diagnosis of {profile.condition}")
    facts += [f"History of {item}" for item in profile.history]
    facts += [f"No {item}" for item in profile.absent_conditions]
    facts += [f"Takes {item}" for item in profile.medications]
    facts += [f"Does not take {item}" for item in profile.absent_medications]
    if profile.smoking:
        facts.append(f"{profile.smoking.capitalize()} smoker")
    return facts


def check_statement(criterion, profile):
    """Evaluate one inclusion or exclusion statement."""
    if criterion.section not in (INCLUSION, EXCLUSION):
        return CriterionResult(
            "other", criterion.text, UNKNOWN,
            "The trial text does not say whether this is an inclusion or exclusion rule.",
        )
    is_exclusion = criterion.section == EXCLUSION
    truth, explanation = evaluate_statement(criterion.text, profile, is_exclusion)
    if truth is None:
        outcome = UNKNOWN
    elif criterion.caution:
        outcome = UNKNOWN
        explanation += f" This is not decisive because {criterion.caution}."
    elif is_exclusion:
        outcome = NOT_MATCH if truth else MATCH
        explanation += " This exclusion applies." if truth else " This exclusion does not apply."
    else:
        outcome = MATCH if truth else NOT_MATCH
    text = f"{criterion.lead_in} {criterion.text}" if criterion.lead_in else criterion.text
    return CriterionResult(criterion.section, text, outcome, explanation)


def evaluate_trial(profile, trial):
    """Run every check for one profile and one trial.

    Returns {"nct_id", "results": [CriterionResult as dict], "summary": {...}}.
    """
    patient = _as_dict(profile)
    age_outcome, age_reason = check_age(patient, trial)
    sex_outcome, sex_reason = check_sex(patient, trial)
    condition_outcome, condition_reason, relevance = check_condition(profile, trial)

    results = [
        CriterionResult("age", describe_age_limits(trial), age_outcome, age_reason),
        CriterionResult("sex", f"Sex: {trial.get('sex') or 'not stated'}", sex_outcome, sex_reason),
        CriterionResult(
            "condition", f"Studies: {', '.join(trial.get('conditions') or ['not stated'])}",
            condition_outcome, condition_reason,
        ),
    ]
    statements = [
        check_statement(criterion, profile)
        for criterion in parse_criteria(trial.get("eligibility_criteria"))
    ]
    if not statements:
        statements = [CriterionResult(
            "other", "Detailed eligibility criteria", UNKNOWN,
            "The registry record does not contain readable eligibility criteria.",
        )]
    _add_related_facts(statements, profile)
    results += statements

    return {
        "nct_id": trial.get("nct_id"),
        "results": [result.to_dict() for result in results],
        "summary": summarise(results, relevance),
    }


def _add_related_facts(statements, profile, minimum=0.15):
    """Attach the closest profile fact to each UNKNOWN statement as a hint."""
    unknown = [item for item in statements if item.outcome == UNKNOWN]
    facts = profile_facts(profile)
    for item, scores in zip(unknown, similarity_matrix([u.text for u in unknown], facts)):
        if scores and max(scores) >= minimum:
            best = scores.index(max(scores))
            item.related_fact = facts[best]
            item.similarity = round(scores[best], 2)


def describe_age_limits(trial):
    """Return the age limits as readable text, in the registry's own words."""
    low, high = trial.get("minimum_age_text"), trial.get("maximum_age_text")
    if low and high:
        return f"Age: {low} to {high}"
    if low:
        return f"Age: {low} and older"
    if high:
        return f"Age: up to {high}"
    return "Age: no limits given"
