from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from foods.models import Diet, Food
from planner.models import MealPlan, PlanItem

User = get_user_model()


class FoodSerializer(serializers.ModelSerializer):
    class Meta:
        model = Food
        fields = [
            "id", "name", "category", "diet", "serving", "price",
            "calories", "protein", "fat", "carbs", "sodium", "sugar",
            "nutrients_predicted", "score", "is_active",
        ]
        read_only_fields = ["nutrients_predicted", "score"]
        # Nutrients may be left out; the model then fills them in on save.
        extra_kwargs = {f: {"required": False} for f in ["calories", "protein", "fat", "carbs", "sodium", "sugar"]}


class PlanItemSerializer(serializers.ModelSerializer):
    food = serializers.CharField(source="food.name")
    food_id = serializers.IntegerField()
    cost = serializers.DecimalField(max_digits=9, decimal_places=2, read_only=True)

    class Meta:
        model = PlanItem
        fields = ["day", "slot", "food_id", "food", "servings", "unit_price", "cost"]


class MealPlanSerializer(serializers.ModelSerializer):
    items = PlanItemSerializer(many=True, read_only=True)
    warnings = serializers.ListField(source="warning_list", read_only=True)

    class Meta:
        model = MealPlan
        fields = [
            "public_id", "created_at",
            "weekly_budget", "calorie_goal", "protein_goal", "diet",
            "total_cost", "total_calories", "total_protein", "total_fat",
            "total_carbs", "total_sodium", "total_sugar",
            "avg_calories", "avg_protein", "targets_met", "warnings", "items",
        ]
        read_only_fields = [
            "public_id", "created_at", "total_cost", "total_calories", "total_protein",
            "total_fat", "total_carbs", "total_sodium", "total_sugar", "targets_met",
        ]


class PlanRequestSerializer(serializers.ModelSerializer):
    """Input for POST /api/plans/ — just the user's goals."""

    diet = serializers.ChoiceField(choices=Diet.choices, default=Diet.VEG)

    class Meta:
        model = MealPlan
        fields = ["weekly_budget", "calorie_goal", "protein_goal", "diet"]


class UserSerializer(serializers.ModelSerializer):
    plan_count = serializers.IntegerField(source="plans.count", read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "date_joined", "plan_count"]
        read_only_fields = ["id", "date_joined"]


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    class Meta:
        model = User
        fields = ["username", "email", "password"]

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class EstimateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
