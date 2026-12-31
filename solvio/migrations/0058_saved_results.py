from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("solvio", "0057_single_cell_workers"),
    ]

    operations = [
        migrations.AddField(
            model_name="libraryversion",
            name="origin",
            field=models.JSONField(null=True),
        ),
    ]
