import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("solvio", "0032_pipeline_execution_policy"),
    ]

    operations = [
        migrations.CreateModel(
            name="RunnerEvent",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("created", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "runner",
                    models.CharField(
                        choices=[
                            ("personal", "Week 8 fatigue"),
                            ("project", "Differential abundance"),
                        ],
                        max_length=12,
                    ),
                ),
                (
                    "outcome",
                    models.CharField(
                        choices=[
                            ("review", "Review only"),
                            ("checked", "Checks passed"),
                            ("blocked", "Blocked"),
                            ("queued", "Launch queued"),
                            ("reconnect", "Reconnect requested"),
                            ("verified", "Verified"),
                            ("recovered", "Recovered"),
                            ("failed", "Failed"),
                            ("interrupted", "Interrupted"),
                            ("stopped", "Stopped"),
                        ],
                        max_length=12,
                    ),
                ),
                ("reason", models.CharField(blank=True, max_length=24)),
                ("reference", models.CharField(blank=True, max_length=10)),
                ("attempt", models.PositiveSmallIntegerField(null=True)),
                ("tasks", models.PositiveSmallIntegerField(null=True)),
                ("elapsed_ms", models.PositiveIntegerField(null=True)),
                ("cpu_ms", models.PositiveIntegerField(null=True)),
                ("peak_mib", models.PositiveIntegerField(null=True)),
            ],
            options={
                "verbose_name_plural": "Runner dashboard",
                "ordering": ["-created", "-id"],
            },
        ),
    ]
