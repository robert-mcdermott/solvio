import uuid

from django.conf import settings
from django.db import models


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=100)
    instructions = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=1)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated"]


class Paper(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="papers")
    fingerprint = models.CharField(max_length=64)
    source = models.JSONField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            models.UniqueConstraint(fields=["project", "fingerprint"], name="unique_project_paper")
        ]


class Conversation(models.Model):
    project = models.ForeignKey(
        Project, null=True, on_delete=models.SET_NULL, related_name="threads"
    )
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated"]


class Turn(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    thread = models.ForeignKey(Conversation, related_name="turns", on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    question = models.TextField()
    attachment = models.JSONField(null=True)
    # Retain provenance even if the project is removed or the chat is moved.
    project_origin = models.UUIDField(null=True)
    project_context = models.JSONField(default=dict)
    mode = models.CharField(max_length=16)
    provider = models.CharField(max_length=40)
    model = models.CharField(max_length=256)
    route = models.CharField(max_length=64, default="default")
    route_fingerprint = models.CharField(max_length=64, blank=True)
    reasoning = models.CharField(max_length=16, default="default")
    tools = models.JSONField(default=list)
    plan = models.JSONField(default=dict)
    review = models.JSONField(default=list)
    status = models.CharField(max_length=16, default="running")
    started = models.DateTimeField(null=True)
    stage = models.CharField(max_length=100, default="Queued")
    answer = models.TextField(blank=True)
    sources = models.JSONField(default=list)
    searches = models.JSONField(default=list)
    notice = models.TextField(blank=True)

    class Meta:
        ordering = ["created"]
        constraints = [
            models.UniqueConstraint(
                fields=["thread"], condition=models.Q(status="running"), name="one_running_turn"
            )
        ]


class Bookmark(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.CharField(max_length=64)
    source = models.JSONField()
    saved = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-saved"]
        constraints = [models.UniqueConstraint(fields=["owner", "key"], name="unique_saved_record")]
