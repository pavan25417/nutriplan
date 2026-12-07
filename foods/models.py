from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

NUTRIENT_FIELDS = ["calories", "protein", "fat", "carbs", "sodium", "sugar"]


class Diet(models.TextChoices):
    VEGAN = "vegan", "Vegan"
    VEG = "veg", "Vegetarian"
    EGG = "egg", "Eggetarian"
    NONVEG = "nonveg", "Non-vegetarian"


# Which food diets each user preference may eat.
ALLOWED_DIETS = {
    Diet.VEGAN: [Diet.VEGAN],
    Diet.VEG: [Diet.VEGAN, Diet.VEG],
    Diet.EGG: [Diet.VEGAN, Diet.VEG, Diet.EGG],
    Diet.NONVEG: [Diet.VEGAN, Diet.VEG, Diet.EGG, Diet.NONVEG],
}


class Category(models.TextChoices):
    BREAKFAST = "breakfast", "Breakfast"
    MAIN = "main", "Main dish"
    SIDE = "side", "Side"
    SNACK = "snack", "Snack / drink"


def value_score(calories, protein, sugar, sodium, price) -> float:
    """Nutrition points per ₹10 for one serving.

    Points: 10 g of protein = 1 point, 200 kcal = 1 point. Sugar above 10 g
    and sodium above 400 mg take points away. Dividing by price gives
    "how much nutrition you get for your money", which the planner uses to
    prefer good-value foods.
    """
    if not price or price <= 0:
        return 0.0
    points = protein / 10 + calories / 200
    points -= max(0.0, sugar - 10) / 10
    points -= max(0.0, sodium - 400) / 400
    return round(max(points, 0.0) / float(price) * 10, 3)


class Food(models.Model):
    name = models.CharField(max_length=120, unique=True)
    category = models.CharField(max_length=10, choices=Category.choices)
    diet = models.CharField(max_length=6, choices=Diet.choices)
    serving = models.CharField(max_length=60, help_text="What one serving is, e.g. '1 cup (150 g)'.")
    price = models.DecimalField(
        "price per serving (₹)", max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )

    # Nutrients for one serving. Leave them empty and the model fills them in.
    calories = models.FloatField(null=True, blank=True)
    protein = models.FloatField("protein (g)", null=True, blank=True)
    fat = models.FloatField("fat (g)", null=True, blank=True)
    carbs = models.FloatField("carbs (g)", null=True, blank=True)
    sodium = models.FloatField("sodium (mg)", null=True, blank=True)
    sugar = models.FloatField("sugar (g)", null=True, blank=True)

    nutrients_predicted = models.BooleanField(
        default=False, help_text="True when the ML model estimated the nutrients."
    )
    score = models.FloatField(default=0, editable=False, help_text="Nutrition points per ₹10.")
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score", "name"]
        indexes = [models.Index(fields=["diet", "category", "is_active"])]

    def __str__(self) -> str:
        return self.name

    def missing_nutrients(self) -> bool:
        return any(getattr(self, f) is None for f in NUTRIENT_FIELDS)

    def fill_missing_nutrients(self) -> None:
        """Ask the model for any nutrient that is empty."""
        from .ml import predict_nutrients

        prediction = predict_nutrients([f"{self.name}, {self.serving}"])[0]
        for field in NUTRIENT_FIELDS:
            if getattr(self, field) is None:
                setattr(self, field, prediction[field])
        self.nutrients_predicted = True

    def save(self, *args, **kwargs):
        if self.missing_nutrients():
            self.fill_missing_nutrients()
        self.score = value_score(self.calories, self.protein, self.sugar, self.sodium, self.price)
        super().save(*args, **kwargs)
