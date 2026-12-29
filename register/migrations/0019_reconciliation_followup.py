import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("register", "0018_workbook_mapping"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReconciliationFollowUp",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("position", models.PositiveIntegerField()),
                ("status", models.CharField(
                    choices=[("open", "Open"), ("in_progress", "In progress"), ("resolved", "Resolved")],
                    default="open", max_length=11,
                )),
                ("revision", models.PositiveIntegerField(default=0)),
                ("assignee", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    to=settings.AUTH_USER_MODEL,
                )),
                ("run", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="follow_ups",
                    to="register.reconciliationrun",
                )),
            ],
            options={
                "constraints": [models.UniqueConstraint(
                    fields=("run", "position"), name="reconcile_follow_up_position_unique",
                )],
            },
        ),
        migrations.CreateModel(
            name="ReconciliationFollowUpEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("actor_name", models.CharField(max_length=150)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("before_status", models.CharField(
                    choices=[("open", "Open"), ("in_progress", "In progress"), ("resolved", "Resolved")], max_length=11,
                )),
                ("after_status", models.CharField(
                    choices=[("open", "Open"), ("in_progress", "In progress"), ("resolved", "Resolved")], max_length=11,
                )),
                ("before_assignee", models.CharField(blank=True, max_length=150)),
                ("after_assignee", models.CharField(blank=True, max_length=150)),
                ("note", models.CharField(max_length=500)),
                ("actor", models.ForeignKey(
                    null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL,
                )),
                ("follow_up", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="events",
                    to="register.reconciliationfollowup",
                )),
            ],
            options={"ordering": ["-created_at", "-pk"]},
        ),
    ]
