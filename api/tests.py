from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.cache import cache
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from foods.models import Food
from planner.models import MealPlan

User = get_user_model()

PLAN_GOALS = {"weekly_budget": "1500", "calorie_goal": 2000, "protein_goal": 60, "diet": "veg"}


class ApiTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_foods", verbosity=0)
        cls.user = User.objects.create_user("asha", password="a-long-test-pass-91")
        cls.token = Token.objects.create(user=cls.user)

    def setUp(self):
        cache.clear()  # reset throttling between tests

    def auth(self, token=None):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {(token or self.token).key}")


class AuthApiTests(ApiTestCase):
    def test_register_returns_a_token(self):
        response = self.client.post("/api/auth/register/", {"username": "ravi", "password": "a-long-test-pass-92"})
        self.assertEqual(response.status_code, 201)
        self.assertTrue(Token.objects.filter(key=response.data["token"], user__username="ravi").exists())

    def test_register_rejects_weak_password(self):
        response = self.client.post("/api/auth/register/", {"username": "ravi", "password": "123"})
        self.assertEqual(response.status_code, 400)

    def test_obtain_token_with_password(self):
        response = self.client.post("/api/auth/token/", {"username": "asha", "password": "a-long-test-pass-91"})
        self.assertEqual(response.data["token"], self.token.key)

    def test_me(self):
        self.assertEqual(self.client.get("/api/users/me/").status_code, 401)
        self.auth()
        self.assertEqual(self.client.get("/api/users/me/").data["username"], "asha")


class FoodApiTests(ApiTestCase):
    def test_anyone_can_list_and_filter_foods(self):
        response = self.client.get("/api/foods/", {"diet": "vegan", "category": "snack"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["results"])
        self.assertTrue(all(f["diet"] == "vegan" and f["category"] == "snack" for f in response.data["results"]))

    def test_regular_users_cannot_change_foods(self):
        self.auth()
        response = self.client.post("/api/foods/", {"name": "x", "category": "snack", "diet": "veg", "serving": "1", "price": "5"})
        self.assertEqual(response.status_code, 403)

    def test_staff_can_add_food_and_model_fills_nutrients(self):
        staff = User.objects.create_user("admin1", password="a-long-test-pass-93", is_staff=True)
        self.auth(Token.objects.create(user=staff))
        response = self.client.post(
            "/api/foods/",
            {"name": "Peanut butter sandwich", "category": "snack", "diet": "vegan", "serving": "1 sandwich", "price": "25"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["nutrients_predicted"])
        self.assertGreater(response.data["calories"], 0)


class PlanApiTests(ApiTestCase):
    def test_plans_need_a_token(self):
        self.assertEqual(self.client.post("/api/plans/", PLAN_GOALS).status_code, 401)

    def test_create_plan(self):
        self.auth()
        response = self.client.post("/api/plans/", PLAN_GOALS)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len({i["day"] for i in response.data["items"]}), 7)
        self.assertLessEqual(float(response.data["total_cost"]), 1500)
        self.assertEqual(MealPlan.objects.get().user, self.user)

    def test_budget_too_low_is_a_400(self):
        self.auth()
        response = self.client.post("/api/plans/", {**PLAN_GOALS, "weekly_budget": "250"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("weekly_budget", response.data)

    def test_users_only_see_their_own_plans(self):
        self.auth()
        mine = self.client.post("/api/plans/", PLAN_GOALS).data["public_id"]
        other = User.objects.create_user("ravi", password="a-long-test-pass-92")
        self.auth(Token.objects.create(user=other))
        self.assertEqual(self.client.get("/api/plans/").data["count"], 0)
        self.assertEqual(self.client.get(f"/api/plans/{mine}/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/plans/{mine}/").status_code, 404)

    def test_delete_own_plan(self):
        self.auth()
        public_id = self.client.post("/api/plans/", PLAN_GOALS).data["public_id"]
        self.assertEqual(self.client.delete(f"/api/plans/{public_id}/").status_code, 204)
        self.assertFalse(MealPlan.objects.exists())


class EstimateApiTests(ApiTestCase):
    def test_estimate(self):
        response = self.client.post("/api/estimate/", {"name": "boiled egg, 1 large"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data["per_serving"]), {"calories", "protein", "fat", "carbs", "sodium", "sugar"})

    def test_estimate_needs_a_name(self):
        self.assertEqual(self.client.post("/api/estimate/", {}).status_code, 400)
