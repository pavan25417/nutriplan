from django import forms

from .models import MealPlan


class PlanForm(forms.ModelForm):
    class Meta:
        model = MealPlan
        fields = ["weekly_budget", "calorie_goal", "protein_goal", "diet"]
        widgets = {
            "weekly_budget": forms.NumberInput(attrs={"step": "50", "placeholder": "1500"}),
            "calorie_goal": forms.NumberInput(attrs={"step": "50", "placeholder": "2000"}),
            "protein_goal": forms.NumberInput(attrs={"step": "5", "placeholder": "60"}),
        }
        help_texts = {
            "weekly_budget": "For 7 days of breakfast, lunch, snack and dinner.",
            "protein_goal": "About 0.8–1.2 g per kg of body weight.",
        }


class EstimateForm(forms.Form):
    name = forms.CharField(
        label="Food and serving",
        max_length=200,
        widget=forms.TextInput(attrs={"placeholder": "e.g. paneer butter masala, 1 bowl"}),
    )
