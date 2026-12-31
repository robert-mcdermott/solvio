"""Limits that an administrator sets for the space of files."""

import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("value, works", [("", True), ("5", True), ("0", False), ("-1", False)])
def test_a_limit_of_zero_is_refused(value, works):
    done = subprocess.run(
        [sys.executable, "-c", "from solvio import settings; print(settings.LIBRARY_QUOTA)"],
        env={**os.environ, "SOLVIO_LIBRARY_QUOTA_MIB": value},
        capture_output=True,
        text=True,
    )
    assert (done.returncode == 0) is works
    if works:
        assert int(done.stdout) == int(value or 0) * 1024**2
    else:
        assert "SOLVIO_LIBRARY_QUOTA_MIB to 1 or more" in done.stderr
