from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey, Boolean, Text
)
from sqlalchemy.orm import relationship
from .database import Base


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), unique=True, nullable=False)
    # базовая единица измерения (шт, кг, л) — для информации
    unit = Column(String(20), default="шт")


class Supply(Base):
    __tablename__ = "supplies"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    number = Column(String(64), unique=True, nullable=False)
    batches = relationship("Batch", back_populates="supply", cascade="all, delete-orphan")


class Batch(Base):
    __tablename__ = "batches"
    id = Column(Integer, primary_key=True)
    supply_id = Column(Integer, ForeignKey("supplies.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Float, nullable=False)
    initial_quantity = Column(Float, nullable=False)
    shelf_life_days = Column(Float, nullable=False)
    received_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    is_spoiled = Column(Boolean, default=False)

    supply = relationship("Supply", back_populates="batches")
    product = relationship("Product")


class Dish(Base):
    __tablename__ = "dishes"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), unique=True, nullable=False)
    ingredients = relationship("DishIngredient", back_populates="dish", cascade="all, delete-orphan")


class DishIngredient(Base):
    __tablename__ = "dish_ingredients"
    id = Column(Integer, primary_key=True)
    dish_id = Column(Integer, ForeignKey("dishes.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Float, nullable=False)

    dish = relationship("Dish", back_populates="ingredients")
    product = relationship("Product")


class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    status = Column(String(20), default="accepted")  # accepted / rejected
    reason = Column(Text, nullable=True)
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    dish_id = Column(Integer, ForeignKey("dishes.id"), nullable=False)
    quantity = Column(Integer, default=1)

    order = relationship("Order", back_populates="items")
    dish = relationship("Dish")


class WriteOff(Base):
    __tablename__ = "write_offs"
    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Float, nullable=False)
    reason = Column(String(50), nullable=False)  # order / expired / manual
    created_at = Column(DateTime, default=datetime.utcnow)