from decimal import Decimal

from django.db import transaction

from .engine import Planner
from .models import MealPlan, PlanItem


@transaction.atomic
def create_plan(*, user, weekly_budget, calorie_goal, protein_goal, diet, seed=None) -> MealPlan:
    """Run the planner and save the plan with its items and weekly totals.

    Raises planner.engine.BudgetTooLow if the budget cannot buy a week of meals.
    """
    result = Planner(weekly_budget, calorie_goal, protein_goal, diet, seed=seed).run()

    plan = MealPlan.objects.create(
        user=user if user and user.is_authenticated else None,
        weekly_budget=weekly_budget,
        calorie_goal=calorie_goal,
        protein_goal=protein_goal,
        diet=diet,
        targets_met=result.targets_met,
        warnings="\n".join(result.warnings),
    )

    items = [
        PlanItem(plan=plan, day=i.day, slot=i.slot, food=i.food, servings=i.servings, unit_price=i.food.price)
        for i in result.items
    ]
    PlanItem.objects.bulk_create(items)

    plan.total_cost = sum((item.cost for item in items), Decimal("0"))
    for field in ["calories", "protein", "fat", "carbs", "sodium", "sugar"]:
        setattr(plan, f"total_{field}", round(sum(item.nutrient(field) for item in items), 1))
    plan.save()
    return plan
