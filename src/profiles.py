"""Checks profile form input and turns it into a PatientProfile."""

import json
import math
import re
from pathlib import Path

from src.models import MEASUREMENTS, PatientProfile
from src.nlp import broader_concepts
from src.statements import resolve_term

EXAMPLES_FILE = Path(__file__).parent / "data" / "example_profiles.json"
LIST_FIELDS = ("history", "absent_conditions", "medications", "absent_medications")
MAX_ITEMS = 30
MAX_TEXT = 80


def load_examples():
    """Return the bundled fictional profiles, keyed by a short name."""
    with open(EXAMPLES_FILE, encoding="utf-8") as file:
        return json.load(file)


def _read_number(text, name, lowest, highest, errors):
    text = (text or "").strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        number = math.nan
    if not lowest <= number <= highest:  # also False for "nan"
        errors.append(f"{name} must be a number from {lowest} to {highest}.")
        return None
    return int(number) if number == int(number) else number


def _read_list(text, name, errors):
    items = [" ".join(part.split()) for part in re.split(r"[,;\n]", text or "")]
    items = list(dict.fromkeys(item for item in items if item))
    if len(items) > MAX_ITEMS or any(len(item) > MAX_TEXT for item in items):
        errors.append(f"{name}: use at most {MAX_ITEMS} entries of up to {MAX_TEXT} characters.")
        return []
    return items


def _read_choice(text, name, allowed, errors):
    text = (text or "").strip().upper()
    if text and text not in allowed:
        errors.append(f"{name} has a value that is not allowed.")
        return None
    return text or None


def _find_contradictions(profile):
    """Spot entries that are listed as both present and ruled out."""
    pairs = (
        ([profile.condition, *profile.history], profile.absent_conditions),
        (profile.medications, profile.absent_medications),
    )
    for present, absent in pairs:
        absent_keys = {resolve_term(item): item for item in absent}
        for item in filter(None, present):
            key = resolve_term(item)
            broader = {key} if key.startswith("text:") else broader_concepts(key)
            for clash in broader & absent_keys.keys():
                yield (
                    f'"{item}" is listed as present, but "{absent_keys[clash]}" '
                    "is listed as ruled out."
                )


def parse_profile_form(form):
    """Validate form fields. Returns (PatientProfile, list of error messages)."""
    errors = []
    yes_no = {"YES": True, "NO": False, None: None}
    age = _read_number(form.get("age"), "Age", 0, 120, errors)
    if age is not None and age >= 2 and age != int(age):
        errors.append("Age must be a whole number from age 2. Decimals are only for babies.")

    label = " ".join((form.get("label") or "").split())
    condition = " ".join((form.get("condition") or "").split())
    if not label or len(label) > MAX_TEXT:
        errors.append(f"Profile name is required (up to {MAX_TEXT} characters).")
    if not condition or len(condition) > MAX_TEXT:
        errors.append(f"Main condition is required (up to {MAX_TEXT} characters).")

    profile = PatientProfile(
        label=label,
        age=age,
        sex=_read_choice(form.get("sex"), "Sex", ("FEMALE", "MALE"), errors),
        condition=condition,
        smoking=_read_choice(
            form.get("smoking"), "Smoking", ("CURRENT", "FORMER", "NEVER"), errors),
        pregnant=yes_no[_read_choice(form.get("pregnant"), "Pregnant", ("YES", "NO"), errors)],
        breastfeeding=yes_no[
            _read_choice(form.get("breastfeeding"), "Breastfeeding", ("YES", "NO"), errors)],
        **{
            name: _read_list(form.get(name), name.replace("_", " ").capitalize(), errors)
            for name in LIST_FIELDS
        },
    )
    for key, (name, _unit, lowest, highest) in MEASUREMENTS.items():
        value = _read_number(form.get(key), name, lowest, highest, errors)
        if value is not None:
            profile.measurements[key] = value

    if profile.sex == "MALE" and (profile.pregnant or profile.breastfeeding):
        errors.append("A male profile cannot be marked as pregnant or breastfeeding.")
    errors.extend(_find_contradictions(profile))
    return profile, errors


def to_form(profile):
    """Turn a saved profile back into text values for the form."""
    data = dict(profile)
    form = {name: ", ".join(data.get(name) or []) for name in LIST_FIELDS}
    for name in ("label", "age", "sex", "condition", "smoking"):
        form[name] = "" if data.get(name) is None else data[name]
    for name in ("pregnant", "breastfeeding"):
        form[name] = {True: "YES", False: "NO"}.get(data.get(name), "")
    return {**form, **(data.get("measurements") or {})}
