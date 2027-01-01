"""Web addresses of the app. Each function reads the request, asks a service
for the answer, and chooses a template. No matching logic or SQL lives here."""

import re

from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for,
)

from src.criteria import parse_criteria
from src.matching import describe_age_limits
from src.models import MEASUREMENTS
from src.nlp import rank_by_similarity
from src.profiles import load_examples, parse_profile_form, to_form
from src.trials_api import TrialNotFoundError, TrialsApiError

pages = Blueprint("pages", __name__)

STATUSES = (
    "RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION",
    "ACTIVE_NOT_RECRUITING", "COMPLETED", "TERMINATED", "WITHDRAWN", "SUSPENDED",
)
TRIAL_ID = re.compile(r"(NCT\d{8}|DEMO\d{4})")


def _service():
    return current_app.extensions["trials"]


def _database():
    return _service().database


def _profile_or_404(profile_id):
    return _database().get_profile(profile_id) or abort(404)


def _trial_or_404(nct_id):
    if not TRIAL_ID.fullmatch(nct_id):
        abort(404)
    try:
        return _service().get_trial(nct_id)
    except TrialNotFoundError:
        abort(404)


def _read_search():
    """Validate the search box values. Returns (values, error message or None)."""
    values = {
        "condition": " ".join(request.args.get("condition", "").split()),
        "status": request.args.get("status", ""),
        "page_token": request.args.get("page_token", ""),
    }
    if not 2 <= len(values["condition"]) <= 100:
        return values, "Enter a condition of 2 to 100 characters, for example asthma."
    if values["status"] and values["status"] not in STATUSES:
        return values, "Choose a recruitment status from the list."
    if not re.fullmatch(r"[\w=+/.-]{0,300}", values["page_token"]):
        return values, "That page link is not valid. Start the search again."
    return values, None


@pages.errorhandler(TrialsApiError)
def registry_unavailable(error):
    """Shown when ClinicalTrials.gov fails and there is no saved copy."""
    if request.path.startswith("/api/"):
        return jsonify(error=str(error)), 502
    return render_template("error.html", message=str(error)), 502


@pages.get("/")
def home():
    return render_template("home.html")


# ----- profiles -----

@pages.get("/profiles")
def profiles():
    return render_template(
        "profiles.html", profiles=_database().list_profiles(), examples=load_examples())


@pages.route("/profiles/new", methods=["GET", "POST"])
@pages.route("/profiles/<int:profile_id>/edit", methods=["GET", "POST"])
def edit_profile(profile_id=None):
    saved = _profile_or_404(profile_id) if profile_id else None
    errors = []
    if request.method == "POST":
        profile, errors = parse_profile_form(request.form)
        if not errors:
            profile.id = profile_id
            new_id = _database().save_profile(profile.to_dict())
            flash(f"Saved {profile.label}. Now search for trials to compare.")
            return redirect(url_for("pages.search", profile_id=new_id))
        form = request.form
    elif saved:
        form = to_form(saved)
    else:
        example = load_examples().get(request.args.get("example"))
        form = to_form(example) if example else {}
    return render_template(
        "profile_form.html", form=form, errors=errors,
        profile_id=profile_id, measurements=MEASUREMENTS,
    ), 400 if errors else 200


@pages.post("/profiles/<int:profile_id>/delete")
def delete_profile(profile_id):
    profile = _profile_or_404(profile_id)
    _database().delete_profile(profile_id)
    flash(f"Deleted {profile['label']} and its comparisons.")
    return redirect(url_for("pages.profiles"))


# ----- trials -----

@pages.get("/search")
def search():
    values, error, page, pairs, notice = {}, None, None, [], None
    profile_id = request.args.get("profile_id", type=int)
    profile = _profile_or_404(profile_id) if profile_id else None
    if "condition" in request.args:
        values, error = _read_search()
        if not error:
            page = _service().search(**values)
            notice = page["notice"]
            if profile:
                pairs = _service().compare(profile, page["trials"])
            else:
                pairs = [{"trial": trial, "evaluation": None} for trial in page["trials"]]
    elif profile:
        values = {"condition": profile["condition"]}
    return render_template(
        "search.html", values=values, error=error, page=page, pairs=pairs, notice=notice,
        profile=profile, profiles=_database().list_profiles(), statuses=STATUSES,
        describe_age=describe_age_limits,
    ), 400 if error else 200


@pages.get("/trials/<nct_id>")
def trial_detail(nct_id):
    trial = _trial_or_404(nct_id)
    criteria = parse_criteria(trial["eligibility_criteria"])
    question = " ".join(request.args.get("q", "").split())[:200]
    texts = [
        f"{item.lead_in} {item.text}" if item.lead_in else item.text for item in criteria
    ]
    found = [
        {"section": criteria[index].section, "text": texts[index], "similarity": score}
        for index, score in rank_by_similarity(question, texts)
    ] if question else []
    return render_template(
        "trial.html", trial=trial, criteria=criteria, question=question, found=found,
        profiles=_database().list_profiles(), age=describe_age_limits(trial),
    )


@pages.get("/trials/<nct_id>/compare")
def compare(nct_id):
    trial = _trial_or_404(nct_id)
    profile = _profile_or_404(request.args.get("profile_id", type=int))
    evaluation = _service().compare(profile, [trial])[0]["evaluation"]
    return render_template(
        "compare.html", trial=trial, profile=profile, evaluation=evaluation,
        age=describe_age_limits(trial))


@pages.get("/history")
def history():
    return render_template(
        "history.html", searches=_database().recent_searches(),
        matches=_database().recent_matches())


# ----- the same information as JSON, for other programs -----

@pages.get("/api/search")
def api_search():
    values, error = _read_search()
    if error:
        return jsonify(error=error), 400
    page = _service().search(**values)
    return jsonify({key: page[key] for key in ("trials", "next_page_token", "total", "notice")})


@pages.get("/api/profiles/<int:profile_id>/matches/<nct_id>")
def api_match(profile_id, nct_id):
    profile = _profile_or_404(profile_id)
    return jsonify(_service().compare(profile, [_trial_or_404(nct_id)])[0]["evaluation"])
