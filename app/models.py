from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator

MealType = Literal["breakfast", "lunch", "dinner", "snack"]
GenderType = Literal["male", "female"]
ActivityType = Literal["sedentary", "light", "moderate", "active", "very_active"]
GoalType = Literal["lose", "maintain", "gain"]


class NutritionItem(BaseModel):
    name: str
    ingredients: List[str] = Field(default_factory=list)
    weight_g: float = Field(ge=0)
    calories: float = Field(ge=0)
    calories_min: float = Field(ge=0)
    calories_max: float = Field(ge=0)
    protein_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    notes: str = ""
    confidence: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_calorie_bounds(self) -> "NutritionItem":
        if not (self.calories_min <= self.calories <= self.calories_max):
            raise ValueError(
                f"Некорректный диапазон калорий для '{self.name}': "
                f"{self.calories_min} <= {self.calories} <= {self.calories_max}"
            )
        return self


class EditableNutritionItem(BaseModel):
    name: str = Field(min_length=1)
    ingredients: List[str] = Field(default_factory=list)
    weight_g: float = Field(ge=0)
    calories: float = Field(ge=0)
    calories_min: Optional[float] = Field(default=None, ge=0)
    calories_max: Optional[float] = Field(default=None, ge=0)
    protein_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    notes: str = ""
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def normalize_bounds(self) -> "EditableNutritionItem":
        if self.calories_min is None or self.calories_min > self.calories:
            self.calories_min = self.calories
        if self.calories_max is None or self.calories_max < self.calories:
            self.calories_max = self.calories
        return self


class NutritionTotals(BaseModel):
    calories: float = Field(ge=0)
    protein_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)


class ClarifyingQuestion(BaseModel):
    text: str
    options: List[str] = Field(default_factory=list)


class AnalysisResponse(BaseModel):
    is_food: bool
    items: List[NutritionItem] = Field(default_factory=list)
    totals: Optional[NutritionTotals] = None
    questions: List[ClarifyingQuestion] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    goal_score: Optional[int] = Field(default=None, ge=1, le=10)
    goal_comment: str = ""

    @model_validator(mode="after")
    def ensure_totals(self) -> "AnalysisResponse":
        if self.is_food and self.totals is None:
            self.totals = NutritionTotals(
                calories=round(sum(i.calories for i in self.items), 1),
                protein_g=round(sum(i.protein_g for i in self.items), 1),
                fat_g=round(sum(i.fat_g for i in self.items), 1),
                carbs_g=round(sum(i.carbs_g for i in self.items), 1),
            )
        return self


class SaveMealRequest(BaseModel):
    date: Optional[str] = None
    meal_type: MealType = "lunch"
    comment: str = ""
    items: List[EditableNutritionItem]
    totals: Optional[NutritionTotals] = None
    warnings: List[str] = Field(default_factory=list)


class UpdateMealRequest(BaseModel):
    meal_type: Optional[MealType] = None
    comment: Optional[str] = None
    items: List[EditableNutritionItem]


class DailyGoalUpdate(BaseModel):
    daily_goal: int = Field(ge=500, le=10000)


class ProfileUpdate(BaseModel):
    height_cm: float = Field(ge=100, le=250)
    weight_kg: float = Field(ge=30, le=300)
    age: int = Field(ge=12, le=110)
    gender: GenderType
    activity: ActivityType
    goal: GoalType


class WaterAddRequest(BaseModel):
    date: Optional[str] = None
    amount_ml: int = Field(ge=-2000, le=5000)


class WeightLogRequest(BaseModel):
    date: Optional[str] = None
    weight_kg: float = Field(ge=30, le=300)


class FavoriteCreateRequest(BaseModel):
    name: str = Field(min_length=1)
    weight_g: float = Field(ge=0)
    calories: float = Field(ge=0)
    protein_g: float = Field(ge=0)
    fat_g: float = Field(ge=0)
    carbs_g: float = Field(ge=0)
    ingredients: List[str] = Field(default_factory=list)
    notes: str = ""


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=2000)


class AIChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    date: Optional[str] = None
    history: List[ChatMessage] = Field(default_factory=list)


class AIReviewRequest(BaseModel):
    period: Literal["day", "week"] = "day"
    date: Optional[str] = None


class AITextFoodRequest(BaseModel):
    text: str = Field(min_length=2, max_length=1000)


class AIMealPlanRequest(BaseModel):
    period: Literal["day", "week"] = "day"
    preferences: str = ""
    restrictions: str = ""


class AIMealPlanReplaceRequest(BaseModel):
    meal_type: str
    current_dish: str
    target_calories: float = Field(ge=50, le=3000)
    preferences: str = ""
    restrictions: str = ""


class GoogleAuthRequest(BaseModel):
    credential: str = Field(min_length=10)


class EmailAuthRequest(BaseModel):
    email: str = Field(min_length=4, max_length=200)
    password: str = Field(min_length=6, max_length=128)
    name: str = ""


class CheckoutRequest(BaseModel):
    plan_code: Literal["pro_monthly", "pro_yearly"] = "pro_monthly"
    provider: Literal["demo", "yookassa", "stripe", "crypto"] = "demo"


class AIProviderUpdate(BaseModel):
    provider: Literal["auto", "gemini", "openai", "anthropic", "openrouter", "groq", "deepseek", "nvidia"]
