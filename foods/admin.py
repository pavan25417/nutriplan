from django.contrib import admin, messages

from .models import NUTRIENT_FIELDS, Food


@admin.register(Food)
class FoodAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "diet", "price", "calories", "protein", "score", "nutrients_predicted", "is_active"]
    list_filter = ["category", "diet", "is_active", "nutrients_predicted"]
    list_editable = ["price", "is_active"]
    search_fields = ["name"]
    readonly_fields = ["score", "nutrients_predicted", "updated_at"]
    actions = ["re_predict_nutrients"]
    fieldsets = [
        (None, {"fields": ["name", "category", "diet", "serving", "price", "is_active"]}),
        (
            "Nutrients per serving",
            {
                "fields": [*NUTRIENT_FIELDS, "nutrients_predicted"],
                "description": "Leave these empty to let the ML model estimate them from the name.",
            },
        ),
        ("Ranking", {"fields": ["score", "updated_at"]}),
    ]

    @admin.action(description="Re-estimate nutrients with the ML model")
    def re_predict_nutrients(self, request, queryset):
        for food in queryset:
            for field in NUTRIENT_FIELDS:
                setattr(food, field, None)
            food.save()
        self.message_user(request, f"Re-estimated {queryset.count()} foods.", messages.SUCCESS)
