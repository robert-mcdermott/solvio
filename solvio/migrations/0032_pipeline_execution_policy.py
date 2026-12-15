import django.core.validators
from django.db import migrations, models


def seed_policy(apps, schema_editor):
    model = apps.get_model("solvio", "PipelineExecutionPolicy")
    model.objects.using(schema_editor.connection.alias).create(pk=1)


class Migration(migrations.Migration):
    dependencies = [
        ("solvio", "0031_pipeline_policy"),
    ]

    operations = [
        migrations.CreateModel(
            name="PipelineExecutionPolicy",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "personal_limit",
                    models.PositiveSmallIntegerField(
                        default=1,
                        help_text="Set 0 to pause new launches, or 1–100 to allow that many attempts. The runner’s --max-runs ceiling still applies.",
                        validators=[django.core.validators.MaxValueValidator(100)],
                        verbose_name="Personal attempts per runner startup",
                    ),
                ),
                (
                    "personal_minutes",
                    models.PositiveSmallIntegerField(
                        default=30,
                        help_text="Allow 1–30 minutes from plan creation to launch. Each attempt requires a new review and separate confirmation.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(30),
                        ],
                        verbose_name="Personal review window (minutes)",
                    ),
                ),
                (
                    "project_paused",
                    models.BooleanField(
                        default=False,
                        help_text="Keep reviews, readiness checks and recovery available. Existing jobs can finish.",
                        verbose_name="Pause new project launches",
                    ),
                ),
                ("updated", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name_plural": "Pipeline execution policy",
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            ("id", 1),
                            ("personal_limit__lte", 100),
                            ("personal_minutes__range", (1, 30)),
                        ),
                        name="valid_pipeline_execution_policy",
                    )
                ],
            },
        ),
        migrations.RunPython(seed_policy, migrations.RunPython.noop),
    ]
