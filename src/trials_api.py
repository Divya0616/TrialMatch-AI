import requests
BASE_URL = "https://clinicaltrials.gov/api/v2/studies"

def search_trials(condition, page_size=10):
    params = {
        "query.cond": condition,
        "pageSize": page_size,
        "format": "json"
    }

    response = requests.get(
        BASE_URL,
        params=params,
        timeout=20
    )

    response.raise_for_status()
    data = response.json()

    trials = []

    for study in data.get("studies", []):
        protocol = study.get("protocolSection", {})
        identification = protocol.get("identificationModule", {})
        status = protocol.get("statusModule", {})
        eligibility = protocol.get("eligibilityModule", {})
        description = protocol.get("descriptionModule", {})
        design = protocol.get("designModule", {})

        trial = {
            "nct_id": identification.get("nctId"),
            "title": identification.get("briefTitle"),
            "status": status.get("overallStatus"),
            "brief_summary": description.get("briefSummary"),
            "eligibility_criteria": eligibility.get(
                "eligibilityCriteria"
            ),
            "minimum_age": parse_age(eligibility.get("minimumAge")),
            "maximum_age": parse_age(eligibility.get("maximumAge")),
            "sex": eligibility.get("sex"),
            "study_type": design.get("studyType")
        }

        trials.append(trial)



    return trials
def parse_age(age_string):

    if not age_string:
        return None

    try:
        return int(age_string.split()[0])
    except (ValueError, IndexError):
        return None
