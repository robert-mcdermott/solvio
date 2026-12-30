"""Opt-in live S3 tests, against a disposable local gateway or a development bucket."""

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


class Objects(dict):
    """The objects that one test stored in a real bucket. Others are never read or removed."""

    def __init__(self, client, bucket):
        super().__init__()
        self.client, self.bucket, self.made = client, bucket, set()

    def __setitem__(self, name, data):
        assert name in self.made
        self.client.put_object(Bucket=self.bucket, Key=name, Body=data)

    def keys(self):
        found = set()
        for name in self.made:
            pages = self.client.list_objects_v2(Bucket=self.bucket, Prefix=name)
            found.update(item["Key"] for item in pages.get("Contents", []))
        return found

    def __iter__(self):
        return iter(self.keys())

    def __len__(self):
        return len(self.keys())


def use_bucket(request, settings, monkeypatch):
    """Use the bucket in SOLVIO_TEST_S3_BUCKET with the AWS profile of this shell."""
    from solvio import library_storage

    settings.LIBRARY_BUCKET = os.environ["SOLVIO_TEST_S3_BUCKET"]
    settings.LIBRARY_REGION = os.getenv("AWS_REGION", "")
    settings.LIBRARY_ENDPOINT = ""
    client = library_storage.client()
    objects = Objects(client, settings.LIBRARY_BUCKET)

    def put(params, **kwargs):
        objects.made.add(params["Key"])

    # Registered before anything is sent, so that a failed test also cleans up.
    for action in ("PutObject", "CreateMultipartUpload", "CopyObject"):
        client.meta.events.register("provide-client-params.s3." + action, put)
    monkeypatch.setattr(library_storage, "client", lambda: client)

    def clean():
        for name in objects:
            client.delete_object(Bucket=objects.bucket, Key=name)
        for name in objects.made:
            begun = client.list_multipart_uploads(Bucket=objects.bucket, Prefix=name)
            for upload in begun.get("Uploads", []):
                client.abort_multipart_upload(
                    Bucket=objects.bucket, Key=name, UploadId=upload["UploadId"]
                )
        assert not objects, "Objects remain in the test bucket"

    request.addfinalizer(clean)
    return objects
