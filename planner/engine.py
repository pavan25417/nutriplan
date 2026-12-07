"""The meal planner.

For each of the 7 days it solves a small integer linear program (ILP):

    choose how many servings (0, 1 or 2) of each food to put in each meal

    so that  - the day costs no more than the day's share of the budget
             - calories land within ±10% of the goal
             - protein reaches the goal
             - every meal has food in it, and lunch and dinner each have
               exactly one main dish

    and the total "value score" (nutrition per rupee, see foods.models)
    is as high as possible, with a penalty for repeating foods.

If a day cannot meet every rule (usually because the budget is too small),
the planner relaxes the rules one step at a time and records a warning, so
the user always gets a plan and can see what had to give.
"""

from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from foods.models import ALLOWED_DIETS, Category, Food

from .models import SLOT_ORDER, Slot

DAYS = 7

# Which food categories may go into each meal.
SLOT_CATEGORIES = {
    Slot.BREAKFAST: {Category.BREAKFAST},
    Slot.LUNCH: {Category.MAIN, Category.SIDE},
    Slot.SNACK: {Category.SNACK},
    Slot.DINNER: {Category.MAIN, Category.SIDE},
}
# Min and max number of servings in each meal.
SLOT_SERVINGS = {
    Slot.BREAKFAST: (1, 2),
    Slot.LUNCH: (1, 3),
    Slot.SNACK: (1, 2),
    Slot.DINNER: (1, 3),
}

# WHO advises under 2,000 mg sodium a day; home-cooked Indian food is salty,
# so the planner aims for 2,300 mg and only goes over when the budget forces it.
SODIUM_LIMIT = 2300
REPEAT_PENALTY = 1.5  # score taken off per earlier use of a food this week
NOISE = 0.4  # small random bonus so two plans with the same inputs differ

# Rule sets, strictest first. The planner uses the first one that works.
LEVELS = [
    {"cal_low": 0.90, "cal_high": 1.10, "protein": 1.0, "ban_yesterday_mains": True, "note": None},
    {"cal_low": 0.90, "cal_high": 1.10, "protein": 1.0, "ban_yesterday_mains": False, "note": None},
    {"cal_low": 0.90, "cal_high": 1.10, "protein": 0.8, "ban_yesterday_mains": False,
     "note": "protein lowered to 80% of the goal to fit the budget"},
    {"cal_low": 0.80, "cal_high": 1.15, "protein": 0.0, "ban_yesterday_mains": False,
     "note": "protein goal dropped and calories allowed 80–115% of the goal to fit the budget"},
    {"cal_low": 0.00, "cal_high": 1.15, "protein": 0.0, "ban_yesterday_mains": False,
     "note": "only the budget could be met; calories and protein are below goal"},
]


class BudgetTooLow(Exception):
    """Even the cheapest set of meals costs more than the budget."""


@dataclass
class PlannedItem:
    day: int
    slot: str
    food: Food
    servings: int


@dataclass
class PlanResult:
    items: list[PlannedItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def targets_met(self) -> bool:
        return not self.warnings


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Planner:
    def __init__(self, weekly_budget, calorie_goal, protein_goal, diet, foods=None, seed=None):
        self.weekly_budget = Decimal(weekly_budget)
        self.calorie_goal = float(calorie_goal)
        self.protein_goal = float(protein_goal)
        self.rng = np.random.default_rng(seed)

        if foods is None:
            foods = Food.objects.filter(is_active=True, diet__in=ALLOWED_DIETS[diet])
        self.foods = list(foods)
        if not self.foods:
            raise ValueError("No foods in the catalogue match this diet.")

        # One decision variable per (food, meal) pair the food is allowed in.
        self.variables = [
            (i, slot)
            for slot in SLOT_ORDER
            for i, food in enumerate(self.foods)
            if food.category in SLOT_CATEGORIES[slot]
        ]
        self.price = np.array([float(self.foods[i].price) for i, _ in self.variables])
        self.calories = np.array([self.foods[i].calories for i, _ in self.variables])
        self.protein = np.array([self.foods[i].protein for i, _ in self.variables])
        self.sodium = np.array([self.foods[i].sodium for i, _ in self.variables])
        self.score = np.array([self.foods[i].score for i, _ in self.variables])
        self.is_main = np.array([self.foods[i].category == Category.MAIN for i, _ in self.variables])

    # ------------------------------------------------------------------ #
    def cheapest_day(self) -> float:
        """Cost of the cheapest day that still fills every meal."""
        total = 0.0
        for slot in SLOT_ORDER:
            if slot in (Slot.LUNCH, Slot.DINNER):
                prices = [float(f.price) for f in self.foods if f.category == Category.MAIN]
            else:
                prices = [float(f.price) for f in self.foods if f.category in SLOT_CATEGORIES[slot]]
            total += min(prices) if prices else 0
        return total

    def _solve_day(self, budget: float, level: dict, sodium_cap, used: Counter, yesterday_mains: set):
        n = len(self.variables)
        rows, lows, highs = [], [], []

        def add(row, low, high):
            rows.append(row)
            lows.append(low)
            highs.append(high)

        add(self.price, 0, budget)
        add(self.calories, level["cal_low"] * self.calorie_goal, level["cal_high"] * self.calorie_goal)
        add(self.protein, level["protein"] * self.protein_goal, np.inf)
        if sodium_cap is not None:
            add(self.sodium, 0, sodium_cap)

        for slot in SLOT_ORDER:
            in_slot = np.array([s == slot for _, s in self.variables], dtype=float)
            low, high = SLOT_SERVINGS[slot]
            add(in_slot, low, high)
            if slot in (Slot.LUNCH, Slot.DINNER):
                add(in_slot * self.is_main, 1, 1)  # exactly one main dish

        # A food at most twice a day, and a main dish at most once a day.
        for i, food in enumerate(self.foods):
            uses = np.array([j == i for j, _ in self.variables], dtype=float)
            if uses.any():
                add(uses, 0, 1 if food.category == Category.MAIN else 2)

        # Only sides (rotis, rice, curd...) may take 2 servings in one meal.
        upper = np.array([2.0 if self.foods[i].category == Category.SIDE else 1.0 for i, _ in self.variables])
        if level["ban_yesterday_mains"]:
            for k, (i, _) in enumerate(self.variables):
                if self.foods[i].pk in yesterday_mains:
                    upper[k] = 0

        penalty = np.array([REPEAT_PENALTY * used[self.foods[i].pk] for i, _ in self.variables])
        noise = self.rng.uniform(0, NOISE, size=n)
        # milp minimises, so negate the value we want to maximise.
        objective = -(self.score + noise - penalty)

        result = milp(
            c=objective,
            constraints=LinearConstraint(np.vstack(rows), lows, highs),
            integrality=np.ones(n),
            bounds=Bounds(np.zeros(n), upper),
            options={"time_limit": 5},
        )
        if not result.success or result.x is None:
            return None
        return np.round(result.x).astype(int)

    # ------------------------------------------------------------------ #
    def run(self) -> PlanResult:
        minimum = self.cheapest_day() * DAYS
        if float(self.weekly_budget) < minimum:
            raise BudgetTooLow(
                f"The cheapest possible week with this diet costs about ₹{minimum:,.0f}. "
                f"Raise the budget to at least that."
            )

        plan = PlanResult()
        used: Counter = Counter()
        yesterday_mains: set = set()
        remaining = float(self.weekly_budget)
        relaxed_days: dict[str, list[int]] = {}

        for day in range(1, DAYS + 1):
            # Each day gets an equal share of what is left, so money saved
            # on cheap days rolls over to later days.
            budget = remaining / (DAYS - day + 1)
            # Try each rule set, first with the sodium cap and then without it.
            x = None
            attempts = [(level, cap) for level in LEVELS for cap in (SODIUM_LIMIT, None)]
            for level, cap in attempts:
                x = self._solve_day(budget, level, cap, used, yesterday_mains)
                if x is not None:
                    if level["note"]:
                        relaxed_days.setdefault(level["note"], []).append(day)
                    if cap is None:
                        relaxed_days.setdefault(f"sodium went above {SODIUM_LIMIT:,} mg", []).append(day)
                    break
            if x is None:
                raise BudgetTooLow(f"Could not fit day {day} into ₹{budget:,.0f}. Raise the budget.")

            yesterday_mains = set()
            for k, servings in enumerate(x):
                if servings <= 0:
                    continue
                i, slot = self.variables[k]
                food = self.foods[i]
                plan.items.append(PlannedItem(day=day, slot=slot, food=food, servings=int(servings)))
                used[food.pk] += 1
                if food.category == Category.MAIN:
                    yesterday_mains.add(food.pk)
                remaining -= float(food.price) * int(servings)

        for note, days in relaxed_days.items():
            label = "Day" if len(days) == 1 else "Days"
            plan.warnings.append(f"{label} {', '.join(map(str, days))}: {note}.")
        return plan
