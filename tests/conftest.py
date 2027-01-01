"""Shared test helpers. No test uses the internet."""

import re

import pytest

from src import demo_client
from src.models import PatientProfile
from src.profiles import load_examples
from src.web import create_app


@pytest.fixture
def asthma_profile():
    return PatientProfile.from_dict(load_examples()["asthma"])


@pytest.fixture
def app(tmp_path):
    return create_app(
        {"TESTING": True, "DATABASE_PATH": str(tmp_path / "test.db"), "DEMO_MODE": False},
        client=demo_client,
    )


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def post(client):
    """Send a form the way a browser does, including the hidden form token."""
    def send(url, data=None):
        page = client.get("/profiles/new").get_data(as_text=True)
        token = re.search(r'name="form_token" value="(\w+)"', page).group(1)
        return client.post(url, data={"form_token": token, **(data or {})})
    return send
