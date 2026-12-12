"""Start a disposable PostgreSQL cluster and run the real role checks against it."""

import os
import subprocess
import tempfile
from pathlib import Path

import pgserver

ROOT = Path(__file__).resolve().parents[2]


def main():
    with tempfile.TemporaryDirectory() as directory:
        server = pgserver.get_server(Path(directory) / "database")
        try:
            env = os.environ.copy()
            env.pop("VIRTUAL_ENV", None)
            env.pop("PYTHONOPTIMIZE", None)
            env.update(
                DATABASE_URL=server.get_uri(),
                SOLVIO_TEMP_CLUSTER=str(Path(directory) / "database"),
                SOLVIO_CLOUD_ONLY="1",
                SOLVIO_INLINE_WORKER="0",
                SOLVIO_ENTRA_ENABLED="0",
                SOLVIO_PRODUCTION="0",
                SOLVIO_GUESTS="1",
                SOLVIO_SIGNUPS="1",
                SOLVIO_HOSTS="testserver",
            )
            subprocess.run(
                [
                    "uv",
                    "run",
                    "manage.py",
                    "shell",
                    "-c",
                    "from deploy.postgres.probes import main; main()",
                ],
                env=env,
                cwd=ROOT,
                check=True,
            )
        finally:
            server.cleanup()


if __name__ == "__main__":
    main()
