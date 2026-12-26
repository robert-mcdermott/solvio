"""Opt-in live S3 tests against a disposable loopback Versity gateway."""

import os
import secrets
import socket
import subprocess
import time


def start_gateway(request, settings, tmp_path, monkeypatch):
    import boto3

    from solvio import library_storage

    root = tmp_path / "objects"
    root.mkdir(mode=0o700)
    access, secret = secrets.token_hex(10), secrets.token_hex(24)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        address = sock.getsockname()
    host = f"{address[0]}:{address[1]}"
    gateway = subprocess.Popen(
        [os.environ["SOLVIO_TEST_VERSITYGW"], "--port", host, "posix", str(root)],
        env={"ROOT_ACCESS_KEY_ID": access, "ROOT_SECRET_ACCESS_KEY": secret},
    )

    def stop():
        gateway.terminate()
        gateway.wait(timeout=10)

    request.addfinalizer(stop)
    for _ in range(100):
        if gateway.poll() is not None:
            raise RuntimeError("S3 test gateway exited before startup")
        try:
            with socket.create_connection(address, timeout=0.1):
                break
        except OSError:
            time.sleep(0.05)
    else:
        raise RuntimeError("S3 test gateway did not start")
    # Never read a developer's AWS profile or use a pre-existing bucket.
    monkeypatch.setattr(
        boto3,
        "DEFAULT_SESSION",
        boto3.Session(
            aws_access_key_id=access, aws_secret_access_key=secret, region_name="us-east-1"
        ),
    )
    settings.LIBRARY_BUCKET = "solvio-" + secrets.token_hex(8)
    settings.LIBRARY_REGION = "us-east-1"
    settings.LIBRARY_ENDPOINT = "http://" + host
    library_storage.client().create_bucket(Bucket=settings.LIBRARY_BUCKET)
    return root / settings.LIBRARY_BUCKET
