from django.core.management.base import BaseCommand, CommandError

from ...administration.company_removal import remove_queued_company_files


class Command(BaseCommand):
    help = "Retry removing files queued by permanent company removal."

    def handle(self, *args, **options):
        remaining = remove_queued_company_files()
        if remaining:
            raise CommandError(f"{remaining} company files are still queued for removal.")
        self.stdout.write(self.style.SUCCESS("No company files remain queued for removal."))
