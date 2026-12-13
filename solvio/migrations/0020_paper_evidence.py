from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("solvio", "0019_project_artifacts"),
    ]

    operations = [
        migrations.AddField(
            model_name="paper",
            name="evidence_version",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="paper",
            name="extraction",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
