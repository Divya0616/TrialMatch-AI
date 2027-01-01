"""Decides whether one eligibility statement is true for one patient profile.

How it works, using "Type 2 diabetes and HbA1c >= 7%" as the example:

1. Find the facts the statement talks about:  [type 2 diabetes] and [HbA1c >= 7].
2. Look each fact up in the profile:           True, False or None (not stated).
3. See what wording is left over:              "and" - nothing important.
4. Combine the facts:                          both True -> the statement is True.

The leftover check is the safety net. In "severe asthma needing hospital care",
the word "asthma" alone does not settle the statement, so a patient with asthma
gets None (unknown) instead of a wrong "True".
"""

import re
from dataclasses import dataclass

from src.models import MEASUREMENTS
from src.nlp import (
    broader_concepts, concept_ids, concept_label, find_concepts, load_concepts,
    normalise_text,
)


@dataclass
class Fact:
    """Something a statement asks about, and what the profile says about it."""

    kind: str            # condition, medication, age, sex, measurement, smoking, pregnancy
    start: int
    end: int
    value: bool | None   # True, False or None (the profile does not say)
    evidence: str        # one readable sentence
    from_history: bool = False


# --------------------------------------------------------------------------
# 1. What the profile says about a condition or medication
# --------------------------------------------------------------------------

_SEVERITY_WORDS = set(
    "mild moderate severe chronic acute persistent intermittent controlled uncontrolled "
    "stable well poorly adult onset".split()
)
_HARMLESS_TERM_WORDS = set(
    "a an the of with and history past previous diagnosed daily oral therapy treatment "
    "tablets mg".split()
)


def resolve_term(term, ignore_severity=True):
    """Link a profile entry such as "severe asthma" to a known concept ID.

    Entries that say more than the concept ("family history of asthma") are not
    linked. They are kept as plain text in the form "text:<entry>". With
    ignore_severity=False, "severe asthma" is not treated as plain asthma either.
    """
    text = normalise_text(term)
    found = find_concepts(text)
    rest = text
    for mention in reversed(found):
        rest = rest[:mention.start] + " " + rest[mention.end:]
    extra_words = set(re.findall(r"[a-z]+", rest.lower())) - _HARMLESS_TERM_WORDS
    if ignore_severity:
        extra_words -= _SEVERITY_WORDS
    unique = {mention.concept_id for mention in found}
    if len(unique) == 1 and not extra_words:
        return unique.pop()
    return f"text:{text.lower()}"


def _broader(key):
    return {key} if key.startswith("text:") else broader_concepts(key)


def _label(key):
    return key.removeprefix("text:") if key.startswith("text:") else concept_label(key)


def look_up(key, profile):
    """Return (True/False/None, evidence, from_history) for a concept."""
    current = [profile.condition] if profile.condition else []
    for term in [*current, *profile.medications, *profile.history]:
        term_key = resolve_term(term)
        if key in _broader(term_key):
            detail = "" if term_key == key else f", which is a type of {_label(key)}"
            return True, f"The profile lists {term}{detail}.", term in profile.history

    for term in [*profile.absent_conditions, *profile.absent_medications]:
        if resolve_term(term) in _broader(key):
            return False, f"The profile confirms no {term}.", False

    for term in [*current, *profile.medications, *profile.history]:
        term_key = resolve_term(term)
        if term_key != key and term_key in _broader(key):
            return None, (
                f"The profile lists {term}, but not whether it is {_label(key)}."
            ), False
    return None, f"The profile does not mention {_label(key)}.", False


# --------------------------------------------------------------------------
# 2. Finding numeric requirements: age, BMI, HbA1c, ...
# --------------------------------------------------------------------------

_N = r"(\d+(?:\.\d+)?)"
_UNIT = (
    r"\s*(?:%|percent|kg\s*/\s*m\s*(?:\^?2|²|\(2\))|mm\s?hg|"
    r"ml\s*/\s*min(?:\s*/\s*1\.73\s*m\s*(?:\^?2|²))?|years?|yrs?|months?)?\s*"
)
_LOWER = (
    r"greater than or equal to|equal to or greater than|no less than|not less than|"
    r"at least|>="
)
_UPPER = (
    r"less than or equal to|equal to or less than|no more than|not more than|"
    r"no greater than|not greater than|at most|up to|<="
)
_ABOVE = r"greater than|more than|older than|above|over|>"
_BELOW = r"less than|younger than|below|under|<"
_COMPARE = rf"({_LOWER}|{_UPPER}|{_ABOVE}|{_BELOW})\s*"

_OR_MORE = re.compile(
    rf"{_N}{_UNIT}(?:of age|old)?\s*(?:or|and)\s*(older|above|over|greater|higher|more|up|"
    rf"younger|below|under|lower|less)\b", re.I)
_COMPARISON = re.compile(
    rf"{_COMPARE}{_N}{_UNIT}(?:(?:,\s*)?(?:and|but)\s*{_COMPARE}{_N}{_UNIT})?", re.I)
_RANGE = re.compile(
    rf"(?:between\s*|from\s*)?{_N}{_UNIT}(?:-|to|through)\s*{_N}{_UNIT}"
    rf"|between\s*{_N}{_UNIT}and\s*{_N}{_UNIT}", re.I)
_SCORE_LIST = re.compile(r"([0-5])(?:\s*,\s*[0-5])*(?:,?\s*(?:or|and)\s*([0-5]))?(?![\d.])", re.I)


def _operator(words):
    words = words.lower()
    for symbol, options in ((">=", _LOWER), ("<=", _UPPER), (">", _ABOVE), ("<", _BELOW)):
        if words in options.split("|"):
            return symbol
    raise ValueError(words)


def _read_limits(text, position, is_score=False):
    """Read a limit starting exactly at a position.

    Returns ([(operator, number), ...], end position) or None.
    """
    match = _OR_MORE.match(text, position)
    if match:
        upward = match.group(2).lower() in "older above over greater higher more up".split()
        return [(">=" if upward else "<=", float(match.group(1)))], match.end()
    match = _COMPARISON.match(text, position)
    if match:
        limits = [(_operator(match.group(1)), float(match.group(2)))]
        if match.group(3):
            limits.append((_operator(match.group(3)), float(match.group(4))))
        return limits, match.end()
    match = _RANGE.match(text, position)
    if match:
        low, high = [float(group) for group in match.groups() if group is not None]
        return [(">=", low), ("<=", high)], match.end()
    match = _SCORE_LIST.match(text, position) if is_score else None
    if match:
        low = float(match.group(1))
        high = float(match.group(2) or match.group(1))
        return [(">=", low), ("<=", high)], match.end()
    return None


def _satisfies(value, limits):
    checks = {
        ">=": lambda limit: value >= limit, "<=": lambda limit: value <= limit,
        ">": lambda limit: value > limit, "<": lambda limit: value < limit,
    }
    results = [checks[operator](limit) for operator, limit in limits]
    lows = [limit for operator, limit in limits if operator in (">", ">=")]
    highs = [limit for operator, limit in limits if operator in ("<", "<=")]
    if lows and highs and min(lows) > max(highs):
        return any(results)  # "under 18 and over 80" means either one
    return all(results)


def _spaced(unit):
    """Put a space before a unit, except before a percent sign."""
    return f" {unit}" if unit and not unit.startswith("%") else unit


_SYMBOLS = {">=": "at least", "<=": "at most", ">": "above", "<": "below"}


def _describe(limits, unit=""):
    unit = _spaced(unit)
    return " and ".join(f"{_SYMBOLS[op]} {number:g}{unit}" for op, number in limits)


def _verdict(result, limits, unit):
    return f"This {'meets' if result else 'does not meet'} the limit: {_describe(limits, unit)}."


_MEASUREMENT_NAMES = {
    "bmi": r"body mass index|\bbmi\b",
    "ecog": r"eastern cooperative oncology group|\becog\b",
    "hba1c": r"\bhba1c\b|(?:glycated |glycosylated )?ha?emoglobin a1c|\ba1c\b",
    "egfr": r"estimated glomerular filtration rate|\begfr\b",
    "fev1": r"forced expiratory volume in (?:1|one) second|\bfev1\b(?!\s*/)",
    "systolic_bp": r"systolic blood pressure|\bsbp\b",
    "diastolic_bp": r"diastolic blood pressure|\bdbp\b",
}
# Words that may stand between a measurement's name and its limit.
_FILLER = re.compile(
    r"(?:\s*(?:\([^)<>=\d]*(?:fev1|hba1c)?[^)<>=\d]*\)|[,:=]|performance|status|score|scale|ps|levels?|"
    r"values?|of|is|was|range|ranging|%\s*predicted|percent predicted|predicted)(?=[\s<>=:,\d(]|$))*\s*",
    re.I)


def _find_measurements(text, profile):
    facts = []
    for key, names in _MEASUREMENT_NAMES.items():
        label, unit, lowest, highest = MEASUREMENTS[key]
        for name in re.finditer(names, text, re.I):
            start = _FILLER.match(text, name.end()).end()
            parsed = _read_limits(text, start, is_score=key == "ecog")
            if parsed is None:
                continue
            limits, end = parsed
            following = text[end:end + 12].lower()
            # A number outside the normal scale means another unit (mmol/mol, litres).
            if any(not lowest <= number <= highest for _, number in limits):
                continue
            if "mmol" in following:
                continue
            if key == "fev1":
                if "%" not in text[name.start():end] and "percent" not in text[name.start():end].lower():
                    continue
                predicted = re.match(r"\s*(?:of\s+)?(?:the\s+)?predicted(?:\s+(?:normal|values?)\b)*", text[end:], re.I)
                end += predicted.end() if predicted else 0
            value = profile.measurements.get(key)
            requirement = f"{label} {_describe(limits, unit)}"
            if value is None:
                evidence = f"The profile has no {label} value (the statement refers to {requirement})."
                facts.append(Fact("measurement", name.start(), end, None, evidence))
            else:
                result = _satisfies(value, limits)
                evidence = f"{label} is {value:g}{_spaced(unit)}. {_verdict(result, limits, unit)}"
                facts.append(Fact("measurement", name.start(), end, result, evidence))
    return facts


_AGE_WORD = re.compile(r"\bage[ds]?\b(?:\s+(?:of|is|range|must be|between|from))*\s*:?\s*", re.I)
_OF_AGE = re.compile(r"\s*(?:of age|old|in age)\b", re.I)
# In these sentences an age is the time of an event, not the patient's age now.
_AGE_OF_EVENT = re.compile(
    r"\b(onset|diagnosed|began|since|start\w*)\b.*\bage|\b(before|at|after|until|by) (the )?age\b", re.I)
_ANOTHER_AGE_BEFORE = re.compile(r"\d\s*(?:years?|yrs?)?\s*(?:and|or|,)\s*$", re.I)
_ANOTHER_AGE_AFTER = re.compile(rf"\s*(?:and|or|,)\s*(?:between\s*|{_COMPARE})?\d+\s*(?:-|to|years?|yrs?|$)", re.I)
_PEOPLE = (
    r"(?:(?:patients?|participants?|subjects?|individuals?|adults?|persons?|people|males?|"
    r"females?|men|women|who|are|is|must|be|and|or|the|with|an?|age[ds]?|:|\(|,)\s*)*"
)


def _find_age(text, profile):
    """Find one requirement on the patient's current age."""
    if _AGE_OF_EVENT.search(text):
        return []
    found = None

    for word in _AGE_WORD.finditer(text):                 # "aged 18 to 65 years"
        # Step back when "between" was consumed: the range pattern needs it.
        position = word.end()
        between = text.lower().rfind("between", word.start(), word.end())
        parsed = _read_limits(text, between if between != -1 else position)
        if parsed:
            found = (word.start(), *parsed)
            break
    if not found:                                          # "18 years or older"
        for number in re.finditer(rf"between\s*{_N}|{_COMPARE}{_N}|(?<![\d.]){_N}", text, re.I):
            parsed = _read_limits(text, number.start())
            if not parsed:
                continue
            limits, end = parsed
            piece = text[number.start():end].lower()
            says_age = (
                _OF_AGE.match(text, end) or re.search(r"of age|old|younger", piece)
                # "Patients < 18 years" with nothing else in the sentence
                or (re.search(r"years?|yrs?", piece)
                    and re.fullmatch(_PEOPLE, text[:number.start()], re.I)
                    and not text[end:].strip(" .)"))
            )
            if says_age:
                found = (number.start(), limits, end)
                break
    if found:
        start, limits, end = found
        if "month" in text[start:end].lower():
            limits = [(operator, number / 12) for operator, number in limits]
        suffix = _OF_AGE.match(text, end)
        end = suffix.end() if suffix else end
    else:                                                  # "Adults with asthma"
        adult = re.search(r"\badults?\b", text, re.I)
        if not adult:
            return []
        start, end, limits = adult.start(), adult.end(), [(">=", 18.0)]

    if profile.age is None:
        return [Fact("age", start, end, None, "The profile does not state an age.")]
    if _ANOTHER_AGE_BEFORE.search(text[:start]) or _ANOTHER_AGE_AFTER.match(text[end:]):
        return [Fact("age", start, end, None, "The statement gives more than one age range.")]
    result = _satisfies(profile.age, limits)
    evidence = f"The patient's age is {profile.age:g}. {_verdict(result, limits, 'years')}"
    return [Fact("age", start, end, result, evidence)]


# --------------------------------------------------------------------------
# 3. Finding pregnancy and smoking requirements
# --------------------------------------------------------------------------

_PREGNANCY_PATTERNS = (
    ("intent", r"(?:plan\w*|intend\w*|intention|wish\w*|desire|trying)\s+(?:on\s+|to\s+)?"
               r"(?:(?:become|becoming|get|getting)\s+pregnant|pregnancy|conceive)"),
    ("pregnant", r"\bpregnan(?:t|cy)\b(?!\s+test)"),
    ("breastfeeding", r"\bbreast[- ]?feeding\b|\blactat(?:ing|ion)\b|\bnursing\b"),
)


def _find_pregnancy(text, profile):
    facts = []
    for topic, pattern in _PREGNANCY_PATTERNS:
        for match in re.finditer(pattern, text, re.I):
            if any(f.start < match.end() and match.start() < f.end for f in facts):
                continue
            stated = {"pregnant": profile.pregnant, "breastfeeding": profile.breastfeeding}
            word = {"intent": "planning a pregnancy"}.get(topic, topic)
            if profile.sex == "MALE":
                value, evidence = False, f"The profile is male, so {word} does not apply."
            elif stated.get(topic) is None:
                value, evidence = None, f"The profile does not say whether the patient is {word}."
            else:
                value = stated[topic]
                evidence = f"The profile states the patient is {'' if value else 'not '}{word}."
            facts.append(Fact("pregnancy", match.start(), match.end(), value, evidence))
    return facts


_SMOKING_PATTERNS = (
    # wording, and its truth for (current, former, never) smokers
    (r"\bnever[- ]smok(?:er|ers|ed)\b", (False, False, True)),
    (r"\bnon-?\s?smokers?\b", (False, None, True)),
    (r"\b(?:former|ex|past|previous)[- ]smokers?\b", (False, True, False)),
    (r"\b(?:current(?:ly)?|active)\s+(?:cigarette |tobacco )?smok(?:er|ers|ing|e)\b", (True, False, False)),
    (r"\bhistory of (?:smoking|tobacco use)\b", (True, True, False)),
    (r"\bsmok(?:er|ers|ing|e)\b|\btobacco use\b", (True, None, False)),
)


def _find_smoking(text, profile):
    for pattern, truths in _SMOKING_PATTERNS:
        match = re.search(pattern, text, re.I)
        if match:
            if profile.smoking is None:
                value, evidence = None, "The profile does not state a smoking status."
            else:
                value = truths[("CURRENT", "FORMER", "NEVER").index(profile.smoking)]
                evidence = f"The profile's smoking status is {profile.smoking.lower()}."
            return [Fact("smoking", match.start(), match.end(), value, evidence)]
    return []


# --------------------------------------------------------------------------
# 4. Finding conditions and medications
# --------------------------------------------------------------------------

# "Not taking X now" says nothing about having taken X in the past.
_PAST_USE = re.compile(
    r"\b(prior|previous\w*|history|ever|past|last|within|former\w*|received|recent\w*|before|days?|weeks?|months?)\b", re.I)


def _find_medical_terms(text, profile):
    mentions = [(m.concept_id, m.start, m.end) for m in find_concepts(text)]
    # Profile entries outside the vocabulary are searched for word for word.
    terms = [profile.condition, *profile.history, *profile.absent_conditions,
             *profile.medications, *profile.absent_medications]
    for key in {resolve_term(term) for term in terms if term}:
        if key.startswith("text:") and not concept_ids(key[5:]):
            for match in re.finditer(rf"(?<![\w-]){re.escape(key[5:])}(?![\w-])", text, re.I):
                if all(match.end() <= start or end <= match.start() for _, start, end in mentions):
                    mentions.append((key, match.start(), match.end()))

    medication_terms = {
        resolve_term(term) for term in [*profile.medications, *profile.absent_medications]
    }
    facts = []
    for key, start, end in mentions:
        is_medication = key in medication_terms or (
            not key.startswith("text:") and load_concepts()[key]["kind"] == "medication"
        )
        value, evidence, from_history = look_up(key, profile)
        if is_medication and value is False and _PAST_USE.search(text):
            value = None
            evidence = f"The profile confirms no current {_label(key)}, but not past use."
        kind = "medication" if is_medication else "condition"
        facts.append(Fact(kind, start, end, value, evidence, from_history))
    return facts


# --------------------------------------------------------------------------
# 5. Combining the facts into one answer
# --------------------------------------------------------------------------

# Wording that changes what a statement means in ways these rules do not model.
_TOO_COMPLEX = re.compile(
    r"\b(if|unless|except\w*|other than|apart from|excluding|excluded|allow\w*|permit\w*|eligible|"
    r"acceptable|provided|must|should|may|can|not limited to|with or without|regardless|irrespective|"
    r"until|willing\w*|unwilling\w*|able|unable|ability|inability|agree\w*|consent\w*|discontinu\w*|stop\w*|"
    r"plan\w*|inten[dt]\w*|famil\w+|parents?|caregivers?|relatives?|partners?|spouse|risk\w*|suspect\w*|"
    r"vaccin\w*|naive|contraindicat\w*|allerg\w*|hypersensitiv\w*|sensitiv\w*|intoleran\w*|fail\w*|"
    r"refractory|resistan\w*|respon\w*|candidates?|scheduled|refus\w*|avoid\w*|tests?|tested|"
    r"suspicio\w*|suggest\w*|(?:parts?|cohorts?|arms?) [a-z\d]|household|living|exposure|exposed|associated|related|autoantibod\w*|respectively|"
    r"for (?:those|patients|participants|subjects|individuals)|"
    r"childbearing|child-bearing|contracepti\w*|rule[ds]? out|prevent\w*|"
    r"(?:one|two|three|\d+) (?:or more )?of)\b", re.I)
_OPENING = re.compile(
    r"^(?:(?:the\s+)?(?:patients?|participants?|subjects?|individuals?)\s+)?"
    r"(?:must|should)\s+(?:have|be)\b\s*", re.I)
_NEGATION = re.compile(
    r"\b(no|not|without|absence of|absent|free of|free from|never|none|neither|lack of|negative for)\b", re.I)
_BOTH_SEXES = re.compile(
    r"\b(?:(?:fe)?males?|(?:wo)?men)\s*(?:or|and|/|and/or)\s*(?:(?:fe)?males?|(?:wo)?men)\b"
    r"|\b(?:both|either|any|all) (?:sex(?:es)?|genders?)\b", re.I)
_FEMALE = re.compile(r"\b(?:females?|women|woman)\b", re.I)
_MALE = re.compile(r"\b(?:males?|men|man)\b", re.I)
_CHOICE = re.compile(r"\bor\b|/|\be\.?g\.?|\bsuch as\b|\bincluding\b|\bany of\b", re.I)
_HARMLESS_WORDS = set(
    "a an the of in on at with who whom that which are is be been being has have having had any all "
    "patient patients participant participants subject subjects individual individuals people person "
    "persons diagnosis diagnosed diagnoses history known documented confirmed clinical clinically "
    "medical established presence evidence physician doctor by time screening enrollment enrolment "
    "baseline visit study entry inclusion use using taking treatment treated therapy receiving "
    "years year yrs age aged ages old and or eg e g ie i such as including include includes following "
    "inclusive physician-diagnosed doctor-diagnosed normal values value "
    "meets current currently concomitant concurrent does do did than range status".split()
)
_NOT_CURRENT_HISTORY = re.compile(r"\b(current\w*|active\w*|ongoing)\b", re.I)


def _not(value):
    return None if value is None else not value


def _important_words(text):
    return [w for w in re.findall(r"[a-z]+[a-z0-9'-]*|\d+", text.lower()) if w not in _HARMLESS_WORDS]


def _find_sex(text, other_facts, profile):
    """Use "male"/"female" as a requirement only when nothing else is said."""
    is_female, is_male = bool(_FEMALE.search(text)), bool(_MALE.search(text))
    rest = text
    for fact in sorted(other_facts, key=lambda f: f.start, reverse=True):
        rest = rest[:fact.start] + " " + rest[fact.end:]
    rest = _MALE.sub(" ", _FEMALE.sub(" ", rest))
    if is_female == is_male or _important_words(rest):
        return []
    if any(fact.kind != "age" for fact in other_facts):
        return []
    match = (_FEMALE if is_female else _MALE).search(text)
    wanted = "FEMALE" if is_female else "MALE"
    if profile.sex is None:
        return [Fact("sex", match.start(), match.end(), None, "The profile does not state a sex.")]
    return [Fact("sex", match.start(), match.end(), profile.sex == wanted,
                 f"The profile's sex is {profile.sex.lower()}.")]


def _pregnancy_is_enough(facts, wording):
    """Spot "Pregnant, or <anything else>", where being pregnant settles it."""
    if re.search(r"\b(if|unless|except\w*)\b", wording, re.I) or not re.search(r"\bor\b", wording, re.I):
        return False
    for part in re.split(r",|;|\bor\b", wording):
        markers = re.findall(r"§(\d+)§", part)
        if len(markers) == 1 and not _important_words(re.sub(r"§\d+§", " ", part)):
            fact = facts[int(markers[0])]
            if fact.kind == "pregnancy" and fact.value:
                return True
    return False


def find_facts(text, profile):
    """Return every fact in a statement that can be looked up, in reading order."""
    facts = []
    for finder in (_find_measurements, _find_age, _find_pregnancy, _find_smoking,
                   _find_medical_terms):
        for fact in finder(text, profile):
            if all(fact.end <= other.start or other.end <= fact.start for other in facts):
                facts.append(fact)
    facts.extend(_find_sex(text, facts, profile))
    return sorted(facts, key=lambda fact: fact.start)


def evaluate_statement(text, profile, is_exclusion=False):
    """Decide whether a statement is true for a profile.

    Returns (truth, explanation), where truth is True, False or None.
    """
    text = _OPENING.sub("", normalise_text(text))
    text = _BOTH_SEXES.sub(lambda match: " " * len(match.group()), text)

    if (profile.sex == "MALE" and re.search(r"\bchild-?bearing\b", text, re.I)
            and not re.search(r"\b(men|males?|partners?)\b", text, re.I)):
        # A rule for women neither blocks a man nor excludes him.
        return not is_exclusion, "This applies to women who could become pregnant; the profile is male."

    facts = find_facts(text, profile)
    if not facts:
        return None, (
            "This statement could not be compared automatically. "
            "It needs to be checked by a person."
        )
    evidence = " ".join(dict.fromkeys(fact.evidence for fact in facts))

    # Replace each fact with a marker, leaving only the surrounding wording.
    wording = text
    for index in range(len(facts) - 1, -1, -1):
        wording = f"{wording[:facts[index].start]} §{index}§ {wording[facts[index].end:]}"
    if any(fact.kind == "pregnancy" for fact in facts):
        wording = _FEMALE.sub(" ", wording)
    if any(fact.kind == "age" for fact in facts):
        wording = re.sub(r"\badults?\b", " ", wording, flags=re.I)  # "Adults aged 18 to 65"
    first_fact = wording.index("§")
    negations = list(_NEGATION.finditer(wording))
    is_choice = bool(_CHOICE.search(wording))

    if is_exclusion and not negations and _pregnancy_is_enough(facts, wording):
        return True, evidence

    complex_match = _TOO_COMPLEX.search(wording)
    if complex_match:
        return None, (
            f'{evidence} The wording "{complex_match.group()}" adds a condition '
            "that these rules cannot judge."
        )
    if len(negations) > 1 or (negations and negations[0].start() > first_fact):
        return None, f"{evidence} The statement mixes positive and negative wording."
    is_negated = bool(negations)
    # "Child without asthma": the words before "without" are a separate requirement.
    before_negation = _important_words(wording[:negations[0].start()]) if negations else []
    wording = _NEGATION.sub(" ", wording)

    leftover = _important_words(re.sub(r"§\d+§", " ", wording))
    has_condition_from_history = any(
        f.kind == "condition" and f.value and f.from_history for f in facts
    )
    if has_condition_from_history and _NOT_CURRENT_HISTORY.search(wording):
        leftover.append("current")

    # A list in an exclusion ("pregnancy and breastfeeding") means any one of them.
    list_like = is_exclusion or is_negated
    separators = r",|;|/|\bor\b" + (r"|\band\b" if list_like else "")
    parts = re.split(separators, wording)
    every_part_known = all("§" in part or not _important_words(part) for part in parts)
    is_list = is_choice or (len(parts) > 1 and (list_like or not re.search(r"\band\b", wording)))

    values = [fact.value for fact in facts]
    truth = None
    if not leftover:
        if all(value is True for value in values) or (is_choice and True in values):
            truth = True
    if truth is None:
        if is_list:
            if all(value is False for value in values) and every_part_known:
                truth = False
        elif False in values and every_part_known:
            truth = False

    if is_negated:
        truth = _not(truth)
        if before_negation and truth is True:
            truth = None
    if truth is None and leftover and None not in values:
        words = " ".join(dict.fromkeys(leftover))
        return None, f'{evidence} The statement also depends on details that are not in the profile ("{words}").'
    return truth, evidence
