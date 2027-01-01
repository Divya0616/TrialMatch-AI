"""Talks to the ClinicalTrials.gov API v2 and returns tidy trial dictionaries.

Nothing else in the project knows what the raw API response looks like. If the
API changes, this is the only file that should need editing.
"""

import re

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://clinicaltrials.gov/api/v2/studies"
TIMEOUT_SECONDS = 20
MAX_PAGE_SIZE = 100

# Only ask for what we use. Full records include results tables and are large.
FIELDS = ",".join([
    "NCTId", "BriefTitle", "OverallStatus", "BriefSummary",
    "EligibilityCriteria", "MinimumAge", "MaximumAge", "Sex",
    "HealthyVolunteers", "StudyType", "Phase", "Condition", "Keyword",
    "LeadSponsorName", "LastUpdatePostDate",
])

UNITS_PER_YEAR = {
    "year": 1, "month": 12, "week": 52.18, "day": 365.25,
    "hour": 8766, "minute": 525960,
}


class TrialsApiError(Exception):
    """The trial registry could not be reached or gave an unusable answer."""


class TrialNotFoundError(TrialsApiError):
    """The requested NCT ID does not exist."""


def _create_session():
    """Create a connection that retries brief failures such as 'busy' (429)."""
    retry = Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


_session = _create_session()


def _get_json(url, params):
    """Send one GET request and turn every kind of failure into TrialsApiError."""
    try:
        response = _session.get(url, params=params, timeout=TIMEOUT_SECONDS)
        if response.status_code == 404:
            raise TrialNotFoundError("That trial was not found on ClinicalTrials.gov.")
        response.raise_for_status()
        data = response.json()
    except requests.Timeout as error:
        raise TrialsApiError("ClinicalTrials.gov took too long to respond.") from error
    except requests.ConnectionError as error:
        raise TrialsApiError(
            "Could not connect to ClinicalTrials.gov. Check your internet connection."
        ) from error
    except requests.HTTPError as error:
        raise TrialsApiError(
            f"ClinicalTrials.gov returned an error (HTTP {error.response.status_code})."
        ) from error
    except (requests.RequestException, ValueError) as error:
        raise TrialsApiError("ClinicalTrials.gov sent an unreadable response.") from error
    if not isinstance(data, dict):
        raise TrialsApiError("ClinicalTrials.gov sent an unreadable response.")
    return data


def parse_age(age_string):
    """Convert a registry age such as "18 Years" or "6 Months" into years.

    Returns an int for whole years, a float for smaller units, and None when
    the text is missing or is not understood.
    """
    if not age_string:
        return None
    match = re.fullmatch(r"\s*(\d+)\s+([a-z]+?)s?\s*", age_string, re.IGNORECASE)
    if not match or match.group(2).lower() not in UNITS_PER_YEAR:
        return None
    years = int(match.group(1)) / UNITS_PER_YEAR[match.group(2).lower()]
    return int(years) if years == int(years) else round(years, 3)


def parse_study(study):
    """Turn one raw API record into the flat dictionary used by the app.

    Missing fields become None (or an empty list), never an exception.
    """
    protocol = study.get("protocolSection") or {}

    def module(name):
        return protocol.get(name) or {}

    identification = module("identificationModule")
    status = module("statusModule")
    eligibility = module("eligibilityModule")
    description = module("descriptionModule")
    design = module("designModule")
    conditions = module("conditionsModule")
    sponsor = module("sponsorCollaboratorsModule").get("leadSponsor") or {}

    return {
        "nct_id": identification.get("nctId"),
        "title": identification.get("briefTitle"),
        "status": status.get("overallStatus"),
        "brief_summary": description.get("briefSummary"),
        "eligibility_criteria": eligibility.get("eligibilityCriteria"),
        "minimum_age": parse_age(eligibility.get("minimumAge")),
        "maximum_age": parse_age(eligibility.get("maximumAge")),
        # The original wording is kept so that "no limit" (no text) can be told
        # apart from "a limit we could not read" (text, but no number).
        "minimum_age_text": eligibility.get("minimumAge"),
        "maximum_age_text": eligibility.get("maximumAge"),
        "sex": eligibility.get("sex"),
        "healthy_volunteers": eligibility.get("healthyVolunteers"),
        "study_type": design.get("studyType"),
        "phases": design.get("phases") or [],
        "conditions": conditions.get("conditions") or [],
        "keywords": conditions.get("keywords") or [],
        "sponsor": sponsor.get("name"),
        "last_updated": (status.get("lastUpdatePostDateStruct") or {}).get("date"),
    }


def search_trials_page(condition, page_size=10, page_token=None, status=None):
    """Fetch one page of trials for a condition.

    Returns {"trials": [...], "next_page_token": str or None, "total": int or None}.
    """
    params = {
        "query.cond": condition,
        "pageSize": max(1, min(page_size, MAX_PAGE_SIZE)),
        "format": "json",
        "countTotal": "true",
        "fields": FIELDS,
    }
    if page_token:
        params["pageToken"] = page_token
    if status:
        params["filter.overallStatus"] = status

    data = _get_json(BASE_URL, params)
    return {
        "trials": [parse_study(study) for study in data.get("studies") or []],
        "next_page_token": data.get("nextPageToken"),
        "total": data.get("totalCount"),
    }


def search_trials(condition, page_size=10):
    """Return a plain list of trials (the original function, still supported)."""
    return search_trials_page(condition, page_size)["trials"]


def get_trial(nct_id):
    """Fetch one trial by its NCT ID."""
    return parse_study(
        _get_json(f"{BASE_URL}/{nct_id}", {"format": "json", "fields": FIELDS})
    )
