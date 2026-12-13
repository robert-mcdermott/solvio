from django.db import migrations, models


def create_profile(apps, schema_editor):
    apps.get_model("solvio", "Branding").objects.using(schema_editor.connection.alias).create(pk=1)


class Migration(migrations.Migration):
    dependencies = [
        ("solvio", "0020_paper_evidence"),
    ]

    operations = [
        migrations.CreateModel(
            name="Branding",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("organization", models.CharField(blank=True, max_length=60)),
                (
                    "palette",
                    models.CharField(
                        choices=[
                            ("teal", "Solvio teal"),
                            ("blue", "Cobalt"),
                            ("violet", "Violet"),
                            ("rust", "Copper"),
                        ],
                        default="teal",
                        max_length=16,
                    ),
                ),
                ("light_accent", models.CharField(blank=True, max_length=7)),
                ("dark_accent", models.CharField(blank=True, max_length=7)),
                ("light_logo", models.BinaryField(blank=True, default=bytes)),
                ("dark_logo", models.BinaryField(blank=True, default=bytes)),
                ("updated", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name_plural": "Organization branding",
                "constraints": [
                    models.CheckConstraint(condition=models.Q(("id", 1)), name="one_brand_profile")
                ],
            },
        ),
        migrations.RunPython(create_profile, migrations.RunPython.noop),
    ]
