import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def local(settings):
    cache.clear()
    settings.PROVIDER = "ollama"
    settings.MODEL = "ergo:cloud"
    settings.GUESTS = settings.SIGNUPS = True
    settings.INLINE_WORKER = False
    settings.ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
