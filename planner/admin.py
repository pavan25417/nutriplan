from django.contrib import admin

from .models import MealPlan, PlanItem


class PlanItemInline(admin.TabularInline):
    model = PlanItem
    extra = 0
    raw_id_fields = ["food"]


@admin.register(MealPlan)
class MealPlanAdmin(admin.ModelAdmin):
    list_display = ["created_at", "user", "diet", "weekly_budget", "total_cost", "calorie_goal", "protein_goal", "targets_met"]
    list_filter = ["diet", "targets_met"]
    readonly_fields = ["public_id", "created_at"]
    inlines = [PlanItemInline]
