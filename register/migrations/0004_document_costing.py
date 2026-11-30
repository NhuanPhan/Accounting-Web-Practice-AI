from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("register", "0003_company_group_by_supplier_company_include_source_tax_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="document",
            name="costing",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
