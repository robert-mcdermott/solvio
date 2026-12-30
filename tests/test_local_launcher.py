from argparse import Namespace
from contextlib import contextmanager
from importlib.metadata import entry_points
from unittest.mock import Mock

import pytest
from django.core.management import call_command

from solvio import local
from solvio.management.commands import lab_compute


def options(runner=None, workers=False):
    return Namespace(runner=runner, connection=None, port=8430, workers=workers)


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
    # A worker can be added while Solvio runs, so the coordinator is there from the start.
    assert coordinators == [["lab_compute"], ["lab_compute"]]
    local.launch(options(False))
    assert len(coordinators) == 2
    assert launches[-1]["SOLVIO_BOOTSTRAP_PILOT"] == "0"
    config.update(SOLVIO_LOCAL_RUNNER="0")
    assert local.launch(options(workers=True)) == 0
    assert coordinators[2:] == [["lab_compute"], ["connect_worker", "--port", "8430"]]
    config["SOLVIO_PRODUCTION"] = "1"
    with pytest.raises(ValueError, match="preview"):
        local.launch(options(True))
    assert runner.call_count == 1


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


def test_the_solvio_command_starts_the_launcher(monkeypatch):
    (command,) = entry_points(group="console_scripts", name="solvio")
    launch = Mock(return_value=0)
    monkeypatch.setattr(local, "launch", launch)
    monkeypatch.setattr(local.signal, "signal", Mock())
    monkeypatch.setattr("sys.argv", ["solvio", "--workers", "--port", "8440"])
    assert command.load()() == 0
    args = launch.call_args.args[0]
    assert (args.workers, args.port, args.runner) == (True, 8440, None)


def test_the_launcher_keeps_settings_from_the_command_line(monkeypatch):
    monkeypatch.setattr(local, "dotenv_values", lambda _: {})
    monkeypatch.delenv("SOLVIO_PRODUCTION", raising=False)
    monkeypatch.delenv("SOLVIO_LOCAL_RUNNER", raising=False)
    monkeypatch.setenv("SOLVIO_VISIT_PILOT", "1")
    monkeypatch.setenv("SOLVIO_INLINE_WORKER", "0")
    seen = []

    @contextmanager
    def started(module, args, env):
        seen.append(env)
        yield Mock(returncode=0)

    monkeypatch.setattr(local, "child", started)
    assert local.launch(options()) == 0
    assert all(e["SOLVIO_VISIT_PILOT"] == "1" and e["SOLVIO_INLINE_WORKER"] == "0" for e in seen)


def test_ctrl_c_stops_the_coordinator_quietly(db, monkeypatch, capsys):
    monkeypatch.setattr(lab_compute, "cycle", Mock())
    monkeypatch.setattr(lab_compute.time, "sleep", Mock(side_effect=KeyboardInterrupt))
    call_command("lab_compute")
    assert lab_compute.cycle.call_count == 1
    assert capsys.readouterr() == ("", "")
