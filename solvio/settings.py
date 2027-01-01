import os
import secrets
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from .catalog import ENDPOINTS, load_routes, rates_for
from .dataset_catalog import load_datasets
from .entra_config import load_entra
from .oidc_config import load_providers
from .search_policy import load_search

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DIST = ROOT / "frontend" / "dist"
LOCAL = ROOT / ".solvio"
LOCAL.mkdir(mode=0o700, exist_ok=True)
PRODUCTION = os.getenv("SOLVIO_PRODUCTION") == "1"
WORKER_CONFIG = os.getenv("SOLVIO_WORKER_CONFIG", "")
COMPUFAB_CONFIG = os.getenv("SOLVIO_COMPUFAB_CONFIG", "")
COMPUTE_LABS = frozenset(
    item.strip() for item in os.getenv("SOLVIO_COMPUTE_LABS", "").split(",") if item.strip()
)
LIBRARY_COMPUTE_LABS = frozenset(
    item.strip() for item in os.getenv("SOLVIO_LIBRARY_COMPUTE_LABS", "").split(",") if item.strip()
)
ANNDATA_PILOT = os.getenv("SOLVIO_ANNDATA_PILOT") == "1"
MEASUREMENT_USER_ID = "" if PRODUCTION else os.getenv("SOLVIO_MEASUREMENT_USER_ID", "").strip()
MEASUREMENT_LAB_ID = os.getenv("SOLVIO_MEASUREMENT_LAB_ID", "").strip()
NEXTFLOW_PILOT_USER_ID = (
    "" if PRODUCTION else os.getenv("SOLVIO_NEXTFLOW_PILOT_USER_ID", "").strip()
)
PROJECT_PIPELINE_USER_ID = (
    "" if PRODUCTION else os.getenv("SOLVIO_PROJECT_PIPELINE_USER_ID", "").strip()
)
PROJECT_PIPELINE_LAB_ID = (
    "" if PRODUCTION else os.getenv("SOLVIO_PROJECT_PIPELINE_LAB_ID", "").strip()
)
EXPRESSION_EXAMPLE = "" if PRODUCTION else os.getenv("SOLVIO_EXPRESSION_EXAMPLE", "").strip()
BOOTSTRAP_PILOT = os.getenv("SOLVIO_BOOTSTRAP_PILOT") == "1"
SCATTER_PILOT = os.getenv("SOLVIO_SCATTER_PILOT") == "1"
VISIT_PILOT = os.getenv("SOLVIO_VISIT_PILOT") == "1"
DATASET_ACCESS = load_datasets(os.environ)
SEARCH_SERVICES = load_search(os.environ)
NCBI_EMAIL = os.getenv("SOLVIO_NCBI_EMAIL", "").strip()
ENTRA = load_entra(os.environ, PRODUCTION)
OIDC_PROVIDERS = load_providers(os.environ, PRODUCTION, ENTRA)
SECRET_KEY = os.getenv("SOLVIO_SECRET_KEY")
if not SECRET_KEY:
    if PRODUCTION:
        raise ImproperlyConfigured("Set SOLVIO_SECRET_KEY for shared deployments.")
    key = LOCAL / "secret"
    if not key.exists():
        key.write_text(secrets.token_urlsafe(64))
        key.chmod(0o600)
    SECRET_KEY = key.read_text()

ALLOWED_HOSTS = os.getenv("SOLVIO_HOSTS", "localhost,127.0.0.1,[::1]").split(",")
ROOT_URLCONF = "solvio.urls"
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "solvio",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "solvio.middleware.admin_referrer_policy",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "solvio.oidc.FederatedSessionMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
USE_TZ = True
TIME_ZONE = "UTC"
DATABASES = {"default": dj_database_url.config(default=f"sqlite:///{LOCAL / 'solvio.sqlite3'}")}
if DATABASES["default"]["ENGINE"].endswith("sqlite3"):
    DATABASES["default"]["OPTIONS"] = {"timeout": 15, "transaction_mode": "IMMEDIATE"}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SESSION_COOKIE_NAME = "solvio_session"
CSRF_COOKIE_NAME = "solvio_csrf"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = PRODUCTION
# Only the top-level OIDC callback needs a session cookie on cross-site GET.
SESSION_COOKIE_SAMESITE = "Lax" if ENTRA or OIDC_PROVIDERS else "Strict"
CSRF_COOKIE_SAMESITE = "Strict"
SECURE_REFERRER_POLICY = "no-referrer"
DATA_UPLOAD_MAX_MEMORY_SIZE = 256 * 1024
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
]
GUESTS = os.getenv("SOLVIO_GUESTS", "0" if PRODUCTION else "1") == "1"
SIGNUPS = os.getenv("SOLVIO_SIGNUPS", "0" if PRODUCTION else "1") == "1"
PROVIDER = os.getenv("SOLVIO_PROVIDER", "ollama").lower()
MODEL = os.getenv("SOLVIO_MODEL", "ergo:cloud" if PROVIDER == "ollama" else "")
if PROVIDER not in {"ollama", "openai", "anthropic", "bedrock"} or not MODEL:
    raise ImproperlyConfigured("Choose a supported SOLVIO_PROVIDER and set SOLVIO_MODEL.")
BASE_URL = os.getenv("SOLVIO_BASE_URL", ENDPOINTS[PROVIDER]).rstrip("/")
API_KEY = os.getenv("SOLVIO_API_KEY", "")
AWS_REGION = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "us-west-2"))

INPUT_USD_PER_MILLION = os.getenv("SOLVIO_INPUT_USD_PER_MILLION")
OUTPUT_USD_PER_MILLION = os.getenv("SOLVIO_OUTPUT_USD_PER_MILLION")
rates_for(INPUT_USD_PER_MILLION, OUTPUT_USD_PER_MILLION)
CONTEXT_WINDOW = None
if "SOLVIO_CONTEXT_WINDOW" in os.environ:
    try:
        CONTEXT_WINDOW = int(os.environ["SOLVIO_CONTEXT_WINDOW"])
    except ValueError as exc:
        raise ImproperlyConfigured("Set SOLVIO_CONTEXT_WINDOW to a token count.") from exc
MODEL_IMAGES = None
if "SOLVIO_MODEL_IMAGES" in os.environ:
    if os.environ["SOLVIO_MODEL_IMAGES"] not in {"0", "1"}:
        raise ImproperlyConfigured("Set SOLVIO_MODEL_IMAGES to 0 or 1.")
    MODEL_IMAGES = os.environ["SOLVIO_MODEL_IMAGES"] == "1"
STREAM_USAGE = None
if "SOLVIO_STREAM_USAGE" in os.environ:
    if PROVIDER != "openai":
        raise ImproperlyConfigured("SOLVIO_STREAM_USAGE applies only to OpenAI protocol routes.")
    if os.environ["SOLVIO_STREAM_USAGE"] not in {"0", "1"}:
        raise ImproperlyConfigured("Set SOLVIO_STREAM_USAGE to 0 or 1.")
    STREAM_USAGE = os.environ["SOLVIO_STREAM_USAGE"] == "1"

CLOUD_ONLY = os.getenv("SOLVIO_CLOUD_ONLY", "0") == "1"
EXTRA_MODELS = load_routes(
    os.getenv("SOLVIO_MODELS_FILE"),
    AWS_REGION,
    anthropic_models=os.getenv("SOLVIO_ANTHROPIC_MODELS", ""),
    openai_models=os.getenv("SOLVIO_OPENAI_MODELS", ""),
    bedrock_models=os.getenv("SOLVIO_BEDROCK_MODELS", ""),
)
REASONING_LEVELS = None
if "SOLVIO_REASONING_LEVELS" in os.environ:
    REASONING_LEVELS = [
        s.strip() for s in os.environ["SOLVIO_REASONING_LEVELS"].split(",") if s.strip()
    ]
STATIC_URL = "/static/"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
INLINE_WORKER = os.getenv("SOLVIO_INLINE_WORKER", "0" if PRODUCTION else "1") == "1"
CONCURRENCY = int(os.getenv("SOLVIO_CONCURRENCY", "3"))
if not 1 <= CONCURRENCY <= 32:
    raise ImproperlyConfigured("SOLVIO_CONCURRENCY must be between 1 and 32.")

WORKSPACE_CONCURRENCY = int(os.getenv("SOLVIO_WORKSPACE_CONCURRENCY", "0"))
if not 0 <= WORKSPACE_CONCURRENCY <= 1000000:
    raise ImproperlyConfigured("SOLVIO_WORKSPACE_CONCURRENCY must be between 0 and 1000000.")

# Native research files are private data, never served as static assets.
LIBRARY_ROOT = os.getenv("SOLVIO_LIBRARY_ROOT", "")
LIBRARY_BUCKET = os.getenv("SOLVIO_LIBRARY_BUCKET", "").strip()
LIBRARY_ENDPOINT = os.getenv("SOLVIO_LIBRARY_ENDPOINT", "").strip()
LIBRARY_REGION = os.getenv("SOLVIO_LIBRARY_REGION", "").strip()
# How long a deleted file can be restored.
LIBRARY_KEEP_DELETED = int(os.getenv("SOLVIO_KEEP_DELETED_DAYS", "30"))
if not 1 <= LIBRARY_KEEP_DELETED <= 365:
    raise ImproperlyConfigured("Set SOLVIO_KEEP_DELETED_DAYS to a number from 1 to 365.")

# The Node program that opens PDFs of papers. Empty means the one on the search path.
NODE = os.getenv("SOLVIO_NODE", "").strip()
# How many open-access papers one question reads whole. With 0, answers use abstracts only.
PAPERS_PER_QUESTION = int(os.getenv("SOLVIO_PAPERS_PER_QUESTION", "6"))
if not 0 <= PAPERS_PER_QUESTION <= 12:
    raise ImproperlyConfigured("Set SOLVIO_PAPERS_PER_QUESTION to a number from 0 to 12.")
# How many papers one comparison holds. With 0, papers can't be compared.
PAPERS_PER_COMPARISON = int(os.getenv("SOLVIO_PAPERS_PER_COMPARISON", "20"))
if PAPERS_PER_COMPARISON and not 2 <= PAPERS_PER_COMPARISON <= 30:
    raise ImproperlyConfigured("Set SOLVIO_PAPERS_PER_COMPARISON to 0 or a number from 2 to 30.")
# How many public studies one question looks at. With 0, answers list them by title only.
DATASETS_PER_QUESTION = int(os.getenv("SOLVIO_DATASETS_PER_QUESTION", "12"))
if not 0 <= DATASETS_PER_QUESTION <= 20:
    raise ImproperlyConfigured("Set SOLVIO_DATASETS_PER_QUESTION to a number from 0 to 20.")
# The largest table that can be copied from a public study, in GiB. With 0, none can be saved.
DATASET_MAX_COPY = int(os.getenv("SOLVIO_DATASET_MAX_GIB", "2")) * 1024**3
if not 0 <= DATASET_MAX_COPY <= 100 * 1024**3:
    raise ImproperlyConfigured("Set SOLVIO_DATASET_MAX_GIB to a number from 0 to 100.")


def gibibytes(name, default):
    amount = int(os.getenv(name) or default)
    if not 1 <= amount <= 100_000:
        raise ImproperlyConfigured(f"Set {name} to 1 to 100000 GiB.")
    return amount * 1024**3


LIBRARY_MAX_FILE = gibibytes("SOLVIO_MAX_FILE_GIB", 10)
LIBRARY_PERSONAL_SPACE = gibibytes("SOLVIO_PERSONAL_SPACE_GIB", 20)
LIBRARY_SHARED_SPACE = gibibytes("SOLVIO_SHARED_SPACE_GIB", 100)
# One limit for every space, in place of the two above.
LIBRARY_QUOTA = 0
if os.getenv("SOLVIO_LIBRARY_QUOTA_MIB"):
    LIBRARY_QUOTA = int(os.environ["SOLVIO_LIBRARY_QUOTA_MIB"]) * 1024**2
    if LIBRARY_QUOTA < 1:
        raise ImproperlyConfigured(
            "Set SOLVIO_LIBRARY_QUOTA_MIB to 1 or more, or remove it to use the standard limits."
        )
if LIBRARY_ENDPOINT and not LIBRARY_BUCKET:
    raise ImproperlyConfigured("Set SOLVIO_LIBRARY_BUCKET for S3 storage.")
