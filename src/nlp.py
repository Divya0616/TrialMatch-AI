"""Language processing: cleaning text, finding medical terms, measuring similarity.

Three building blocks are used by the rest of the project:

1. normalise_text     - makes differently typed text look the same.
2. find_concepts      - finds known conditions and medications in a sentence.
3. rank_by_similarity - finds the sentences closest in wording to a query.

Similarity is used for finding and ordering text. It never decides whether a
criterion is met.
"""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

CONCEPTS_FILE = Path(__file__).parent / "data" / "medical_concepts.json"

REPLACEMENTS = {
    "≥": ">=", "≤": "<=", "⩾": ">=", "⩽": "<=", "=>": ">=", "=<": "<=",
    "–": "-", "—": "-", "−": "-", "‑": "-",
    "’": "'", "‘": "'", "“": '"', "”": '"', "\u00a0": " ",
}


def normalise_text(text):
    """Standardise symbols and spacing. Example: "Age ≥ 18 –  65" -> "Age >= 18 - 65"."""
    text = re.sub(r"\\([^\w\s])", r"\1", text or "")  # registry text escapes "\>"
    for old, new in REPLACEMENTS.items():
        text = text.replace(old, new)
    return re.sub(r"\s+", " ", text).strip()


@dataclass(frozen=True)
class ConceptMention:
    """A known medical term found in a sentence, and where it was found."""

    concept_id: str
    start: int
    end: int


@lru_cache(maxsize=1)
def load_concepts():
    """Load the vocabulary of conditions and medications."""
    with open(CONCEPTS_FILE, encoding="utf-8") as file:
        concepts = json.load(file)
    concepts.pop("_about", None)
    return concepts


@lru_cache(maxsize=1)
def _synonym_patterns():
    """Build one search pattern per synonym, longest first.

    Longest first means "type 2 diabetes" is found before plain "diabetes".
    """
    synonyms = [
        (synonym, concept_id)
        for concept_id, concept in load_concepts().items()
        for synonym in concept["synonyms"]
    ]
    synonyms.sort(key=lambda item: len(item[0]), reverse=True)
    patterns = []
    for synonym, concept_id in synonyms:
        # Abbreviations such as "CAD" must be in capitals to count.
        flags = 0 if synonym.isupper() else re.IGNORECASE
        # The look-arounds stop "insulin" matching inside "insulin-like".
        pattern = rf"(?<![\w-]){re.escape(synonym)}s?(?![\w-])"
        patterns.append((re.compile(pattern, flags), concept_id))
    return patterns


def find_concepts(text):
    """Return the known medical terms in a sentence, in reading order."""
    mentions = []
    for pattern, concept_id in _synonym_patterns():
        for match in pattern.finditer(text):
            overlaps = any(
                match.start() < m.end and m.start < match.end() for m in mentions
            )
            if not overlaps:
                mentions.append(ConceptMention(concept_id, match.start(), match.end()))
    return sorted(mentions, key=lambda m: m.start)


def concept_ids(text):
    """Return the set of concept IDs found in a piece of text."""
    return {mention.concept_id for mention in find_concepts(text)}


def concept_label(concept_id):
    """Return the readable name of a concept."""
    return load_concepts()[concept_id]["label"]


def broader_concepts(concept_id):
    """Return a concept plus every broader concept above it.

    Example: type_2_diabetes -> {type_2_diabetes, diabetes}
    """
    found, to_visit = set(), [concept_id]
    while to_visit:
        current = to_visit.pop()
        if current not in found:
            found.add(current)
            to_visit.extend(load_concepts()[current]["parents"])
    return found


def _add_concept_tokens(text):
    """Append concept names so that synonyms share words.

    "high blood pressure" and "hypertension" have no word in common, but both
    gain the token "concept_hypertension".
    """
    tokens = [
        f"concept_{broader}"
        for concept_id in sorted(concept_ids(text))
        for broader in sorted(broader_concepts(concept_id))
    ]
    return " ".join([normalise_text(text), *tokens])


def similarity_matrix(queries, documents):
    """Compare every query with every document. Returns rows of scores, 0 to 1."""
    if not queries or not documents:
        return [[0.0] * len(documents) for _ in queries]
    vectorizer = TfidfVectorizer(
        stop_words="english", ngram_range=(1, 2), sublinear_tf=True
    )
    prepared_documents = [_add_concept_tokens(text) for text in documents]
    prepared_queries = [_add_concept_tokens(text) for text in queries]
    try:
        vectorizer.fit(prepared_documents + prepared_queries)
    except ValueError:  # nothing but stop words
        return [[0.0] * len(documents) for _ in queries]
    return linear_kernel(
        vectorizer.transform(prepared_queries),
        vectorizer.transform(prepared_documents),
    ).tolist()


def rank_by_similarity(query, documents, top_n=5, minimum=0.05):
    """Return up to top_n (document index, score) pairs, most similar first."""
    scores = similarity_matrix([query], documents)[0]
    ranked = sorted(enumerate(scores), key=lambda item: item[1], reverse=True)
    return [(i, round(score, 3)) for i, score in ranked[:top_n] if score >= minimum]
