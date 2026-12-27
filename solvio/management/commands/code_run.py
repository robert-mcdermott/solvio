"""Queue and inspect generated programs without the chat interface."""

from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from solvio import code_runs
from solvio.compute_backend import PolicyError
from solvio.models import CodeRun, Lab
from solvio.worker_pool import load


class Command(BaseCommand):
    help = "Run a Python or R program on a remote worker that allows generated code."

    def add_arguments(self, p):
        p.add_argument("action", choices=["list", "submit", "show", "cancel"])
        p.add_argument("id", nargs="?")
        p.add_argument("--user")
        p.add_argument("--program", type=Path)
        p.add_argument("--input", type=Path, action="append", default=[])
        p.add_argument("--seconds", type=int, default=600)
        p.add_argument("--output", type=Path, help="Save returned files in this new folder")

    def handle(self, *args, **options):
        try:
            config = load(settings.WORKER_CONFIG)
            lab = Lab.objects.filter(pk=config.lab).first()
            if not lab:
                raise CommandError("Create the configured lab first.")
            getattr(self, options["action"])(lab, options)
        except PolicyError as exc:
            raise CommandError(str(exc)) from None

    def find(self, lab, options):
        try:
            run = CodeRun.objects.filter(lab=lab, pk=options["id"]).first()
        except (ValidationError, ValueError):
            run = None
        if not run:
            raise CommandError("No run in this lab has that ID.")
        return run

    def list(self, lab, options):
        for run in CodeRun.objects.filter(lab=lab).order_by("-created")[:20]:
            self.stdout.write(f"{run.pk} · {run.language} · {run.state} · {run.note}")

    def submit(self, lab, options):
        path = options["program"]
        user = User.objects.filter(username=options["user"] or "").first()
        if not user or not path or path.suffix not in (".py", ".R"):
            raise CommandError("Provide --user and a .py or .R file with --program.")
        try:
            program = path.read_text()
            files = {item.name: item.read_bytes() for item in options["input"]}
        except (OSError, UnicodeDecodeError):
            raise CommandError("Cannot read the program or an input file.") from None
        if len(files) != len(options["input"]):
            raise CommandError("Give each input a different name.")
        language = "python" if path.suffix == ".py" else "r"
        run = code_runs.submit(user, lab, language, program, files, seconds=options["seconds"])
        self.stdout.write(str(run.pk))

    def cancel(self, lab, options):
        run = code_runs.cancel(self.find(lab, options))
        self.stdout.write(f"{run.state} · {run.note}")

    def show(self, lab, options):
        run = self.find(lab, options)
        self.stdout.write(f"{run.state} · {run.note}")
        reply = code_runs.result(run)
        if not reply:
            return
        self.stdout.write(f"{reply.seconds} seconds · exit {reply.exit}")
        for title, text in (("Output", reply.stdout), ("Errors", reply.stderr)):
            if text:
                self.stdout.write(f"\n{title}\n{text}")
        for item in reply.rejected:
            self.stdout.write(f"Not returned · {item.name} · {item.why}")
        folder = options["output"]
        if folder:
            try:
                folder.mkdir()
            except OSError:
                raise CommandError("Choose a new folder with --output.") from None
        for item in reply.files:
            self.stdout.write(f"File · {item.name} · {item.size} bytes")
            if folder:
                (folder / item.name).write_bytes(item.content())
