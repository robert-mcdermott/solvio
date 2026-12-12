import json

import pytest
from django.test import Client

from solvio import terms
from solvio.models import Project, Turn

pytestmark = pytest.mark.django_db(transaction=True)
JSON = "application/json"
QUERY = {
    "query": "heart attack",
    "route": "default",
    "model": "ergo:cloud",
    "provider": "ollama",
    "reasoning": "off",
}


def library(client):
    pid = client.post("/api/projects", {"title": "Private title"}, content_type=JSON).json()["id"]
    Project.objects.filter(id=pid).update(notes="private notes", instructions="private preference")
    return f"/api/projects/{pid}/terms"


def test_minimum_data_and_provider(client, monkeypatch):
    url = library(client)

    async def provider(system, messages, **options):
        assert options["planning"]
        assert options["route"].model == QUERY["model"]
        assert options["effort"] == "off"
        assert len(messages) == 1 and json.loads(messages[0]["content"]) == {
            "query": "heart attack"
        }
        assert "private" not in system.lower()
        yield '{"terms":["myocardial infarction","heart attack",'
        yield '"Myocardial Infarction","https://example.com","<b>x</b>"]}'

    monkeypatch.setattr(terms, "generate", provider)
    result = client.post(url, QUERY, content_type=JSON)
    assert result.json() == {"terms": ["myocardial infarction"]}
    assert result.headers["Cache-Control"] == "no-store"
    assert not Turn.objects.exists()


def test_terms_owner_validation_and_csrf(client, monkeypatch, settings):
    url = library(client)

    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected generation")

    monkeypatch.setattr(terms, "generate", unexpected)
    stranger = Client()
    library(stranger)
    assert stranger.post(url, QUERY, content_type=JSON).status_code == 404
    assert Client(enforce_csrf_checks=True).post(url, QUERY, content_type=JSON).status_code == 403
    assert client.get(url).status_code == 405
    for change, status in [
        ({"query": " "}, 400),
        ({"query": "a" * 301}, 400),
        ({"provider": "openai"}, 409),
        ({"reasoning": "medium"}, 409),
        ({"model": "other:cloud"}, 409),
        ({"route": "unavailable"}, 409),
        ({"notes": "unexpected"}, 400),
    ]:
        assert client.post(url, QUERY | change, content_type=JSON).status_code == status
    settings.GUESTS = False
    assert client.post(url, QUERY, content_type=JSON).status_code == 404


@pytest.mark.parametrize(
    "response", ["not JSON", "[]", '{"terms":"abc"}', "x" * 1601, '{"terms":[],"debug":"x"}', None]
)
def test_provider_failures_are_bounded(client, monkeypatch, response):
    url = library(client)

    async def provider(*args, **kwargs):
        if response is None:
            raise terms.ProviderError("internal detail")
        yield response

    monkeypatch.setattr(terms, "generate", provider)
    result = client.post(url, QUERY, content_type=JSON)
    assert result.status_code == 502
    assert b"internal detail" not in result.content
