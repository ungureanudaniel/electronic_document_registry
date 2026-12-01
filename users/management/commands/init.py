# documents/management/commands/init_park.py
from django.core.management.base import BaseCommand
from categories.models import DocCategory
from users.models import Profile


class Command(BaseCommand):
    help = "Initialize park registry settings and base document categories"

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True, help="Official park/institution name")
        parser.add_argument("--cui", default="", help="Fiscal code (CUI/CIF)")
        parser.add_argument("--address", default="", help="Registered address")

    def handle(self, *args, **options):
        settings_obj = getattr(Profile, "get_solo")()
        settings_obj.institution_name = options["name"]
        if options["cui"]:
            settings_obj.fiscal_code = options["cui"]
        if options["address"]:
            settings_obj.address = options["address"]
        settings_obj.save()

        DocCategory.objects.get_or_create(
            name="Rapoarte și Situații",
            defaults={"description": "Rapoarte generate din registrul de corespondență"},
        )

        self.stdout.write(self.style.SUCCESS(f"Initialized registry for: {settings_obj.institution_name}"))