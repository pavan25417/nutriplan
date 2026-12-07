import csv
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from foods.models import NUTRIENT_FIELDS, Food


class Command(BaseCommand):
    help = "Load the food catalogue from a CSV file. Safe to run again: it updates foods by name."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=str(Path(settings.BASE_DIR) / "data" / "foods_india.csv"))

    @transaction.atomic
    def handle(self, *args, **options):
        created = updated = 0
        with open(options["file"], newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                values = {
                    "category": row["category"],
                    "diet": row["diet"],
                    "serving": row["serving"],
                    "price": Decimal(row["price"]),
                }
                # An empty nutrient cell stays None, and Food.save() asks the model.
                for field in NUTRIENT_FIELDS:
                    values[field] = float(row[field]) if row.get(field) else None
                values["nutrients_predicted"] = False

                food = Food.objects.filter(name=row["name"]).first()
                if food is None:
                    food = Food(name=row["name"])
                    created += 1
                else:
                    updated += 1
                for key, value in values.items():
                    setattr(food, key, value)
                food.save()

        if options["verbosity"]:
            self.stdout.write(self.style.SUCCESS(f"Foods created: {created}, updated: {updated}"))
