from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from foods.models import Food

from .engine import SODIUM_LIMIT, BudgetTooLow, Planner
from .models import MealPlan
from .services import create_plan


class PlannerEngineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_foods", verbosity=0)

    def totals(self, result):
        cost = sum(float(i.food.price) * i.servings for i in result.items)
        kcal = sum(i.food.calories * i.servings for i in result.items) / 7
        protein = sum(i.food.protein * i.servings for i in result.items) / 7
        return cost, kcal, protein

    def test_week_stays_within_budget_and_hits_targets(self):
        result = Planner(1500, 2000, 60, "veg", seed=1).run()
        cost, kcal, protein = self.totals(result)
        self.assertLessEqual(cost, 1500)
        self.assertGreaterEqual(kcal, 1800)
        self.assertLessEqual(kcal, 2200)
        self.assertGreaterEqual(protein, 60)
        self.assertTrue(result.targets_met)

    def test_every_day_has_all_four_meals_and_two_mains(self):
        result = Planner(1500, 2000, 60, "nonveg", seed=2).run()
        for day in range(1, 8):
            slots = {i.slot for i in result.items if i.day == day}
            self.assertEqual(slots, {"breakfast", "lunch", "snack", "dinner"})
            mains = [i for i in result.items if i.day == day and i.food.category == "main"]
            self.assertEqual(len(mains), 2)

    def test_diet_is_respected(self):
        for diet, allowed in [("vegan", {"vegan"}), ("veg", {"vegan", "veg"}), ("egg", {"vegan", "veg", "egg"})]:
            result = Planner(1500, 2000, 60, diet, seed=3).run()
            self.assertTrue({i.food.diet for i in result.items} <= allowed, diet)

    def test_daily_sodium_stays_under_the_cap_when_budget_allows(self):
        result = Planner(1500, 2000, 60, "veg", seed=6).run()
        for day in range(1, 8):
            sodium = sum(i.food.sodium * i.servings for i in result.items if i.day == day)
            self.assertLessEqual(sodium, SODIUM_LIMIT + 0.5)

    def test_tight_budget_relaxes_goals_with_a_warning(self):
        result = Planner(700, 2000, 60, "veg", seed=4).run()
        cost, _, _ = self.totals(result)
        self.assertLessEqual(cost, 700)
        self.assertFalse(result.targets_met)
        self.assertTrue(result.warnings)

    def test_impossible_budget_raises(self):
        with self.assertRaises(BudgetTooLow):
            Planner(200, 2000, 60, "veg").run()

    def test_same_main_is_not_repeated_on_back_to_back_days(self):
        result = Planner(1500, 2000, 60, "veg", seed=5).run()
        for day in range(1, 7):
            today = {i.food.pk for i in result.items if i.day == day and i.food.category == "main"}
            tomorrow = {i.food.pk for i in result.items if i.day == day + 1 and i.food.category == "main"}
            self.assertFalse(today & tomorrow)


class CreatePlanServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_foods", verbosity=0)

    def test_saves_plan_with_items_and_totals(self):
        plan = create_plan(user=None, weekly_budget=Decimal("1200"), calorie_goal=2000, protein_goal=60, diet="veg", seed=1)
        items = list(plan.items.all())
        self.assertTrue(items)
        self.assertEqual(plan.total_cost, sum(i.cost for i in items))
        self.assertLessEqual(plan.total_cost, Decimal("1200"))
        self.assertAlmostEqual(plan.total_protein, sum(i.nutrient("protein") for i in items), places=0)

    def test_old_plans_keep_their_price_when_food_price_changes(self):
        plan = create_plan(user=None, weekly_budget=Decimal("1200"), calorie_goal=2000, protein_goal=60, diet="veg", seed=1)
        item = plan.items.first()
        old_price = item.unit_price
        Food.objects.filter(pk=item.food_id).update(price=old_price * 3)
        item.refresh_from_db()
        self.assertEqual(item.unit_price, old_price)


class PlannerViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_foods", verbosity=0)
        cls.user = get_user_model().objects.create_user("asha", password="a-long-test-pass-91")

    def plan_data(self, **overrides):
        data = {"weekly_budget": "1500", "calorie_goal": "2000", "protein_goal": "60", "diet": "veg"}
        data.update(overrides)
        return data

    def test_home_page_loads(self):
        response = self.client.get(reverse("planner:home"))
        self.assertContains(response, "Build my week of meals")

    def test_submitting_the_form_makes_a_plan_and_shows_it(self):
        response = self.client.post(reverse("planner:home"), self.plan_data(), follow=True)
        self.assertEqual(MealPlan.objects.count(), 1)
        self.assertContains(response, "Your week of meals")
        self.assertContains(response, "Day 7")

    def test_too_low_budget_shows_an_error(self):
        response = self.client.post(reverse("planner:home"), self.plan_data(weekly_budget="250"))
        self.assertEqual(MealPlan.objects.count(), 0)
        self.assertContains(response, "Raise the budget")

    def test_invalid_goals_are_rejected(self):
        response = self.client.post(reverse("planner:home"), self.plan_data(calorie_goal="200"))
        self.assertEqual(MealPlan.objects.count(), 0)
        self.assertEqual(response.status_code, 200)

    def test_signed_in_plans_are_saved_to_the_user(self):
        self.client.force_login(self.user)
        self.client.post(reverse("planner:home"), self.plan_data())
        response = self.client.get(reverse("planner:my_plans"))
        self.assertEqual(self.user.plans.count(), 1)
        self.assertContains(response, "₹1,500")

    def test_only_the_owner_can_delete(self):
        plan = create_plan(user=self.user, weekly_budget=Decimal("1500"), calorie_goal=2000, protein_goal=60, diet="veg")
        other = get_user_model().objects.create_user("ravi", password="a-long-test-pass-92")
        self.client.force_login(other)
        response = self.client.post(reverse("planner:delete_plan", args=[plan.public_id]))
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.user)
        self.client.post(reverse("planner:delete_plan", args=[plan.public_id]))
        self.assertFalse(MealPlan.objects.exists())

    def test_my_plans_needs_login(self):
        response = self.client.get(reverse("planner:my_plans"))
        self.assertEqual(response.status_code, 302)

    def test_food_list_and_filter(self):
        response = self.client.get(reverse("planner:food_list"), {"diet": "nonveg"})
        self.assertContains(response, "Chicken")
        self.assertNotContains(response, "Rajma chawal")

    def test_estimator_page(self):
        response = self.client.get(reverse("planner:estimate"), {"name": "boiled egg, 1 large"})
        self.assertContains(response, "Calories")
        self.assertContains(response, "How close does it get?")
