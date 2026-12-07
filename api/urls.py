from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("foods", views.FoodViewSet, basename="food")
router.register("plans", views.MealPlanViewSet, basename="plan")

urlpatterns = [
    path("", include(router.urls)),
    path("auth/register/", views.RegisterView.as_view(), name="api-register"),
    path("auth/token/", obtain_auth_token, name="api-token"),
    path("users/me/", views.MeView.as_view(), name="api-me"),
    path("estimate/", views.estimate_nutrients, name="api-estimate"),
]
