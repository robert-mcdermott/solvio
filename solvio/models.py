import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone


class Lab(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    policy = models.JSONField(default=dict)
    # NULL inherits the deployment catalog. An empty mapping disables public search.
    search_policy = models.JSONField(null=True, blank=True)
    # Explicit, version-pinned grants only. New datasets require owner opt-in.
    dataset_policy = models.JSONField(default=dict, blank=True)
    # Exact reviewed configurations only. Approval does not launch a pipeline.
    pipeline_policy = models.JSONField(default=dict, blank=True)
    retention_days = models.PositiveIntegerField(null=True, blank=True)
    chat_hold = models.BooleanField(default=False)
    retention_scheduled = models.BooleanField(default=False)
    retention_last_run = models.DateField(null=True, blank=True)
    daily_limit = models.PositiveIntegerField(null=True, blank=True)
    usage_day = models.DateField(null=True)
    usage_count = models.PositiveIntegerField(default=0)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(retention_scheduled=False)
                | models.Q(
                    chat_hold=False, retention_days__isnull=False, retention_days__range=(1, 36500)
                ),
                name="scheduled_cleanup_requires_policy",
            )
        ]


class DatasetPermit(models.Model):
    """One-use public dataset review. No credentials, file contents or research text."""

    fingerprint = models.CharField(max_length=64, primary_key=True)
    expires = models.DateTimeField(db_index=True)


class LabBudget(models.Model):
    """One lockable balance per configured lab. All monetary amounts are microdollars."""

    lab = models.OneToOneField(Lab, primary_key=True, on_delete=models.CASCADE)
    allowance = models.PositiveBigIntegerField(null=True)
    reserve = models.PositiveBigIntegerField(default=0)
    day = models.DateField()
    spent = models.PositiveBigIntegerField(default=0)
    held = models.PositiveBigIntegerField(default=0)


class Membership(models.Model):
    lab = models.ForeignKey(Lab, related_name="members", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=12, choices=[("editor", "Editor"), ("reader", "Reader")])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["lab", "user"], name="one_lab_role")]


class LabEvent(models.Model):
    lab = models.ForeignKey(Lab, related_name="events", on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    actor = models.CharField(max_length=150)
    action = models.CharField(max_length=64)
    detail = models.JSONField(default=dict)

    class Meta:
        ordering = ["-id"]


class LabScoped(models.Model):
    lab = models.ForeignKey(Lab, null=True, on_delete=models.CASCADE)

    class Meta:
        abstract = True


class ProjectRestriction(models.Model):
    """Keep the boundary on historical turns when their project is deleted."""

    project_id = models.UUIDField(primary_key=True)
    lab = models.ForeignKey(Lab, on_delete=models.CASCADE, related_name="restrictions")
    members = models.ManyToManyField(Membership, blank=True)


class Project(LabScoped):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=100)
    instructions = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=1)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated"]


class ScreeningRound(models.Model):
    """Explicit lab project copy. Neither chat access nor retention is inherited."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, related_name="screenings", on_delete=models.CASCADE)
    origin = models.UUIDField(unique=True)
    author = models.PositiveBigIntegerField()
    question = models.TextField()
    shared_criteria = models.CharField(max_length=1000, blank=True, default="")
    papers = models.JSONField()
    first = models.JSONField()
    second = models.JSONField(null=True)
    created = models.DateTimeField(auto_now_add=True)
    submitted = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created", "pk"]


class ScreeningResolution(models.Model):
    """One final set of decisions, kept separately from the paired votes."""

    screening = models.OneToOneField(
        ScreeningRound, primary_key=True, related_name="resolution", on_delete=models.CASCADE
    )
    resolver = models.CharField(max_length=150)
    created = models.DateTimeField(auto_now_add=True)
    decisions = models.JSONField()


class ScreeningConflictReview(models.Model):
    """Project-only follow-up for an exact set of conflicting screening copies."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, related_name="conflict_reviews", on_delete=models.CASCADE)
    fingerprint = models.CharField(max_length=64)
    revision = models.PositiveIntegerField()
    reviewer = models.CharField(max_length=150)
    created = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=12)
    rationale = models.CharField(max_length=500)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project", "fingerprint", "revision"], name="unique_conflict_revision"
            ),
            models.CheckConstraint(
                condition=models.Q(action__in=["separate", "rescreen", "verify", "open"]),
                name="screening_conflict_action",
            ),
        ]


class CohortAssessment(models.Model):
    """Append-only project review of two exact publication snapshots."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, related_name="cohort_reviews", on_delete=models.CASCADE)
    left = models.CharField(max_length=64)
    right = models.CharField(max_length=64)
    revision = models.PositiveIntegerField()
    reviewer = models.CharField(max_length=150)
    created = models.DateTimeField(auto_now_add=True)
    decision = models.CharField(max_length=12)
    passages = models.JSONField()
    rationale = models.CharField(max_length=500)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project", "left", "right", "revision"], name="unique_cohort_revision"
            ),
            models.CheckConstraint(
                condition=models.Q(left__lt=models.F("right")), name="cohort_pair_order"
            ),
            models.CheckConstraint(
                condition=models.Q(decision__in=["shared", "independent", "uncertain"]),
                name="cohort_decision",
            ),
        ]


class LiteratureWatch(models.Model):
    """Shared project subscription. The worker never needs to read project notes or papers."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="watches")
    lab_id = models.UUIDField(null=True)
    authorized_by = models.PositiveBigIntegerField()
    policy = models.CharField(max_length=64)
    terms = models.JSONField()
    days = models.PositiveSmallIntegerField()
    created = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField(default=1)
    next_run = models.DateTimeField(null=True, db_index=True)
    started = models.DateTimeField(null=True)
    success = models.DateTimeField(null=True)
    last = models.JSONField(default=dict, blank=True)
    seen = models.JSONField(default=list, blank=True)
    digest = models.JSONField(default=list, blank=True)
    delivered = models.PositiveIntegerField(default=0)
    through = models.DateField(null=True)
    last_match = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created"]


class WatchRead(models.Model):
    """How many watch results one researcher has acknowledged."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    watch = models.ForeignKey(LiteratureWatch, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    delivered = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["watch", "user"], name="one_watch_receipt_per_user")
        ]


class EvidenceTemplate(models.Model):
    """An immutable set of evidence questions shared through its parent project."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="evidence_templates"
    )
    name = models.CharField(max_length=80)
    fields = models.JSONField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(fields=["project", "name"], name="unique_evidence_template")
        ]


class Paper(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="papers")
    fingerprint = models.CharField(max_length=64)
    source = models.JSONField()
    extraction = models.JSONField(default=dict, blank=True)
    evidence_version = models.PositiveIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(fields=["project", "fingerprint"], name="unique_project_paper")
        ]


class ArtifactRevision(models.Model):
    """Immutable Data Chat snapshot. Only the first revision holds the table bytes."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="artifacts")
    series = models.UUIDField()
    version = models.PositiveIntegerField()
    title = models.CharField(max_length=100)
    operation = models.CharField(max_length=16)
    rows = models.PositiveIntegerField()
    table = models.BinaryField(null=True)
    sha256 = models.CharField(max_length=64)
    report = models.TextField()
    report_sha256 = models.CharField(max_length=64)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "series", "version"], name="artifact_version"
            )
        ]


class Conversation(LabScoped):
    project = models.ForeignKey(
        Project, null=True, on_delete=models.SET_NULL, related_name="threads"
    )
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated"]


class SharedChat(models.Model):
    """Replaceable project publication, tied to the lifetime of its private chat."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, related_name="shared_chats", on_delete=models.CASCADE)
    thread = models.OneToOneField(Conversation, on_delete=models.CASCADE)
    author = models.PositiveBigIntegerField()
    name = models.CharField(max_length=150)
    created = models.DateTimeField(auto_now_add=True)
    title = models.CharField(max_length=120)
    kinds = models.JSONField()
    entries = models.JSONField()

    class Meta:
        ordering = ["-created", "pk"]


@receiver(pre_delete, sender=settings.AUTH_USER_MODEL)
def guard_held_account(sender, instance, using, **kwargs):
    """Account removal would also cascade to the author's lab chats."""
    teams = (
        Conversation.objects.using(using)
        .filter(owner_id=instance.pk, lab_id__isnull=False)
        .values("lab_id")
    )
    holds = Lab.objects.using(using).select_for_update().filter(pk__in=teams).order_by("pk")
    if any(holds.values_list("chat_hold", flat=True)):
        raise models.ProtectedError("Account has lab chats on hold.", [instance])


class QueueDispatch(models.Model):
    """Last claim per backlogged workspace. Contains no chat or run references."""

    workspace = models.CharField(max_length=48, primary_key=True)
    served = models.DateTimeField()


class Turn(models.Model):
    NOTIFIABLE = ("awaiting", "complete", "failed")
    UNREAD = models.Q(status__in=NOTIFIABLE, unread_since__isnull=False)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    thread = models.ForeignKey(Conversation, related_name="turns", on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    question = models.TextField()
    attachment = models.JSONField(null=True)
    # Retain provenance even if the project is removed or the chat is moved.
    project_origin = models.UUIDField(null=True, db_index=True)
    project_context = models.JSONField(default=dict)
    mode = models.CharField(max_length=16)
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=256)
    route = models.CharField(max_length=64, default="default")
    route_fingerprint = models.CharField(max_length=64, blank=True)
    reasoning = models.CharField(max_length=16, default="default")
    # Immutable per-question citation route. Null for older runs and modes without review.
    reviewer = models.JSONField(null=True, editable=False)
    tools = models.JSONField(default=list)
    plan = models.JSONField(default=dict)
    # Non-null only inside the recoverable, read-only retrieval phase.
    retrieval = models.JSONField(null=True)
    review = models.JSONField(default=list)
    usage = models.JSONField(default=list)
    status = models.CharField(max_length=16, default="running")
    started = models.DateTimeField(null=True)
    unread_since = models.DateTimeField(null=True, editable=False)
    stage = models.CharField(max_length=100, default="Queued")
    answer = models.TextField(blank=True)
    sources = models.JSONField(default=list)
    searches = models.JSONField(default=list)
    notice = models.TextField(blank=True)
    # Steps of a research task can run side by side, each in a lane of its own. Everything else
    # uses lane 0, and a task that runs always holds that one, so a chat does one thing at a time.
    lane = models.PositiveSmallIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["created"]
        indexes = [
            models.Index(
                fields=["started", "created", "thread"],
                condition=models.Q(status="running"),
                name="running_queue",
            ),
            models.Index(
                fields=["thread", "-unread_since"],
                condition=models.Q(unread_since__isnull=False),
                name="unread_turns",
            ),
            models.Index(
                fields=["started"],
                condition=models.Q(retrieval__isnull=False),
                name="active_retrieval",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["thread", "lane"],
                condition=models.Q(status__in=["running", "awaiting"]),
                name="one_running_turn",
            )
        ]


class TrialAssessment(models.Model):
    """Private, revisioned assessment of a publication and a registered endpoint."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    turn = models.ForeignKey(Turn, related_name="trial_assessments", on_delete=models.CASCADE)
    version = models.CharField(max_length=64)
    paper = models.PositiveSmallIntegerField()
    endpoint = models.PositiveSmallIntegerField()
    revision = models.PositiveIntegerField()
    created = models.DateTimeField(auto_now_add=True)
    assessment = models.JSONField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["turn", "paper", "endpoint", "revision"], name="unique_trial_assessment"
            )
        ]


class LabUsage(models.Model):
    """Content-free lab accounting survives deletion of the originating conversation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lab = models.ForeignKey(Lab, related_name="model_usage", on_delete=models.CASCADE)
    recorded = models.DateTimeField(auto_now_add=True)
    run_id = models.UUIDField(null=True)
    route = models.CharField(max_length=64)
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=256)
    stage = models.CharField(max_length=16)
    input_tokens = models.PositiveIntegerField(null=True)
    output_tokens = models.PositiveIntegerField(null=True)
    usd = models.DecimalField(max_digits=24, decimal_places=12, null=True)

    class Meta:
        indexes = [models.Index(fields=["lab", "recorded"])]
        constraints = [
            models.UniqueConstraint(fields=["run_id", "stage"], name="one_usage_per_run_stage")
        ]


class Bookmark(LabScoped):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.CharField(max_length=64)
    source = models.JSONField()
    saved = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-saved"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "key"],
                condition=models.Q(lab__isnull=True),
                name="unique_personal_bookmark",
            ),
            models.UniqueConstraint(fields=["owner", "lab", "key"], name="unique_lab_bookmark"),
        ]


class EntraIdentity(models.Model):
    """An administrator-approved directory identity. Re-linking creates a new ID."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    tenant_id = models.UUIDField(editable=False)
    object_id = models.UUIDField(
        help_text="Object ID of this user in the configured Microsoft Entra tenant."
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Entra identities"
        constraints = [
            models.UniqueConstraint(fields=["tenant_id", "object_id"], name="unique_entra_identity")
        ]

    def __str__(self):
        return f"{self.user.username} · {self.object_id}"


class OIDCIdentity(models.Model):
    """An administrator-verified subject within an exact issuer namespace."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    issuer = models.CharField(max_length=512)
    subject = models.CharField(
        max_length=255, help_text="Exact, case-sensitive sub claim issued for this client."
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "OIDC identity"
        verbose_name_plural = "OIDC identities"
        constraints = [
            models.UniqueConstraint(fields=["issuer", "subject"], name="unique_oidc_subject"),
            models.UniqueConstraint(fields=["issuer", "user"], name="unique_oidc_account"),
        ]

    def __str__(self):
        return f"{self.user.username} · {self.issuer}"


class Branding(models.Model):
    """One public appearance profile for the entire deployment."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    organization = models.CharField(max_length=60, blank=True)
    palette = models.CharField(
        max_length=16,
        default="teal",
        choices=[
            ("teal", "Solvio teal"),
            ("blue", "Cobalt"),
            ("violet", "Violet"),
            ("rust", "Copper"),
        ],
    )
    light_accent = models.CharField(max_length=7, blank=True)
    dark_accent = models.CharField(max_length=7, blank=True)
    light_logo = models.BinaryField(default=bytes, blank=True)
    dark_logo = models.BinaryField(default=bytes, blank=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Organization branding"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="one_brand_profile")]

    def __str__(self):
        return self.organization or "Solvio"


class PipelineExecutionPolicy(models.Model):
    """Deployment limits inside the operator's local execution boundary."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    personal_limit = models.PositiveSmallIntegerField(
        default=1,
        validators=[MaxValueValidator(100)],
        verbose_name="Personal attempts per runner startup",
        help_text="Set 0 to pause new launches, or 1–100 to allow that many attempts. The runner’s --max-runs ceiling still applies.",
    )
    personal_minutes = models.PositiveSmallIntegerField(
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
        verbose_name="Personal review window (minutes)",
        help_text="Allow 1–30 minutes from plan creation to launch. Each attempt requires a new review and separate confirmation.",
    )
    project_paused = models.BooleanField(
        default=False,
        verbose_name="Pause new project launches",
        help_text="Keep reviews, readiness checks and recovery available. Existing jobs can finish.",
    )
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Pipeline execution policy"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1, personal_limit__lte=100, personal_minutes__range=(1, 30)),
                name="valid_pipeline_execution_policy",
            ),
        ]

    @classmethod
    def current(cls):
        # A missing configuration must never grant permission to execute.
        return cls.objects.filter(pk=1).first()

    def __str__(self):
        return "Local Nextflow runners"


class RunnerEvent(models.Model):
    """Operational facts only. No free text, workflow inputs or links into a chat."""

    class Runner(models.TextChoices):
        PERSONAL = "personal", "Week 8 fatigue"
        PROJECT = "project", "Differential abundance"
        MEASUREMENT = "measurement", "Project measurements"

    class Outcome(models.TextChoices):
        REVIEW = "review", "Review only"
        CHECKED = "checked", "Checks passed"
        BLOCKED = "blocked", "Blocked"
        QUEUED = "queued", "Launch queued"
        RECONNECT = "reconnect", "Reconnect requested"
        VERIFIED = "verified", "Verified"
        RECOVERED = "recovered", "Recovered"
        FAILED = "failed", "Failed"
        INTERRUPTED = "interrupted", "Interrupted"
        STOPPED = "stopped", "Stopped"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    runner = models.CharField(max_length=12, choices=Runner)
    outcome = models.CharField(max_length=12, choices=Outcome)
    reason = models.CharField(max_length=24, blank=True)
    reference = models.CharField(max_length=10, blank=True)
    attempt = models.PositiveSmallIntegerField(null=True)
    tasks = models.PositiveSmallIntegerField(null=True)
    elapsed_ms = models.PositiveIntegerField(null=True)
    cpu_ms = models.PositiveIntegerField(null=True)
    peak_mib = models.PositiveIntegerField(null=True)

    class Meta:
        verbose_name_plural = "Runner dashboard"
        ordering = ["-created", "-id"]


def one_space(name):
    """A file or folder belongs to one person, one project or one lab."""
    used = ["owner", "project", "lab"]
    choices = models.Q()
    for field in used:
        choices |= models.Q(**{f"{other}__isnull": other != field for other in used})
    return models.CheckConstraint(condition=choices, name=name)


class LibraryFile(models.Model):
    description = models.CharField(max_length=400, blank=True, default="")
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    project = models.ForeignKey(Project, null=True, on_delete=models.CASCADE)
    # A file for the whole lab. A project's files have only the project.
    lab = models.ForeignKey(Lab, null=True, on_delete=models.CASCADE)
    # A path such as "Baseline/Surveys". Empty at the top of the space.
    folder = models.CharField(max_length=200, blank=True, default="")
    name = models.CharField(max_length=120)
    # Set while the file can still be restored.
    deleted = models.DateTimeField(null=True, db_index=True)

    class Meta:
        constraints = [
            one_space("one_library_scope"),
            *(
                models.UniqueConstraint(
                    fields=[space, "folder", "name"],
                    condition=models.Q(deleted=None),
                    name=f"{label}_filename",
                )
                for space, label in (("owner", "personal"), ("project", "project"), ("lab", "lab"))
            ),
        ]


class LibraryFolder(models.Model):
    """Keeps a folder that has no files yet. Files carry their own path."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    project = models.ForeignKey(Project, null=True, on_delete=models.CASCADE)
    lab = models.ForeignKey(Lab, null=True, on_delete=models.CASCADE)
    path = models.CharField(max_length=200)

    class Meta:
        constraints = [
            one_space("one_folder_scope"),
            *(
                models.UniqueConstraint(fields=[space, "path"], name=f"{label}_folder")
                for space, label in (("owner", "personal"), ("project", "project"), ("lab", "lab"))
            ),
        ]


class StudyWatch(models.Model):
    """One opt-in investigation per private chat, anchored to a saved linked result."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    thread = models.OneToOneField(Conversation, on_delete=models.CASCADE)
    baseline = models.ForeignKey(Turn, on_delete=models.CASCADE)
    protocol = models.JSONField(null=True)
    schedule = models.JSONField(null=True)
    threshold = models.FloatField(null=True)
    created = models.DateTimeField(auto_now_add=True)
    due = models.DateTimeField(db_index=True)
    lease = models.UUIDField(null=True)
    completed = models.JSONField(default=list)
    reuse = models.JSONField(default=dict)
    attempts = models.PositiveSmallIntegerField(default=0)
    message = models.CharField(max_length=500, default="Waiting for a complete release.")
    last_turn = models.UUIDField(null=True)


class LibraryVersion(models.Model):
    release = models.CharField(max_length=48, null=True)
    preparation = models.JSONField(null=True)
    # For a result saved from a chat: the question, the programs and the versions they read.
    origin = models.JSONField(null=True)
    columns = models.JSONField(null=True)
    # What a worker found in a file that is too large for this server: rows, and columns with types.
    profile = models.JSONField(null=True)
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.ForeignKey(LibraryFile, related_name="versions", on_delete=models.CASCADE)
    number = models.PositiveIntegerField()
    uploader = models.PositiveBigIntegerField()
    created = models.DateTimeField(auto_now_add=True)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    store = models.CharField(max_length=64)
    suffix = models.CharField(max_length=20)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["file", "number"], name="library_version_number"),
            models.UniqueConstraint(fields=["file", "release"], name="library_release_once"),
        ]


class LibraryPaper(models.Model):
    """What Solvio read in one PDF. It is deleted together with that version of the file."""

    version = models.OneToOneField(
        LibraryVersion, primary_key=True, related_name="paper", on_delete=models.CASCADE
    )
    # "waiting", "ready" or "failed", with a short key for the reason.
    state = models.CharField(max_length=10, default="waiting", db_index=True)
    problem = models.CharField(max_length=20, blank=True, default="")
    claimed = models.DateTimeField(null=True)
    tries = models.PositiveSmallIntegerField(default=0)
    # The version of the program that read it. A newer one reads the file again.
    reader = models.PositiveSmallIntegerField(default=0)
    title = models.CharField(max_length=500, blank=True, default="")
    doi = models.CharField(max_length=200, blank=True, default="", db_index=True)
    pages = models.PositiveIntegerField(null=True)
    # The numbered passages, with their places on the pages.
    content = models.JSONField(null=True)
    # The PubMed record of this DOI and when it was asked for.
    citation = models.JSONField(null=True)
    checked = models.DateTimeField(null=True)


class LibraryRemoval(models.Model):
    """Durable deletion ticket. Contains no filename, bytes or user identity."""

    id = models.UUIDField(primary_key=True)
    store = models.CharField(max_length=64)
    suffix = models.CharField(max_length=20)
    # The bucket's name for an upload that was not finished.
    multipart = models.CharField(max_length=1024, blank=True, default="")


class LibraryUpload(models.Model):
    """A large file that arrives in parts. Its ID becomes the ID of the new version."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    project = models.ForeignKey(Project, null=True, on_delete=models.CASCADE)
    lab = models.ForeignKey(Lab, null=True, on_delete=models.CASCADE)
    folder = models.CharField(max_length=200, blank=True, default="")
    name = models.CharField(max_length=120)
    # The version that this one follows, if the file exists already.
    previous = models.CharField(max_length=36, blank=True, default="")
    release = models.CharField(max_length=48, null=True)
    uploader = models.PositiveBigIntegerField()
    size = models.PositiveBigIntegerField()
    # When the file last changed on the person's computer, to recognize it again.
    modified = models.PositiveBigIntegerField(default=0)
    part = models.PositiveIntegerField()
    # Received part numbers, each with the bucket's tag for it.
    parts = models.JSONField(default=dict)
    store = models.CharField(max_length=64)
    suffix = models.CharField(max_length=20)
    multipart = models.CharField(max_length=1024, blank=True, default="")
    updated = models.DateTimeField(default=timezone.now, db_index=True)
    # The web process that is reading the file to check it, and how far it is.
    checker = models.CharField(max_length=32, blank=True, default="")
    checked = models.PositiveBigIntegerField(default=0)
    checked_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [one_space("one_upload_scope")]


@receiver(pre_delete, sender=LibraryUpload)
def remove_library_upload(sender, instance, **kwargs):
    from .library_storage import schedule_removal

    # A finished upload is a version now, with the same ID and contents.
    if not LibraryVersion.objects.filter(pk=instance.pk).exists():
        schedule_removal(instance)


@receiver(pre_delete, sender=LibraryVersion)
def remove_library_version(sender, instance, **kwargs):
    from .large_files import forget
    from .library_storage import schedule_removal

    schedule_removal(instance)
    forget(instance)


class LabComputation(models.Model):
    """Project-owned artifacts. The origin UUID is private to the submitting researcher."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(LibraryVersion, on_delete=models.CASCADE)
    comparison_source = models.ForeignKey(
        LibraryVersion, on_delete=models.CASCADE, null=True, related_name="+"
    )
    confirmation_source = models.ForeignKey(
        LibraryVersion, on_delete=models.CASCADE, null=True, related_name="+"
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    origin = models.UUIDField(unique=True)
    discovery_run = models.OneToOneField(
        "self", null=True, on_delete=models.CASCADE, related_name="validation_run"
    )
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    state = models.CharField(max_length=20, default="queued", db_index=True)
    note = models.CharField(max_length=240, blank=True)
    plan = models.JSONField()
    # Exact projected JSON strings, kept out of history responses.
    inputs = models.JSONField()
    transfer = models.BinaryField(default=bytes, editable=False)
    results = models.JSONField(default=list)
    events = models.JSONField(default=list)
    attempt = models.PositiveSmallIntegerField(default=0)
    dispatched = models.DateTimeField(null=True)
    acknowledged = models.BooleanField(default=False)


class Preference(models.Model):
    """What one person chose for themselves. No row means every default."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, primary_key=True, on_delete=models.CASCADE
    )
    # Offer to write and run a program when no built-in method fits.
    generated_code = models.BooleanField(default=True)
    # Read open-access papers whole when a question searches the literature.
    whole_papers = models.BooleanField(default=True)


class OpenArticle(models.Model):
    """The text of one open-access article, kept once for everyone and only while it is used.

    It has no link to the questions that read it. An answer keeps the passages that it cites.
    """

    pmcid = models.CharField(max_length=16, primary_key=True)
    service = models.CharField(max_length=20)
    fetched = models.DateTimeField()
    used = models.DateTimeField(db_index=True)
    content = models.JSONField()


class PublicDataset(models.Model):
    """The record of one public study, kept once for everyone and only while it is used.

    It has no link to the people or questions that looked at it.
    """

    accession = models.CharField(max_length=64, primary_key=True)
    # Set while someone waits for a new reading, and by the worker that does it.
    asked = models.DateTimeField(null=True, db_index=True)
    claimed = models.DateTimeField(null=True)
    fetched = models.DateTimeField(null=True)
    used = models.DateTimeField(default=timezone.now, db_index=True)
    # Why the study could not be read, as a short key.
    problem = models.CharField(max_length=20, blank=True, default="")
    content = models.JSONField(null=True)


class StudyList(models.Model):
    """All studies of one public collection, fetched from it about once a week and searched here."""

    kind = models.CharField(max_length=20, primary_key=True)
    content = models.JSONField(default=list)
    fetched = models.DateTimeField(null=True)
    used = models.DateTimeField(default=timezone.now)
    # The last time that a new list was asked for, and by whom it is being fetched.
    tried = models.DateTimeField(default=timezone.now)
    claimed = models.DateTimeField(null=True)


class DatasetCopy(models.Model):
    """A public study on its way to Files. The worker copies, checks and saves it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    project = models.ForeignKey(Project, null=True, on_delete=models.CASCADE)
    lab = models.ForeignKey(Lab, null=True, on_delete=models.CASCADE)
    folder = models.CharField(max_length=200)
    accession = models.CharField(max_length=64)
    # The genes to save from a tumor study.
    genes = models.JSONField(default=list)
    title = models.CharField(max_length=500, blank=True, default="")
    # Who asked for it. Their access is checked again before anything is saved.
    uploader = models.PositiveBigIntegerField()
    # "waiting", "ready" or "failed". A claimed copy is being worked on.
    state = models.CharField(max_length=10, default="waiting", db_index=True)
    stage = models.CharField(max_length=20, blank=True, default="")
    done = models.PositiveBigIntegerField(default=0)
    size = models.PositiveBigIntegerField(default=0)
    problem = models.CharField(max_length=400, blank=True, default="")
    claimed = models.DateTimeField(null=True)
    tries = models.PositiveSmallIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)
    finished = models.DateTimeField(null=True, db_index=True)
    # The saved files, and what a person should know about them.
    result = models.JSONField(null=True)

    class Meta:
        constraints = [one_space("one_dataset_copy_scope")]


class StudyRecord(models.Model):
    """What one person decided about their research in a project. Findings stay in the chats."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    project = models.ForeignKey(Project, on_delete=models.CASCADE)
    # Questions that the person wants to ask, and suggested ones that they dismissed.
    added = models.JSONField(default=list)
    dismissed = models.JSONField(default=list)
    # Answers that new tasks don't read, by the question that gave them, with a reason.
    aside = models.JSONField(default=dict)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "project"], name="one_study_record")
        ]


class CodeInput(models.Model):
    """A file sent to the server for generated code. Removed after a day."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    lab = models.ForeignKey(Lab, null=True, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    name = models.CharField(max_length=120)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    # Row count and column names with types. No values.
    profile = models.JSONField()
    # The library version it was copied from, if any.
    version = models.UUIDField(null=True)
    # Empty for a stored file that a worker fetches by itself.
    data = models.BinaryField(editable=False)


class CodeRun(models.Model):
    """One attempt at one generated program. A repair is a new run."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # The lab whose workers run it. A question from chat can belong to another workspace.
    lab = models.ForeignKey(Lab, on_delete=models.CASCADE)
    # Empty for runs an administrator submits, and after the chat is deleted.
    turn = models.ForeignKey(Turn, null=True, related_name="code_runs", on_delete=models.SET_NULL)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    started = models.DateTimeField(null=True)
    finished = models.DateTimeField(null=True)
    state = models.CharField(max_length=20, default="queued", db_index=True)
    note = models.CharField(max_length=240, blank=True)
    language = models.CharField(max_length=8)
    program = models.TextField()
    # Input names, sizes and digests, the time limit and the worker assignment.
    plan = models.JSONField()
    # Packed inputs. Cleared as soon as the run ends.
    transfer = models.BinaryField(default=bytes, editable=False)
    # Compressed, checked reply with logs and output files.
    output = models.BinaryField(default=bytes, editable=False)


class LabMethod(models.Model):
    """A saved program that runs again without a model. A changed program is a new method."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Empty for a method that one person keeps in their own workspace.
    lab = models.ForeignKey(Lab, null=True, related_name="methods", on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, related_name="+", on_delete=models.SET_NULL
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, related_name="+", on_delete=models.SET_NULL
    )
    # Names stay readable after an account is removed.
    author_name = models.CharField(max_length=150)
    reviewer_name = models.CharField(max_length=150, blank=True)
    decided = models.DateTimeField(null=True)
    review_note = models.CharField(max_length=500, blank=True)
    # own, proposed, approved, declined or retired
    state = models.CharField(max_length=12, db_index=True)
    version = models.PositiveIntegerField(default=1)
    replaces = models.ForeignKey("self", null=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=100)
    about = models.CharField(max_length=600)
    question = models.CharField(max_length=600)
    language = models.CharField(max_length=8)
    program = models.TextField()
    # File names, columns with their types, and the values that the program names.
    inputs = models.JSONField()
    # Synthetic files, the planted answer and the result the program gave for them.
    example = models.JSONField()
    # Analysis images that reproduced the example.
    images = models.JSONField(default=list)
    # Which model wrote the program and how its first answer was checked. No data.
    origin = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created"]


class ComputeAgent(models.Model):
    """One enrolled installation and its durable single-job inbox."""

    lab = models.ForeignKey(Lab, on_delete=models.CASCADE)
    alias = models.SlugField(max_length=48)
    token_hash = models.CharField(max_length=64, unique=True)
    installation = models.CharField(max_length=64, blank=True)
    image = models.CharField(max_length=71)
    gpu = models.BooleanField(default=False)
    enabled = models.BooleanField(default=True)
    seen = models.DateTimeField(null=True)
    gpu_free = models.BooleanField(default=False)
    multipart = models.BooleanField(default=False)
    last_assigned = models.DateTimeField(null=True)
    run = models.OneToOneField(LabComputation, null=True, on_delete=models.SET_NULL)
    code_run = models.OneToOneField(CodeRun, null=True, on_delete=models.SET_NULL)
    # The image for generated programs, as last reported by this worker.
    code_image = models.CharField(max_length=71, blank=True)
    # Room for the stored files of one job, in bytes. Zero for a worker that can't fetch them.
    file_space = models.PositiveBigIntegerField(default=0)
    # Checksums of the files that it keeps, as last reported.
    files = models.JSONField(default=list)
    # Its image for programs can open single-cell files. An older image lacks the packages.
    cells = models.BooleanField(default=False)
    # A file was deleted, so the worker has to compare its copies with what is still stored.
    recheck = models.BooleanField(default=False)
    key = models.CharField(max_length=32, blank=True)
    phase = models.CharField(max_length=16, blank=True)
    output = models.BinaryField(default=bytes)
    # Workers added on the Workers page. Others are registered with a policy file.
    managed = models.BooleanField(default=False)
    paused = models.BooleanField(default=False)
    # An update is ready to install, so the worker finishes its job and takes no other.
    draining = models.BooleanField(default=False)
    code_hash = models.CharField(max_length=64, blank=True)
    code_expires = models.DateTimeField(null=True)
    step = models.CharField(max_length=200, blank=True)
    step_at = models.DateTimeField(null=True)
    failed = models.BooleanField(default=False)
    ready = models.DateTimeField(null=True)
    # What the administrator chose, and what the machine reported about itself.
    setup = models.JSONField(default=dict)
    facts = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("lab", "alias"),
                condition=models.Q(enabled=True),
                name="unique_lab_agent",
            ),
            models.CheckConstraint(
                condition=models.Q(run=None) | models.Q(code_run=None), name="one_agent_job"
            ),
        ]
