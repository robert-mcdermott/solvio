from argparse import Namespace
from contextlib import contextmanager
from unittest.mock import Mock

import pytest

from solvio import local


def options(runner=None):
    return Namespace(runner=runner, connection=None, port=8430)


def test_default_preview_and_managed_runner(monkeypatch):
    config = {}
    for key in (
        "SOLVIO_LOCAL_RUNNER",
        "SOLVIO_COMPUTE_LABS",
        "SOLVIO_COMPUFAB_CONFIG",
        "SOLVIO_PODMAN_CONNECTION",
        "SOLVIO_PRODUCTION",
        "SOLVIO_BOOTSTRAP_PILOT",
        "SOLVIO_ANNDATA_PILOT",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(local, "dotenv_values", lambda _: config)
    runner = Mock(return_value=[])
    monkeypatch.setattr(local, "start_runners", runner)
    launches = []
    coordinators = []

    @contextmanager
    def web(module, args, env):
        if module == "manage":
            coordinators.append(args)
            yield Mock()
            return
        assert module == "uvicorn" and args[args.index("--host") + 1] == "127.0.0.1"
        assert "--no-proxy-headers" in args
        launches.append(env)
        yield Mock(returncode=0)

    monkeypatch.setattr(local, "child", web)
    assert local.launch(options()) == 0
    assert "SOLVIO_BOOTSTRAP_PILOT" not in launches[-1]
    runner.assert_not_called()
    config.update(SOLVIO_LOCAL_RUNNER="1", SOLVIO_PODMAN_CONNECTION="personal")
    assert local.launch(options()) == 0
    assert runner.call_args.args[1] == "personal"
    assert launches[-1]["SOLVIO_BOOTSTRAP_PILOT"] == launches[-1]["SOLVIO_ANNDATA_PILOT"] == "1"
    assert not coordinators
    config["SOLVIO_COMPUTE_LABS"] = "bb8a71ae-a460-4d94-a91f-eab212ba3313"
    assert local.launch(options()) == 0
    assert coordinators == [["lab_compute"]]
    local.launch(options(False))
    assert coordinators == [["lab_compute"]]
    assert launches[-1]["SOLVIO_BOOTSTRAP_PILOT"] == "0"
    config.update(SOLVIO_LOCAL_RUNNER="0", SOLVIO_COMPUFAB_CONFIG="/private/pool.json")
    assert local.launch(options()) == 0
    assert local.launch(options(False)) == 0
    assert coordinators == [["lab_compute"], ["lab_compute"]]
    config["SOLVIO_PRODUCTION"] = "1"
    with pytest.raises(ValueError, match="preview"):
        local.launch(options(True))
    assert runner.call_count == 2


def test_runner_minimal_environment_and_engine(monkeypatch):
    for key in ("DATABASE_URL", "SOLVIO_SECRET_KEY", "ANTHROPIC_API_KEY", "CONTAINER_HOST"):
        monkeypatch.setenv(key, "redacted")
        assert key not in local.runner_env()
    assert local.runner_env()["SOLVIO_CLOUD_ONLY"] == "1"
    check = Mock(return_value='{"rootless":false,"seccompEnabled":true} v2')
    monkeypatch.setattr(local.subprocess, "check_output", check)
    with pytest.raises(ValueError, match="connection name"):
        local.build("--remote")
    check.assert_not_called()
    with pytest.raises(ValueError, match="rootless"):
        local.build("personal")
    assert check.call_args.args[0][:3] == ["podman", "--connection", "personal"]


def test_leave_existing_service_alone(monkeypatch):
    monkeypatch.setattr(local, "listening", lambda path: path == local.LIBRARY)
    with pytest.raises(RuntimeError, match="already|active"):
        local.start_runners(None, None)
