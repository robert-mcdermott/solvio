import pytest
from django.core.cache import cache
from django.db import connections, models

from solvio.search_policy import load_search


@pytest.fixture(autouse=True)
def local(settings):
    cache.clear()
    settings.SEARCH_SERVICES = load_search({})
    settings.NCBI_EMAIL = ""
    settings.ENTRA = None
    settings.OIDC_PROVIDERS = {}
    settings.PROVIDER = "ollama"
    settings.BASE_URL = "http://localhost:11434"
    settings.API_KEY = ""
    settings.INPUT_USD_PER_MILLION = settings.OUTPUT_USD_PER_MILLION = None
    settings.STREAM_USAGE = None
    settings.EXTRA_MODELS = {}
    settings.REASONING_LEVELS = None
    settings.MODEL = "ergo:cloud"
    settings.GUESTS = settings.SIGNUPS = True
    settings.INLINE_WORKER = False
    settings.ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def keep_transaction(monkeypatch):
    """Most tests run in one transaction. On PostgreSQL, closing its connection loses the data."""
    from solvio import (
        dataset_copies,
        dataset_records,
        pdf_files,
        runtime,
        study_lists,
        watches,
        worker,
    )

    def close():
        for connection in connections.all(initialized_only=True):
            if not connection.in_atomic_block:
                connection.close_if_unusable_or_obsolete()

    closing = (dataset_copies, dataset_records, pdf_files, runtime, study_lists, watches, worker)
    for module in closing:
        monkeypatch.setattr(module, "close_old_connections", close)


@pytest.fixture(autouse=True)
def column_lengths(monkeypatch):
    """PostgreSQL refuses text that is longer than its column. SQLite would save it."""
    save = models.CharField.get_db_prep_save

    def checked(field, value, connection):
        if isinstance(value, str) and field.max_length and len(value) > field.max_length:
            raise AssertionError(f"{field} holds {field.max_length} characters, not {value!r}")
        return save(field, value, connection)

    monkeypatch.setattr(models.CharField, "get_db_prep_save", checked)


@pytest.fixture
def europe_pubmed(settings):
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "europe_pmc"})
