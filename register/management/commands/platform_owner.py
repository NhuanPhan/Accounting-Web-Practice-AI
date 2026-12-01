from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from ...administration.services import audit_account_change
from ...models import PlatformAccess, PlatformAuditEvent


class Command(BaseCommand):
    help = "Show the system owner's username or designate the first owner."

    def add_arguments(self, parser):
        parser.add_argument("username", nargs="?")

    def handle(self, *args, **options):
        username = options["username"]
        if username is None:
            owner = PlatformAccess.objects.filter(role=PlatformAccess.Role.OWNER).select_related("user").first()
            self.stdout.write(owner.user.username if owner else "No system owner has been designated.")
            return
        try:
            self.designate(username)
        except IntegrityError as error:
            raise CommandError("The system owner could not be designated. Run platform_owner to check its status.") from error
        self.stdout.write(self.style.SUCCESS(f"System owner: {username}"))

    @transaction.atomic
    def designate(self, username):
        user_model = get_user_model()
        try:
            user = user_model.objects.select_for_update().get(username=username, is_active=True)
        except user_model.DoesNotExist as error:
            raise CommandError("Enter the exact username of an existing active account.") from error
        owner = PlatformAccess.objects.filter(role=PlatformAccess.Role.OWNER).first()
        if owner:
            if owner.user_id != user.pk:
                raise CommandError("A system owner has already been designated.")
            return
        access, _ = PlatformAccess.objects.get_or_create(user=user)
        previous = access.role
        access.role = PlatformAccess.Role.OWNER
        access.save(update_fields=["role"])
        audit_account_change(None, user, PlatformAuditEvent.Action.BOOTSTRAP, before=previous, after=access.role)
