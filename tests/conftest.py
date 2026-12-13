import pytest
from django.core.cache import cache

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


@pytest.fixture
def europe_pubmed(settings):
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "europe_pmc"})
