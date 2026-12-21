from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("register", "0014_company_invitation_activity")]

    operations = [
        migrations.AddField(
            model_name="company",
            name="approval_mode",
            field=models.CharField(
                choices=[("solo", "Self-confirmation"), ("two_step", "Two-step approval")],
                default="solo",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="document",
            name="approval_state",
            field=models.CharField(
                choices=[
                    ("draft", "Needs confirmation"), ("pending", "Awaiting approval"),
                    ("confirmed", "Self-confirmed"), ("approved", "Approved"), ("excluded", "Excluded"),
                ],
                default="draft",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="review",
            name="action",
            field=models.CharField(
                blank=True,
                choices=[
                    ("saved", "Saved corrections"), ("costing", "Purchase cost saved"),
                    ("submitted", "Submitted for approval"), ("confirmed", "Self-confirmed"),
                    ("approved", "Approved"), ("returned", "Returned for review"),
                    ("withdrawn", "Submission withdrawn"), ("excluded", "Excluded from accounting"),
                    ("reopened", "Opened a new revision"),
                ],
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="review",
            name="approval_mode",
            field=models.CharField(
                blank=True,
                choices=[("solo", "Self-confirmation"), ("two_step", "Two-step approval")],
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="review",
            name="revision",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="platformauditevent",
            name="action",
            field=models.CharField(
                choices=[
                    ("bootstrap", "Designated system owner"), ("grant_admin", "Granted admin"),
                    ("revoke_admin", "Revoked admin"), ("lock", "Locked account"),
                    ("unlock", "Unlocked account"), ("transfer", "Transferred company ownership"),
                    ("archive_company", "Archived company"), ("restore_company", "Restored company"),
                    ("remove_company", "Removed company"), ("company_role", "Changed company role"),
                    ("approve_join", "Approved join request"), ("decline_join", "Declined join request"),
                    ("request_join", "Submitted join request"), ("create_company", "Created company"),
                    ("rename_company", "Renamed company"), ("member_limit", "Changed member limit"),
                    ("issue_co_code", "Issued company creation code"), ("issue_invite", "Generated company invitation"),
                    ("invoice_policy", "Changed invoice approval mode"),
                ],
                max_length=16,
            ),
        ),
    ]
