from django.urls import path

from . import views

app_name = "planner"

urlpatterns = [
    path("", views.home, name="home"),
    path("plans/", views.my_plans, name="my_plans"),
    path("plans/<uuid:public_id>/", views.plan_detail, name="plan_detail"),
    path("plans/<uuid:public_id>/delete/", views.delete_plan, name="delete_plan"),
    path("foods/", views.food_list, name="food_list"),
    path("estimate/", views.estimate, name="estimate"),
]
