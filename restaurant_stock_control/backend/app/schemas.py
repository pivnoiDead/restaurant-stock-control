from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class ProductIn(BaseModel):
    name: str
    unit: Optional[str] = "шт"


class ProductOut(ProductIn):
    id: int
    class Config:
        from_attributes = True


class BatchIn(BaseModel):
    product_name: str
    quantity: float = Field(gt=0)
    shelf_life_days: float = Field(gt=0)


class SupplyIn(BaseModel):
    number: str
    batches: List[BatchIn]


class DishIngredientIn(BaseModel):
    product_name: str
    quantity: float = Field(gt=0)


class DishIn(BaseModel):
    name: str
    ingredients: List[DishIngredientIn]


class OrderItemIn(BaseModel):
    dish_name: str
    quantity: int = Field(ge=1)


class OrderIn(BaseModel):
    items: List[OrderItemIn]


class BatchOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    quantity: float
    initial_quantity: float
    shelf_life_days: float
    received_at: datetime
    expires_at: datetime
    days_left: float
    is_spoiled: bool


class StockItem(BaseModel):
    product_id: int
    product_name: str
    total_quantity: float
    batches: List[BatchOut]


class StopListDish(BaseModel):
    dish_id: int
    dish_name: str
    missing: List[dict]


class HotOffer(BaseModel):
    dish_id: int
    dish_name: str
    priority: float
    reason: str
    expires_in_days: float


class AnalyticsOut(BaseModel):
    total_spoiled: float
    spoiled_by_product: List[dict]
    deficit_ingredients: List[dict]