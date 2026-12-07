"""Check the planner across many budgets and diets.

    python manage.py validate_plans

For each budget and diet it builds a week (without saving it) and reports
whether the week stayed within budget and how close it got to the calorie
and protein goals.
"""

from django.core.management.base import BaseCommand

from foods.models import Diet
from planner.engine import BudgetTooLow, Planner

BUDGETS = [500, 700, 1000, 1500, 2000, 3000]


class Command(BaseCommand):
    help = "Run the planner over several budget ranges and diets and report how well plans meet their targets."

    def add_arguments(self, parser):
        parser.add_argument("--calories", type=int, default=2000)
        parser.add_argument("--protein", type=int, default=60)

    def handle(self, *args, **options):
        calories, protein = options["calories"], options["protein"]
        self.stdout.write(f"Targets: {calories} kcal and {protein} g protein per day\n")
        self.stdout.write(f"{'budget':>7} {'diet':<7} {'cost':>6} {'kcal/day':>9} {'protein/day':>12}  result")

        runs = planned = within_budget = met = 0
        for budget in BUDGETS:
            for diet in Diet.values:
                runs += 1
                try:
                    result = Planner(budget, calories, protein, diet, seed=7).run()
                except BudgetTooLow:
                    self.stdout.write(f"{budget:>7} {diet:<7} {'-':>6} {'-':>9} {'-':>12}  budget too low")
                    continue
                planned += 1
                cost = sum(float(i.food.price) * i.servings for i in result.items)
                kcal = sum(i.food.calories * i.servings for i in result.items) / 7
                prot = sum(i.food.protein * i.servings for i in result.items) / 7
                within_budget += cost <= budget + 0.01
                met += result.targets_met
                status = "targets met" if result.targets_met else "relaxed: " + "; ".join(result.warnings)
                self.stdout.write(f"{budget:>7} {diet:<7} {cost:>6.0f} {kcal:>9.0f} {prot:>12.1f}  {status}")

        self.stdout.write(
            self.style.SUCCESS(f"\n{runs} runs · {planned} plans built · {within_budget} within budget · "
                f"{met} met calorie and protein targets")
        )
