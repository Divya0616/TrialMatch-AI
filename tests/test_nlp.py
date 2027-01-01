"""Text cleaning, finding medical terms and similarity."""

from src.nlp import concept_ids, load_concepts, normalise_text, rank_by_similarity


def test_normalise_text():
    assert normalise_text("Age \\>  18 – 65,  BMI ≥ 30") == "Age > 18 - 65, BMI >= 30"


def test_longest_term_wins():
    assert concept_ids("type 2 diabetes") == {"type_2_diabetes"}
    assert concept_ids("pulmonary hypertension") == {"pulmonary_hypertension"}


def test_abbreviations_need_capitals_and_whole_words():
    assert concept_ids("COPD") == {"copd"}
    assert concept_ids("cad drawing, insulin-like growth factor") == set()


def test_every_broader_term_exists():
    concepts = load_concepts()
    for concept in concepts.values():
        assert all(parent in concepts for parent in concept["parents"])


def test_similarity_understands_synonyms():
    rules = ["Able to give consent", "Uncontrolled hypertension", "Asthma"]
    assert rank_by_similarity("high blood pressure", rules)[0][0] == 1


def test_similarity_with_nothing_to_compare():
    assert rank_by_similarity("the", ["of", "and"]) == []
    assert rank_by_similarity("asthma", []) == []
