"""Splits a trial's free-text eligibility section into separate statements.

Input:  one long text with headings, bullets and nested bullets.
Output: a list of Criterion objects, each marked inclusion, exclusion or other.
"""

import re
from dataclasses import dataclass

from src.nlp import normalise_text

INCLUSION = "inclusion"
EXCLUSION = "exclusion"
OTHER = "other"  # no heading told us which list the statement belongs to


@dataclass(frozen=True)
class Criterion:
    """One eligibility statement."""

    section: str
    text: str
    lead_in: str | None = None   # the line above it, e.g. "Any of the following:"
    caution: str | None = None   # why the lead-in prevents a definite answer


_HEADING = re.compile(
    r"^(?:(?:key|main|major|general|principal|primary|additional|specific|core|study|"
    r"patient|participant|subject)s?\s+)*"
    r"(inclusion|exclusion)(?:\s+criteri(?:a|on))?\b(?P<scope>[^:]{0,60}?)\s*"
    r"(?::\s*(?P<rest>.*))?$",
    re.IGNORECASE,
)
_BULLET = re.compile(r"^(\s*)(?:[*•·▪◦‣–-]|\(?\d{1,2}[.)]|\(?[a-zA-Z][.)]|\(?[ivx]{1,4}[.)])\s+(.*)$")
_SUBGROUP = re.compile(
    r"\b(cohorts?|arms?|groups?|parts?|phase|stage|stratum|controls?|healthy|volunteers?|caregivers?)\b",
    re.IGNORECASE,
)
_ALTERNATIVES = re.compile(
    r"\b(any|one|either|two|three|\d)\b.*\b(following|of)\b|\bor\b", re.IGNORECASE
)
_ALL_OF = re.compile(r"\b(all|each|both)\b", re.IGNORECASE)
# Lead-in lines made only of these words do not change what their bullets mean.
_NEUTRAL_LEAD_IN_WORDS = set(
    "a all and any are as at least be been below by characteristics conditions criteria demographics "
    "diagnoses diagnosis disease diseases disorders each either eligible enrolled enrollment "
    "exclude excluded exclusion following for from general had has have history if in include "
    "included inclusion individual individuals is known listed medical medications meet meeting "
    "meets met must of one or other participant participants participate participation patient "
    "patients people presence study subject subjects that the these they this those to trial "
    "who will with".split()
)
_SENTENCE_END = re.compile(
    r"(?<!\be\.g)(?<!\bi\.e)(?<!\bvs)(?<!\bDr)(?<!\bNo)(?<!\bapprox)[.;]\s+(?=[A-Z])"
)
_MODIFIES_PREVIOUS = re.compile(
    r"\b(eligible|allowed|permitted|acceptable|except\w*|unless|however|exempt|these|this|such|they)\b",
    re.IGNORECASE,
)


def _split_sentences(text):
    """Split a bullet into sentences, unless later ones qualify the first.

    "History of cancer. Patients cured for 5 years are eligible." stays whole,
    because the second sentence changes the meaning of the first.
    """
    sentences = [part.strip() for part in _SENTENCE_END.split(text) if part.strip()]
    if any(_MODIFIES_PREVIOUS.search(sentence) for sentence in sentences[1:]):
        return [text]
    return sentences


def _caution_for(lead_in, section):
    """Explain why a lead-in line stops its bullets from giving a firm result."""
    if lead_in is None:
        return None
    if _SUBGROUP.search(lead_in):
        return "it applies only to one group within the trial"
    words = set(re.findall(r"[a-z]+", lead_in.lower()))
    if not words <= _NEUTRAL_LEAD_IN_WORDS:
        return "its meaning depends on the line above it"
    if section == INCLUSION and _ALTERNATIVES.search(lead_in):
        return "it is one of several alternatives"
    if section == EXCLUSION and _ALL_OF.search(lead_in):
        return "it counts only in combination with the other points in its list"
    return None


def _read_lines(text):
    """Yield (indent, has_bullet, text), joining lines that were wrapped."""
    lines = []
    previous_blank = True
    for raw in text.replace("\t", "    ").splitlines():
        if not raw.strip():
            previous_blank = True
            continue
        bullet = _BULLET.match(raw)
        if bullet:
            lines.append([len(bullet.group(1)), True, bullet.group(2)])
        elif lines and not previous_blank and raw.strip()[0].islower():
            lines[-1][2] += " " + raw.strip()
        else:
            lines.append([len(raw) - len(raw.lstrip()), False, raw.strip()])
        previous_blank = False
    for indent, has_bullet, content in lines:
        yield indent, has_bullet, normalise_text(content.strip("#*_•· ")).rstrip("\\,; ")


def parse_criteria(text):
    """Convert eligibility text into a list of Criterion objects."""
    criteria = []
    section = OTHER
    scope = None     # a group named in the heading, e.g. "for Cohort B"
    parents = []     # (indent, text) of the lines the current bullet sits under

    for indent, has_bullet, line in _read_lines(text or ""):
        if not line:
            continue

        heading = _HEADING.match(line)
        if heading:
            section = heading.group(1).lower()
            scope = heading.group("scope").strip(" -()") or None
            parents = []
            line = (heading.group("rest") or "").strip()
            if not line:
                continue

        if line.endswith(":") and not has_bullet:
            if re.search(r"\b(exclusion|excluded|not eligible|ineligible)\b", line, re.I):
                section, scope = EXCLUSION, None
            parents = [(-1, line)]
            continue

        if not has_bullet:
            parents = []
        parents = [parent for parent in parents if parent[0] < indent]
        lead_in = parents[-1][1] if parents else None
        # An outer line can matter as much as the nearest one ("Cohort A:").
        lead_ins = [parent[1] for parent in parents] + ([scope] if scope else [])
        cautions = [_caution_for(item, section) for item in lead_ins]
        caution = next((item for item in cautions if item), None)

        if has_bullet:
            parents.append((indent, line))
        if line.endswith(":"):
            continue
        for sentence in _split_sentences(line):
            criteria.append(Criterion(section, sentence, lead_in, caution))

    return criteria
