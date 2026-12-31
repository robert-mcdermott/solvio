"""Test where research files are kept, and say what to fix."""

import stat
import uuid
from types import SimpleNamespace
from urllib.parse import urlsplit

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Sum

from solvio import library_storage as storage
from solvio.models import LibraryVersion

from .move_files import HIDDEN, amount, sees_everything

PERMISSIONS = (
    "Allow s3:PutObject, s3:GetObject, s3:DeleteObject and s3:AbortMultipartUpload "
    "on solvio/files/* in this bucket."
)


class Command(BaseCommand):
    help = "Test the folder or S3 bucket for research files, and say what to fix."

    def handle(self, **options):
        self.problems = 0
        if settings.LIBRARY_BUCKET:
            self.bucket()
        else:
            self.folder()
        self.catalog()
        if self.problems:
            raise CommandError(f"{self.problems} to fix before you use this storage.")
        self.stdout.write("Solvio can use this storage.")

    def good(self, text):
        self.stdout.write(f"OK       {text}")

    def note(self, text):
        self.stdout.write(f"NOTE     {text}")

    def problem(self, text):
        self.problems += 1
        self.stdout.write(f"PROBLEM  {text}")

    def folder(self):
        place = storage.root()
        self.stdout.write(f"Files are kept in {place}.")
        if not self.try_it("Files can be written, read and removed.", "Check the folder's owner."):
            return
        # A private folder above it, such as .solvio, keeps others out as well.
        if all(stat.S_IMODE(p.stat().st_mode) & 0o077 for p in (place, *place.parents)):
            self.note(f"Other accounts on this server may open the folder. Run chmod 700 {place}")
        free = storage.free_space()
        if free > 0:
            self.good(f"There is room for {amount(free)} more. The rest of the disk stays free.")
        else:
            self.problem("The disk is almost full, so uploads stop. Make room or use a bucket.")

    def try_it(self, success, advice):
        """Write, read, copy and remove test files, whole and in parts."""

        def item():
            return SimpleNamespace(
                pk=uuid.uuid4(),
                suffix=".check",
                store=storage.store_id(),
                multipart="",
                size=5,
                part=16 << 20,
                parts={},
            )

        whole, parts, twin, canceled = made = [item() for _ in range(4)]
        step = "write a file"
        try:
            storage.put(whole, b"check")
            step = "read a file"
            with storage.open_source(whole) as stream:
                assert stream.read() == b"check"
            step = "read a part of a file"
            stream = storage.open_at(whole, 2)
            assert stream.read() == b"eck"
            stream.close()
            step = "receive a file in parts"
            storage.begin(parts)
            parts.parts = {"1": storage.write_part(parts, 1, b"check")}
            storage.assemble(parts)
            step = "copy a file"
            storage.duplicate(parts, twin)
            step = "cancel an upload"
            storage.begin(canceled)
            storage.erase(canceled)
            step = "remove a file"
            for used in (whole, parts, twin):
                storage.erase(used)
            self.good(success)
            return True
        except (AssertionError, *storage.ERRORS) as exc:
            self.problem(f"Solvio could not {step}: {self.short(exc)}. {advice}")
        for used in made:
            try:
                storage.erase(used)
            except storage.ERRORS:
                pass
        return False

    def short(self, exc):
        if code := storage.reason(exc):
            return code
        if isinstance(exc, BotoCoreError):
            return type(exc).__name__
        return getattr(exc, "strerror", None) or "the contents were different"

    def bucket(self):
        name = settings.LIBRARY_BUCKET
        where = settings.LIBRARY_ENDPOINT or "AWS"
        self.stdout.write(f"Files are kept in the bucket {name} at {where}.")
        address = urlsplit(settings.LIBRARY_ENDPOINT)
        if address.scheme == "http" and address.hostname not in ("localhost", "127.0.0.1", "::1"):
            self.problem("The connection is not encrypted. Use an https:// endpoint.")
        if not self.try_it("Files can be written, read, copied and removed.", PERMISSIONS):
            return
        client = storage.client()

        def setting(label, method, absent=None):
            """One setting of the bucket. None if this account may not read it."""
            try:
                return getattr(client, method)(Bucket=name)
            except ClientError as exc:
                if absent and storage.reason(exc) == absent:
                    return {}
            except BotoCoreError:
                pass
            self.note(f"Could not read the {label} of the bucket. Ask who manages it.")

        found = setting(
            "public access", "get_public_access_block", "NoSuchPublicAccessBlockConfiguration"
        )
        if found is not None:
            rules = found.get("PublicAccessBlockConfiguration", {})
            if rules and all(rules.values()):
                self.good("Public access is blocked.")
            else:
                self.problem("The bucket can be made public. Turn on Block all public access.")
        found = setting(
            "encryption",
            "get_bucket_encryption",
            "ServerSideEncryptionConfigurationNotFoundError",
        )
        if found is not None:
            rules = found.get("ServerSideEncryptionConfiguration", {}).get("Rules", [])
            kinds = [
                r.get("ApplyServerSideEncryptionByDefault", {}).get("SSEAlgorithm") for r in rules
            ]
            if "aws:kms" in kinds or "aws:kms:dsse" in kinds:
                self.good("Files are encrypted with a key that your organization manages.")
            elif any(kinds):
                self.good("Files are encrypted with a key that AWS manages.")
            else:
                self.problem("Files are not encrypted. Turn on default encryption.")
        found = setting("access rules", "get_bucket_policy", "NoSuchBucketPolicy")
        if found is not None:
            if "aws:SecureTransport" in found.get("Policy", ""):
                self.good("The bucket has a rule about encrypted connections.")
            else:
                self.note(
                    "The bucket also accepts unencrypted connections. Solvio doesn't use them. "
                    "To refuse them, add a rule that denies aws:SecureTransport = false."
                )
        rules = setting(
            "cleanup rules",
            "get_bucket_lifecycle_configuration",
            "NoSuchLifecycleConfiguration",
        )
        if rules is not None:
            active = [r for r in rules.get("Rules", []) if r.get("Status") == "Enabled"]
            days = [
                r["AbortIncompleteMultipartUpload"].get("DaysAfterInitiation", 0)
                for r in active
                if "AbortIncompleteMultipartUpload" in r
            ]
            if not days:
                self.note(
                    "Parts of interrupted uploads can stay and cost money. Add a lifecycle rule "
                    "that aborts incomplete multipart uploads after 14 days."
                )
            elif min(days) < 7:
                self.note(
                    f"A lifecycle rule ends unfinished uploads after {min(days)} days. Solvio lets "
                    "people continue for 7 days, so use 14."
                )
            else:
                self.good("Parts of interrupted uploads are removed.")
        found = setting("versioning", "get_bucket_versioning")
        if found is not None:
            if found.get("Status") == "Suspended":
                self.note("Versioning is off now, but older versions of files can still be kept.")
            elif not found.get("Status"):
                self.good("Deleted files are gone at once, because versioning is off.")
            elif any("NoncurrentVersionExpiration" in r for r in (rules or {}).get("Rules", [])):
                self.note("Versioning keeps deleted files until your lifecycle rule removes them.")
            else:
                self.note(
                    "Versioning keeps deleted files forever. Add a lifecycle rule that removes "
                    "noncurrent versions, and tell researchers how long you keep them."
                )

    def catalog(self):
        """Whether the files that people already have are where Solvio looks."""
        if not sees_everything():
            return self.note(HIDDEN + " Then this command also checks the list of files.")
        places = {
            row["store"]: row
            for row in LibraryVersion.objects.values("store").annotate(
                count=Count("pk"), size=Sum("size")
            )
        }
        here = places.pop(storage.store_id(), None)
        self.good(f"{here['count'] if here else 0} file versions are in this place.")
        if folder := places.pop(storage.folder_id(), None):
            self.note(
                f"{folder['count']} file versions ({amount(folder['size'])}) are still in "
                f"{storage.root()}. They can be used. To move them, run move_files."
            )
        if lost := sum(row["count"] for row in places.values()):
            self.problem(
                f"{lost} file versions are in a place that these settings don't include. "
                "Restore the earlier folder, bucket or endpoint setting."
            )
