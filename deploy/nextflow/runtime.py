"""Pinned build inputs for the synthetic Nextflow rehearsal only."""

import hashlib
from pathlib import Path

import httpx

VERSION = "26.10.8"
JAVA = "21.0.13.1"
CACHE = Path(__file__).resolve().parents[2] / ".solvio" / "nextflow"
JRE = {
    "aarch64": ("52bc58323d9266538a6361a3cf8365fc1186dd9510d7f33f623681c4aabb7e72", 51283573),
    "x86_64": ("18f44fab9065217f3ba61d0eef8a7b5f3c3713aa7293001b0d4ac10ede3850f0", 52190567),
}


PROCPS = {
    "aarch64": (
        "arm64",
        ("d2d31e0f862dd60a813e245024d00cf47deb6465fd42122543824652487224be", 60116),
        ("94414d947f009b55d50e2adf19d92038998bf7fa9ec553b1b6167fb02b5c1855", 698228),
    ),
    "x86_64": (
        "amd64",
        ("e82ba5d01929eafb8b9954606a3c38b0332a987c2b3432388b4ee7365e54deae", 62804),
        ("d9d0e75779cb79af869181f17b93c5c263a2b89cac6a0193c436160a4483ddc1", 708712),
    ),
}


def artifacts(architecture):
    arch, lib, ps = PROCPS[architecture]
    debian = "https://deb.debian.org/debian/pool/main/p/procps"
    checksum, size = JRE[architecture]
    platform = "x64" if architecture == "x86_64" else architecture
    return {
        "libproc.deb": (f"{debian}/libproc2-0_4.0.2-3_{arch}.deb", *lib),
        "procps.deb": (f"{debian}/procps_4.0.2-3_{arch}.deb", *ps),
        "nextflow": (
            f"https://github.com/nextflow-io/nextflow/releases/download/v{VERSION}/nextflow-{VERSION}-dist",
            "12c725c78cc4b2c30a7b9c8694af18f0bb3bb969cc54d4cf5c24b7130bc4462c",
            49117514,
        ),
        "jre.tar.gz": (
            f"https://github.com/adoptium/temurin21-binaries/releases/download/jdk-{JAVA}%2B2/"
            f"OpenJDK21U-jre_{platform}_linux_hotspot_{JAVA}_2.tar.gz",
            checksum,
            size,
        ),
    }


def retrieve(url, checksum, size, *, download):
    path = CACHE / checksum
    if path.exists():
        content = path.read_bytes()
    elif download:
        with httpx.Client(trust_env=False, timeout=45) as client:
            if url.startswith("https://github.com/"):
                with client.stream("GET", url) as start:
                    redirect = start.next_request
                if (
                    redirect is None
                    or redirect.url.scheme != "https"
                    or redirect.url.host != "release-assets.githubusercontent.com"
                ):
                    raise ValueError("Unexpected GitHub release redirect")
                url = redirect.url
            with client.stream("GET", url) as response:
                response.raise_for_status()
                content = bytearray()
                for block in response.iter_bytes():
                    content.extend(block)
                    if len(content) > size:
                        raise ValueError("Unexpected release size")
    else:
        raise FileNotFoundError("Missing pinned runtime. Review runtime.py and use --download.")
    if len(content) != size or hashlib.sha256(content).hexdigest() != checksum:
        raise ValueError(f"Invalid runtime artifact. Check {path}")
    if not path.exists():
        CACHE.mkdir(parents=True, mode=0o700, exist_ok=True)
        path.write_bytes(content)
    return content
