import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse

from foods.models import Diet, Food


class Slot(models.TextChoices):
    BREAKFAST = "breakfast", "Breakfast"
    LUNCH = "lunch", "Lunch"
    SNACK = "snack", "Snack"
    DINNER = "dinner", "Dinner"


SLOT_ORDER = [Slot.BREAKFAST, Slot.LUNCH, Slot.SNACK, Slot.DINNER]


class MealPlan(models.Model):
    # Anyone can make a plan; signed-in users also see it under "My plans".
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="plans"
    )
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    # What the user asked for
    weekly_budget = models.DecimalField(
        "weekly budget (₹)", max_digits=8, decimal_places=2,
        validators=[MinValueValidator(Decimal("200")), MaxValueValidator(Decimal("50000"))],
    )
    calorie_goal = models.PositiveIntegerField(
        "calories per day", validators=[MinValueValidator(1000), MaxValueValidator(4500)]
    )
    protein_goal = models.PositiveIntegerField(
        "protein per day (g)", validators=[MinValueValidator(20), MaxValueValidator(250)]
    )
    diet = models.CharField(max_length=6, choices=Diet.choices, default=Diet.VEG)

    # What the planner produced
    total_cost = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    total_calories = models.FloatField(default=0)
    total_protein = models.FloatField(default=0)
    total_fat = models.FloatField(default=0)
    total_carbs = models.FloatField(default=0)
    total_sodium = models.FloatField(default=0)
    total_sugar = models.FloatField(default=0)
    targets_met = models.BooleanField(default=True)
    warnings = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"₹{self.weekly_budget}/week, {self.calorie_goal} kcal, {self.protein_goal} g protein"

    def get_absolute_url(self) -> str:
        return reverse("planner:plan_detail", args=[self.public_id])

    @property
    def avg_calories(self) -> float:
        return round(self.total_calories / 7)

    @property
    def avg_protein(self) -> float:
        return round(self.total_protein / 7, 1)

    @property
    def budget_left(self) -> Decimal:
        return self.weekly_budget - self.total_cost

    def warning_list(self) -> list[str]:
        return [w for w in self.warnings.splitlines() if w]


class PlanItem(models.Model):
    plan = models.ForeignKey(MealPlan, on_delete=models.CASCADE, related_name="items")
    day = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(7)])
    slot = models.CharField(max_length=10, choices=Slot.choices)
    food = models.ForeignKey(Food, on_delete=models.PROTECT, related_name="+")
    servings = models.PositiveSmallIntegerField(default=1)
    # Price is copied at planning time so old plans keep their cost if prices change.
    unit_price = models.DecimalField(max_digits=7, decimal_places=2)

    class Meta:
        ordering = ["day", "slot", "id"]

    def __str__(self) -> str:
        return f"Day {self.day} {self.slot}: {self.servings} x {self.food}"

    @property
    def cost(self) -> Decimal:
        return self.unit_price * self.servings

    def nutrient(self, field: str) -> float:
        return (getattr(self.food, field) or 0) * self.servings
