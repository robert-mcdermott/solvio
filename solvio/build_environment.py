"""Administrator-only preview and build. The web application never invokes this module."""

import argparse
import asyncio
import json
import os
import tempfile
from pathlib import Path

import httpx

from .analysis_packages import BUNDLE, SEABORN, build_context, package_request, specification
from .dataset_fetch import download
from .podman_runner import BootstrapRunner, command

CACHE = BUNDLE.parents[1] / ".solvio" / "environments"


async def build(engine, spec):
    files = build_context(spec, await download(SEABORN))
    with tempfile.TemporaryDirectory(prefix="solvio-figure-") as folder:
        for name, data in files.items():
            (Path(folder) / name).write_bytes(data)
        result = await command(
            [
                *engine,
                "build",
                "--quiet",
                "--tag",
                "localhost/solvio-figures:" + spec["fingerprint"],
                "--pull=never",
                "--network=none",
                "--http-proxy=false",
                "--no-cache",
                "--force-rm",
                folder,
            ],
            timeout=120,
        )
    return result.decode().strip().removeprefix("sha256:")


async def prepare(connection, base, approval):
    runner = BootstrapRunner(connection, base)
    await runner.prepare()
    profile = runner.profile
    if "environment" in profile:
        raise ValueError("Choose an unextended bootstrap image")
    spec = specification(base, profile["architecture"], profile["python"])
    key = spec["fingerprint"]
    if approval is None:
        return {"review": spec, "next": "Review these inputs, then repeat with --approve " + key}
    if approval != key:
        raise ValueError("Approval does not match the environment. Review the build again.")

    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    if CACHE.stat().st_mode & 0o077 or CACHE.stat().st_uid != os.getuid():
        raise RuntimeError("The environment cache must be private")
    path = CACHE / (key + ".json")
    reused = path.exists()
    if reused:
        receipt = json.loads(path.read_text())
        if receipt["environment"] != spec:
            raise ValueError("Saved environment differs from approval")
        image = receipt["image"]
    else:
        image = await build(runner.engine, spec)

    candidate = BootstrapRunner(connection, image)
    await candidate.prepare()
    expected = profile["libraries"] | {SEABORN.name: SEABORN.version}
    if candidate.profile.get("environment") != spec or candidate.profile["libraries"] != expected:
        raise ValueError("Built image does not match the reviewed environment")
    receipt = {"image": image, "environment": spec, "libraries": candidate.profile["libraries"]}
    if not reused:
        with tempfile.NamedTemporaryFile(mode="w", dir=CACHE, delete=False) as temp:
            json.dump(receipt, temp, indent=2)
        os.replace(temp.name, path)
    return {"image": image, "reused": reused, "receipt": str(path)}


def validate_request(path):
    with path.open("rb") as request:
        data = request.read(2049)
    if len(data) > 2048 or json.loads(data) != package_request():
        raise ValueError("Request differs from the registered package. Review the catalog.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection")
    parser.add_argument("--base", required=True, help="Trusted immutable bootstrap image ID")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--package", choices=[SEABORN.name])
    source.add_argument("--request", type=Path, help="Validate an exported package request")
    parser.add_argument("--approve", help="Exact fingerprint from a previous review")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.request:
            validate_request(args.request)
        result = asyncio.run(prepare(args.connection, args.base, args.approve))
    except (ValueError, RuntimeError, OSError, KeyError, httpx.HTTPError) as exc:
        parser.exit(1, f"Environment unavailable. Check the image, receipt and source. {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
