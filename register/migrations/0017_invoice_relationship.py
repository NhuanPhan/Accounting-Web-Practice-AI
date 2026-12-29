import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("register", "0016_invoice_classification"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="InvoiceRelationship",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("replacement", "Replacement invoice"),
                                                   ("adjustment", "Adjustment invoice")], max_length=11)),
                ("note", models.CharField(max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL,
                                           to=settings.AUTH_USER_MODEL)),
                ("original_review", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                     related_name="incoming_relationships", to="register.review")),
                ("related_review", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                    related_name="outgoing_relationships", to="register.review")),
            ],
            options={
                "ordering": ["-pk"],
                "constraints": [
                    models.UniqueConstraint(fields=("original_review", "related_review"),
                                            name="unique_invoice_relationship_reviews"),
                    models.CheckConstraint(condition=~models.Q(original_review=models.F("related_review")),
                                           name="invoice_relationship_distinct_reviews"),
                ],
            },
        ),
    ]
