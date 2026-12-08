import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from foods.ml import predict_nutrients
from foods.models import Category, Diet, Food

from .engine import BudgetTooLow
from .forms import EstimateForm, PlanForm
from .models import SLOT_ORDER, MealPlan
from .services import create_plan


def home(request):
    form = PlanForm(request.POST or None, initial={"weekly_budget": 1500, "calorie_goal": 2000, "protein_goal": 60})
    if request.method == "POST" and form.is_valid():
        try:
            plan = create_plan(user=request.user, **form.cleaned_data)
        except BudgetTooLow as error:
            form.add_error("weekly_budget", str(error))
        else:
            return redirect(plan)
    return render(request, "planner/home.html", {"form": form, "food_count": Food.objects.filter(is_active=True).count()})


def plan_detail(request, public_id):
    plan = get_object_or_404(MealPlan, public_id=public_id)
    items = list(plan.items.select_related("food"))

    days = []
    for day in range(1, 8):
        day_items = [i for i in items if i.day == day]
        days.append(
            {
                "number": day,
                "meals": [
                    {"label": slot.label, "items": [i for i in day_items if i.slot == slot]} for slot in SLOT_ORDER
                ],
                "cost": sum(i.cost for i in day_items),
                "calories": round(sum(i.nutrient("calories") for i in day_items)),
                "protein": round(sum(i.nutrient("protein") for i in day_items)),
            }
        )

    # The same plan turned sideways for the menu chart: one row per meal, one cell per day
    chart = [
        {"label": slot.label, "cells": [day["meals"][n]["items"] for day in days]}
        for n, slot in enumerate(SLOT_ORDER)
    ]

    context = {
        "plan": plan,
        "days": days,
        "chart": chart,
        "is_owner": request.user.is_authenticated and plan.user_id == request.user.id,
        "calorie_pct": round(plan.avg_calories / plan.calorie_goal * 100),
        "protein_pct": round(plan.avg_protein / plan.protein_goal * 100),
        "budget_pct": round(plan.total_cost / plan.weekly_budget * 100),
    }
    return render(request, "planner/plan_detail.html", context)


@login_required
def my_plans(request):
    return render(request, "planner/my_plans.html", {"plans": request.user.plans.all()})


@login_required
@require_POST
def delete_plan(request, public_id):
    plan = get_object_or_404(MealPlan, public_id=public_id)
    if plan.user_id != request.user.id:
        raise Http404
    plan.delete()
    messages.success(request, "Plan deleted.")
    return redirect("planner:my_plans")


def food_list(request):
    foods = Food.objects.filter(is_active=True)
    query = request.GET.get("q", "").strip()
    diet = request.GET.get("diet", "")
    category = request.GET.get("category", "")
    if query:
        foods = foods.filter(Q(name__icontains=query) | Q(serving__icontains=query))
    if diet in Diet.values:
        foods = foods.filter(diet=diet)
    if category in Category.values:
        foods = foods.filter(category=category)
    context = {
        "foods": foods,
        "query": query,
        "diet": diet,
        "category": category,
        "diets": Diet.choices,
        "categories": Category.choices,
    }
    return render(request, "planner/food_list.html", context)


def estimate(request):
    """Try the ML model: type any food, get its estimated nutrients."""
    form = EstimateForm(request.GET or None)
    prediction = None
    if form.is_valid():
        prediction = predict_nutrients([form.cleaned_data["name"]])[0]
    metrics_file = settings.NUTRIENT_MODEL_PATH.parent / "metrics.json"
    metrics = json.loads(metrics_file.read_text()) if metrics_file.exists() else None
    return render(request, "planner/estimate.html", {"form": form, "prediction": prediction, "metrics": metrics})
