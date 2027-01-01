
from src.trials_api import search_trials
from src.matching import (
    check_basic_criteria,
    get_basic_match_status
)

patient = {
    "age": 25,
    "sex": "FEMALE",
    "condition": "Asthma"
}

trials = search_trials("asthma", page_size=3)

for trial in trials:

    result = check_basic_criteria(patient, trial)
    overall = get_basic_match_status(result)

    print("\nTrial:", trial["nct_id"])
    print("Individual checks:", result)
    print("Overall:", overall)
    print("-" * 50)
