import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("solvio", "0059_open_articles"),
    ]

    operations = [
        migrations.CreateModel(
            name="LibraryPaper",
            fields=[
                (
                    "version",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        primary_key=True,
                        related_name="paper",
                        serialize=False,
                        to="solvio.libraryversion",
                    ),
                ),
                ("state", models.CharField(db_index=True, default="waiting", max_length=10)),
                ("problem", models.CharField(blank=True, default="", max_length=20)),
                ("claimed", models.DateTimeField(null=True)),
                ("tries", models.PositiveSmallIntegerField(default=0)),
                ("reader", models.PositiveSmallIntegerField(default=0)),
                ("title", models.CharField(blank=True, default="", max_length=500)),
                (
                    "doi",
                    models.CharField(blank=True, db_index=True, default="", max_length=200),
                ),
                ("pages", models.PositiveIntegerField(null=True)),
                ("content", models.JSONField(null=True)),
                ("citation", models.JSONField(null=True)),
                ("checked", models.DateTimeField(null=True)),
            ],
        ),
    ]
