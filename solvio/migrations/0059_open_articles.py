from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("solvio", "0058_saved_results"),
    ]

    operations = [
        migrations.CreateModel(
            name="OpenArticle",
            fields=[
                (
                    "pmcid",
                    models.CharField(max_length=16, primary_key=True, serialize=False),
                ),
                ("service", models.CharField(max_length=20)),
                ("fetched", models.DateTimeField()),
                ("used", models.DateTimeField(db_index=True)),
                ("content", models.JSONField()),
            ],
        ),
        migrations.AddField(
            model_name="preference",
            name="whole_papers",
            field=models.BooleanField(default=True),
        ),
    ]
