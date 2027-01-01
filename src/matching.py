def check_basic_criteria(patient, trial):

    results = {}

    # 1. Check age
    age = patient.get("age")
    min_age = trial.get("minimum_age")
    max_age = trial.get("maximum_age")

    if age is None:
        results["age"] = "UNKNOWN"
    elif min_age is None or max_age is None:
        results["age"] = "UNKNOWN"
    else:
        if min_age <= age <= max_age:
            results["age"] = "MATCH"
        else:
            results["age"] = "NOT_MATCH"

    # 2. Check sex
    patient_sex = patient.get("sex")
    trial_sex = trial.get("sex")

    if patient_sex is None or trial_sex is None:
        results["sex"] = "UNKNOWN"
    elif trial_sex == "ALL" or patient_sex == trial_sex:
        results["sex"] = "MATCH"
    else:
        results["sex"] = "NOT_MATCH"

    return results

def get_basic_match_status(results):

    if "NOT_MATCH" in results.values():
        return "NOT_MATCH"

    if "UNKNOWN" in results.values():
        return "UNKNOWN"

    return "BASIC_MATCH"
