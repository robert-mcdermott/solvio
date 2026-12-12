import os
from pathlib import Path

from django.contrib import admin
from django.core.asgi import get_asgi_application
from starlette.staticfiles import StaticFiles

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
control = get_asgi_application()

from .runtime import runtime  # noqa: E402

application = runtime
application.mount(
    "/static/admin", StaticFiles(directory=Path(admin.__file__).parent / "static" / "admin")
)
application.mount("/", control)
