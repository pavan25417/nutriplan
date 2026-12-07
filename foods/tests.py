from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase

from .ml import predict_nutrients
from .models import Food, value_score


def make_food(name, category="main", diet="vegan", price="30", **nutrients):
    values = {"calories": 400, "protein": 15, "fat": 8, "carbs": 60, "sodium": 500, "sugar": 3}
    values.update(nutrients)
    return Food.objects.create(name=name, category=category, diet=diet, serving="1 plate", price=Decimal(price), **values)


class ValueScoreTests(TestCase):
    def test_more_protein_per_rupee_scores_higher(self):
        cheap = value_score(calories=200, protein=10, sugar=0, sodium=0, price=10)
        pricey = value_score(calories=200, protein=10, sugar=0, sodium=0, price=40)
        self.assertGreater(cheap, pricey)

    def test_sugar_and_sodium_take_points_away(self):
        plain = value_score(calories=200, protein=10, sugar=5, sodium=300, price=20)
        sweet_salty = value_score(calories=200, protein=10, sugar=30, sodium=1200, price=20)
        self.assertLess(sweet_salty, plain)

    def test_score_never_negative_and_zero_price_is_safe(self):
        self.assertEqual(value_score(calories=10, protein=0, sugar=80, sodium=5000, price=10), 0)
        self.assertEqual(value_score(calories=100, protein=5, sugar=0, sodium=0, price=0), 0)


class FoodModelTests(TestCase):
    def test_score_is_saved(self):
        food = make_food("Dal rice")
        self.assertGreater(food.score, 0)

    def test_missing_nutrients_are_filled_by_the_model(self):
        food = Food.objects.create(
            name="Chicken breast grilled", category="main", diet="nonveg", serving="150 g", price=Decimal("90")
        )
        self.assertTrue(food.nutrients_predicted)
        for field in ["calories", "protein", "fat", "carbs", "sodium", "sugar"]:
            self.assertIsNotNone(getattr(food, field))
        self.assertGreater(food.protein, 10)

    def test_given_nutrients_are_kept(self):
        food = make_food("Idli", calories=123)
        self.assertEqual(food.calories, 123)
        self.assertFalse(food.nutrients_predicted)


class ModelInferenceTests(TestCase):
    def test_predicts_six_non_negative_nutrients(self):
        result = predict_nutrients(["banana, 1 medium", "whole milk, 1 cup"])
        self.assertEqual(len(result), 2)
        for row in result:
            self.assertEqual(set(row), {"calories", "protein", "fat", "carbs", "sodium", "sugar"})
            self.assertTrue(all(v >= 0 for v in row.values()))

    def test_predictions_make_sense(self):
        oil, cucumber = predict_nutrients(["olive oil, 1 tbsp", "cucumber, 1 cup sliced"])
        self.assertGreater(oil["fat"], cucumber["fat"])
        chicken, apple = predict_nutrients(["chicken breast, 6 oz", "apple, 1 medium"])
        self.assertGreater(chicken["protein"], apple["protein"])


class LoadFoodsCommandTests(TestCase):
    def test_loads_catalogue_and_is_repeatable(self):
        call_command("load_foods", verbosity=0)
        count = Food.objects.count()
        self.assertGreater(count, 50)
        call_command("load_foods", verbosity=0)
        self.assertEqual(Food.objects.count(), count)
