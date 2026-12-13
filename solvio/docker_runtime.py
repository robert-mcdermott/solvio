"""Optional local rootless Docker transport for reviewed development jobs."""

import contextlib
import json
import os
import tempfile
from pathlib import Path

# Podman enforces a lifetime on the engine. Docker needs a deadline in the
# container as well as the host-side watchdog, including after a client exit.
ENTRY = ["--signal=KILL", "20s", "uv", "run", "--frozen", "--no-sync", "entry.py"]
EXTRA_LIMITS = ["--no-healthcheck", "--entrypoint=/usr/bin/timeout", "--cgroupns=private"]


class Docker:
    def __init__(self, socket, image):
        self.socket = Path(socket)
        if not self.socket.is_absolute() or any(c in str(self.socket) for c in "?#%"):
            raise ValueError("Supply an absolute local Docker socket path")
        self.image = "sha256:" + image

    async def invoke(self, command, args, data=b"", timeout=10):
        if not self.socket.is_socket() or self.socket.stat().st_uid != os.getuid():
            raise RuntimeError("Require a local Docker socket owned by this user")
        # Ignore ambient Docker contexts, credential helpers and automatic proxy injection.
        with tempfile.TemporaryDirectory(prefix="solvio-docker-") as config:
            return await command(
                ["docker", "--config", config, "--host", "unix://" + str(self.socket), *args],
                data,
                timeout=timeout,
                env={"PATH": os.environ["PATH"], "HOME": config},
            )

    async def check(self, command):
        info = await self.invoke(
            command,
            [
                "info",
                "--format",
                "{{.OSType}} {{.CgroupVersion}} {{.CgroupDriver}} {{json .SecurityOptions}}",
            ],
        )
        system, version, driver, security = info.decode().strip().split(" ", 3)
        options = json.loads(security)
        if not (
            system == "linux"
            and version == "2"
            and driver == "systemd"
            and isinstance(options, list)
            and "name=rootless" in options
            and any(isinstance(opt, str) and opt.split(",")[0] == "name=seccomp" for opt in options)
        ):
            raise RuntimeError("Require rootless Docker with seccomp, cgroups v2 and systemd")
        # Docker has no equivalent to Podman's --image-volume=ignore.
        raw = await self.invoke(
            command,
            [
                "image",
                "inspect",
                "--format",
                "{{.Id}} {{json .Config.Volumes}}",
                self.image,
            ],
        )
        image, volumes = raw.decode().strip().split(" ", 1)
        if image != self.image or json.loads(volumes) not in (None, {}):
            raise RuntimeError("Require the exact local image without declared volumes")

    async def run(self, command, limits, name, args, data):
        try:
            return await self.invoke(
                command,
                ["run", *limits, "--name", name, self.image, *ENTRY, *args],
                data,
                timeout=25,
            )
        except BaseException:
            # --rm may have already removed it. Preserve the original error.
            with contextlib.suppress(OSError, RuntimeError, TimeoutError):
                await self.invoke(command, ["rm", "--force", name])
            raise
