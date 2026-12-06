from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name="Run",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False,
                                          auto_created=True, verbose_name="ID")),
                ("ledger_hash", models.CharField(max_length=64)),
                ("provider_hash", models.CharField(max_length=64)),
                ("findings", models.JSONField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"constraints": [
                models.UniqueConstraint(fields=("ledger_hash", "provider_hash"),
                                        name="unique_import_pair")
            ]},
        ),
    ]
