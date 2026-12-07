from django.db.models import Q
from rest_framework import generics, mixins, permissions, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from foods.ml import predict_nutrients
from foods.models import Category, Diet, Food
from planner.engine import BudgetTooLow
from planner.models import MealPlan
from planner.services import create_plan

from .serializers import (
    EstimateSerializer,
    FoodSerializer,
    MealPlanSerializer,
    PlanRequestSerializer,
    RegisterSerializer,
    UserSerializer,
)


class IsStaffOrReadOnly(permissions.BasePermission):
    """Anyone can read the catalogue; only staff can change it."""

    def has_permission(self, request, view):
        return request.method in permissions.SAFE_METHODS or bool(request.user and request.user.is_staff)


class FoodViewSet(viewsets.ModelViewSet):
    """The food catalogue. Filters: ?diet=veg&category=main&search=dal"""

    serializer_class = FoodSerializer
    permission_classes = [IsStaffOrReadOnly]

    def get_queryset(self):
        foods = Food.objects.all() if self.request.user.is_staff else Food.objects.filter(is_active=True)
        params = self.request.query_params
        if params.get("diet") in Diet.values:
            foods = foods.filter(diet=params["diet"])
        if params.get("category") in Category.values:
            foods = foods.filter(category=params["category"])
        if params.get("search"):
            foods = foods.filter(Q(name__icontains=params["search"]) | Q(serving__icontains=params["search"]))
        return foods


class MealPlanViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Your saved plans. POST your goals to generate a new 7-day plan."""

    permission_classes = [permissions.IsAuthenticated]
    lookup_field = "public_id"

    def get_queryset(self):
        # Users only ever see their own plans.
        return MealPlan.objects.filter(user=self.request.user).prefetch_related("items__food")

    def get_serializer_class(self):
        return PlanRequestSerializer if self.action == "create" else MealPlanSerializer

    def create(self, request, *args, **kwargs):
        goals = PlanRequestSerializer(data=request.data)
        goals.is_valid(raise_exception=True)
        try:
            plan = create_plan(user=request.user, **goals.validated_data)
        except BudgetTooLow as error:
            return Response({"weekly_budget": [str(error)]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(MealPlanSerializer(plan).data, status=status.HTTP_201_CREATED)


class RegisterView(generics.CreateAPIView):
    """Create an account and get an API token back."""

    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AnonRateThrottle]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"user": UserSerializer(user).data, "token": token.key}, status=status.HTTP_201_CREATED)


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes([AnonRateThrottle])
def estimate_nutrients(request):
    """Ask the ML model for the nutrients of any food name."""
    serializer = EstimateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    name = serializer.validated_data["name"]
    return Response({"name": name, "per_serving": predict_nutrients([name])[0]})
