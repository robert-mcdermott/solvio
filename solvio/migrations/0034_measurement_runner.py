from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("solvio", "0033_runner_events"),
    ]

    operations = [
        migrations.AlterField(
            model_name="runnerevent",
            name="runner",
            field=models.CharField(
                choices=[
                    ("personal", "Week 8 fatigue"),
                    ("project", "Differential abundance"),
                    ("measurement", "Project measurements"),
                ],
                max_length=12,
            ),
        ),
    ]
