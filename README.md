# NutriPlan: Budget-Based Diet Planner

**Live:** https://nutriplan-7tsz.onrender.com (free hosting, so the first visit after a quiet spell takes about 30 seconds to wake up)

NutriPlan builds a 7-day Indian meal plan from four inputs: a **weekly food budget**, a **daily calorie goal**, a **daily protein goal** and a **diet** (vegan, vegetarian, eggetarian or non-vegetarian). Every plan shows what each day costs and how much of each nutrient it gives.

**Stack:** Django 5.2 · Django REST Framework · PostgreSQL (Neon) · scikit-learn · SciPy · Docker Compose · Gunicorn + WhiteNoise · hosted on Render

## What it does

- **Web app (Django templates).** Fill in a form and get a 7-day plan. Each meal (breakfast, lunch, snack, dinner) lists its cost, and each day lists its calories and protein. Sign up to save plans under **My plans**.
- **Meal planner (integer linear programming).** For each day, SciPy's `milp` chooses servings of foods so the day stays within budget, calories land within ±10% of the goal, protein reaches the goal and sodium stays under 2,300 mg. It also prefers foods with the most nutrition per rupee and avoids repeating yesterday's main dish. If the budget is too small, it relaxes the goals one step at a time and tells you what it gave up.
- **ML nutrient model (scikit-learn).** It predicts 6 nutrients (calories, protein, fat, carbs, sodium, sugar) from a food's name and serving. The app uses it in two places:
  1. When an admin adds a food without nutrients, the model fills them in. The food gets an "ML estimate" tag.
  2. The **Nutrient estimator** page and `POST /api/estimate/` let you try it on any food.
- **Food catalogue.** 82 common Indian foods with price per serving, managed in the Django admin and ranked by a *value score*: nutrition points per ₹10.
- **REST API (DRF).** Token authentication, viewsets and serializers for users, foods and saved plans.

## The ML model

| | |
|---|---|
| Data | MyFitnessPal food-diary dataset: 587,186 diary rows (user-days), flattened to 880,076 food entries |
| Cleaning (Pandas) | Drop rows with missing nutrients or impossible values. Drop rows whose calories don't match 4×carbs + 4×protein + 9×fat (within 25%). Merge repeated foods into one row each by median, so no food is in both the train and test sets. Result: 235,555 entries and 86,288 unique foods. |
| Features | TF-IDF of words (1–2 grams) plus TF-IDF of character 3–5 grams of the food name and serving |
| Model | Ridge regression with 6 outputs, trained on `log(1 + value)` because nutrient values are very skewed |
| Split | 80/20 by unique food (69,030 train / 17,258 test) |

Test results on foods the model never saw (`ml/artifacts/metrics.json`):

| Nutrient | MAE | Baseline MAE (always guess the median) | R² |
|---|---|---|---|
| Calories | 58.7 kcal | 103.4 | 0.56 |
| Protein | 3.7 g | 7.1 | 0.58 |
| Fat | 3.1 g | 5.4 | 0.49 |
| Carbs | 7.8 g | 14.0 | 0.49 |
| Sodium | 157 mg | 201 | 0.10 |
| Sugar | 7.8 g | 9.6 | 0.09 |

**Limits.** A food's name alone says a lot about calories and macronutrients, but little about sodium and sugar. The data is mostly packaged American food, so the model underestimates Indian dishes (it guesses about 74 kcal for "masala dosa"). That is why the 82 foods in the catalogue use reference nutrient values, and the model only fills in foods added without them. To improve it, the next step is training on Indian food data (IFCT 2017).

Retrain with:

```bash
python ml/train.py --data data/mfp_foods_cleaned.csv
```

The 84 MB training CSV is not in the repo. It comes from the public MyFitnessPal food-diary dataset (Weber & Achananuparp, 2016).

## How the planner works

```
for each of the 7 days:
    daily budget = money left / days left          (savings roll forward)
    variables     = servings of each food in each meal (0, 1, or 2 for sides)
    rules         = cost ≤ daily budget
                    0.9 × calorie goal ≤ calories ≤ 1.1 × calorie goal
                    protein ≥ protein goal
                    sodium ≤ 2,300 mg
                    1–2 items at breakfast and snack, 1–3 at lunch and dinner
                    exactly one main dish at lunch and at dinner
                    no main dish from yesterday
    maximise      = Σ value score − 1.5 × (times the food was already used this week)
    if no solution: relax the rules step by step and record a warning
```

`python manage.py validate_plans` checks the planner at budgets from ₹500 to ₹3,000 a week for every diet. With goals of 2,000 kcal and 60 g protein, every budget from ₹1,000 up meets both goals for all four diets. ₹700 stays within budget with relaxed goals, and ₹500 is rejected as too low.

## API

| Method | Endpoint | Auth | What it does |
|---|---|---|---|
| POST | `/api/auth/register/` | — | Create a user, returns a token |
| POST | `/api/auth/token/` | — | Exchange username and password for a token |
| GET, PATCH | `/api/users/me/` | Token | Your profile |
| GET | `/api/foods/?diet=veg&category=main&search=dal` | — | Food catalogue (staff can POST, PUT and DELETE) |
| GET, POST | `/api/plans/` | Token | List your plans, or POST goals to create a plan |
| GET, DELETE | `/api/plans/<id>/` | Token | One of your plans |
| POST | `/api/estimate/` | — | `{"name": "boiled egg, 1 large"}` returns predicted nutrients |

```bash
curl -X POST localhost:8000/api/auth/register/ -H 'Content-Type: application/json' \
     -d '{"username":"asha","password":"<a strong password>"}'
curl -X POST localhost:8000/api/plans/ -H "Authorization: Token <token>" -H 'Content-Type: application/json' \
     -d '{"weekly_budget":"1500","calorie_goal":2000,"protein_goal":60,"diet":"veg"}'
```

## Run it

**With Docker (PostgreSQL):**

```bash
docker compose up --build
# open http://localhost:8000
docker compose exec web python manage.py createsuperuser   # for /admin
```

**With Neon (cloud PostgreSQL):** `neon init` links the project and writes `DATABASE_URL` to `.env.local`, which is git-ignored. Django loads that file automatically, so `python manage.py runserver` then uses Neon. Tests always use a local SQLite file.

**Without Docker (SQLite, for development):**

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate && python manage.py load_foods
python manage.py runserver
```

**Tests** (41 tests covering models, the ML model, the planner, views and the API):

```bash
python manage.py test
```

## Project layout

```
config/     settings (from environment variables), URLs
foods/      Food model, value score, admin, ML model loader, load_foods command
planner/    MealPlan + PlanItem models, ILP engine, plan service, web views, validate_plans command
api/        DRF serializers, viewsets, token auth
accounts/   sign-up view
ml/         train.py and the saved model + metrics
data/       foods_india.csv (catalogue)
```

## Notes

Food prices are typical 2026 home-cooking costs per serving in India. Catalogue nutrients are reference values for a typical home recipe. Both are estimates, so this isn't medical advice.
