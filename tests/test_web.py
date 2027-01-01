"""Pages, forms and JSON addresses."""

import pytest

from src.trials_api import TrialsApiError
from src.web import create_app

PROFILE = {"label": "Test", "condition": "Asthma", "age": "30", "sex": "FEMALE"}


@pytest.mark.parametrize("url", [
    "/", "/profiles", "/profiles/new", "/profiles/new?example=diabetes", "/search",
    "/search?condition=asthma", "/trials/DEMO0001", "/trials/DEMO0001?q=steroids", "/history",
])
def test_pages_open(client, url):
    assert client.get(url).status_code == 200


@pytest.mark.parametrize("url, status", [
    ("/nothing", 404), ("/trials/NCT1", 404), ("/trials/DEMO9999", 404), ("/profiles/99/edit", 404),
    ("/trials/DEMO0001/compare", 404), ("/search?condition=a", 400),
    ("/search?condition=asthma&status=WRONG", 400), ("/search?condition=asthma&page_token=%3Cx%3E", 400),
    ("/api/search", 400), ("/api/profiles/99/matches/DEMO0001", 404),
])
def test_bad_addresses(client, url, status):
    assert client.get(url).status_code == status


def test_full_workflow(client, post):
    response = post("/profiles/new", PROFILE)
    assert response.headers["Location"] == "/search?profile_id=1"
    results = client.get("/search?condition=asthma&profile_id=1").get_data(as_text=True)
    assert results.index("DEMO0001") < results.index("DEMO0002")  # the teen trial conflicts
    comparison = client.get("/trials/DEMO0002/compare?profile_id=1").get_data(as_text=True)
    assert "Age 30 is above the maximum of 17 years." in comparison
    assert "DEMO0002" in client.get("/history").get_data(as_text=True)
    data = client.get("/api/profiles/1/matches/DEMO0002").get_json()
    assert data["summary"]["overall"] == "CONFLICT"
    assert post("/profiles/1/delete").status_code == 302
    assert client.get("/profiles/1/edit").status_code == 404


def test_edit_keeps_the_same_profile(client, post):
    post("/profiles/new", {**PROFILE, "bmi": "24.5", "history": "migraine, eczema"})
    page = client.get("/profiles/1/edit").get_data(as_text=True)
    assert "migraine, eczema" in page and "24.5" in page
    post("/profiles/1/edit", {**PROFILE, "label": "Renamed"})
    page = client.get("/profiles").get_data(as_text=True)
    assert "Renamed" in page and page.count("Find trials") == 1


@pytest.mark.parametrize("change, message", [
    ({"label": ""}, "Profile name is required"),
    ({"condition": ""}, "Main condition is required"),
    ({"age": "abc"}, "Age must be a number"),
    ({"age": "-1"}, "Age must be a number"),
    ({"age": "nan"}, "Age must be a number"),
    ({"age": "30.5"}, "whole number"),
    ({"bmi": "500"}, "(BMI) must be a number"),
    ({"sex": "X"}, "Sex has a value that is not allowed"),
    ({"sex": "MALE", "pregnant": "YES"}, "cannot be marked as pregnant"),
    ({"absent_conditions": "asthma"}, "listed as ruled out"),
    ({"history": "type 2 diabetes", "absent_conditions": "diabetes"}, "listed as ruled out"),
    ({"history": "x" * 81}, "up to 80 characters"),
])
def test_invalid_profiles_are_rejected(client, post, change, message):
    response = post("/profiles/new", {**PROFILE, **change})
    assert response.status_code == 400
    assert message in response.get_data(as_text=True)
    assert client.get("/profiles/1/edit").status_code == 404


def test_form_without_token_is_rejected(client):
    assert client.post("/profiles/new", data=PROFILE).status_code == 400


def test_input_is_escaped(client, post):
    post("/profiles/new", {**PROFILE, "label": "<script>alert(1)</script>"})
    assert "<script>alert(1)" not in client.get("/profiles").get_data(as_text=True)


def test_registry_failure_shows_a_helpful_page(tmp_path):
    class Broken:
        def search_trials_page(self, *args):
            raise TrialsApiError("Could not connect to ClinicalTrials.gov.")
    app = create_app({"DATABASE_PATH": str(tmp_path / "x.db"), "DEMO_MODE": False}, client=Broken())
    response = app.test_client().get("/search?condition=asthma")
    assert response.status_code == 502
    assert "Could not connect" in response.get_data(as_text=True)
    assert app.test_client().get("/api/search?condition=asthma").status_code == 502
