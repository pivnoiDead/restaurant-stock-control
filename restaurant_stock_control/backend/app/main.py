import asyncio
import json
import os
import random
import string
from datetime import datetime, timedelta
from typing import List

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from . import models, schemas, services
from .database import Base, engine, get_db

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Restaurant Stock Control API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Seed dishes (чтобы сайт был сразу полезен) ----------
def seed_dishes():
    db = next(get_db())
    if db.query(models.Dish).count() > 0:
        return
    demo = [
        ("Цезарь", [("Курица", 0.15), ("Салат Романо", 0.1), ("Пармезан", 0.03), ("Соус Цезарь", 0.05)]),
        ("Маргарита", [("Мука", 0.2), ("Томаты", 0.1), ("Моцарелла", 0.12), ("Базилик", 0.01)]),
        ("Бургер", [("Говядина", 0.2), ("Булочка", 1), ("Сыр Чеддер", 0.05), ("Томаты", 0.05)]),
        ("Греческий салат", [("Огурец", 0.1), ("Томаты", 0.1), ("Фета", 0.08), ("Оливки", 0.05)]),
    ]
    for name, ings in demo:
        dish = models.Dish(name=name)
        db.add(dish)
        db.flush()
        for pname, qty in ings:
            p = services.get_or_create_product(db, pname)
            db.add(models.DishIngredient(dish_id=dish.id, product_id=p.id, quantity=qty))
    db.commit()


seed_dishes()


# ---------- Supplies ----------
@app.post("/api/supplies")
def api_create_supply(payload: schemas.SupplyIn, db: Session = Depends(get_db)):
    batches = [b.model_dump() for b in payload.batches]
    supply = services.create_supply(db, payload.number, batches)
    return {"id": supply.id, "number": supply.number, "created_at": supply.created_at}


@app.get("/api/supplies")
def api_list_supplies(db: Session = Depends(get_db)):
    supplies = db.query(models.Supply).order_by(models.Supply.id.desc()).all()
    return [
        {
            "id": s.id,
            "number": s.number,
            "created_at": s.created_at,
            "batches": [
                {
                    "id": b.id,
                    "product": db.query(models.Product).get(b.product_id).name,
                    "quantity": b.quantity,
                    "expires_at": b.expires_at,
                } for b in s.batches
            ],
        } for s in supplies
    ]


# ---------- Stock ----------
@app.get("/api/stock")
def api_stock(db: Session = Depends(get_db)):
    return services.get_stock(db)


@app.get("/api/stock/batches")
def api_stock_batches(db: Session = Depends(get_db)):
    return [b for item in services.get_stock(db) for b in item["batches"]]


# ---------- Orders ----------
@app.post("/api/orders")
def api_create_order(payload: schemas.OrderIn, db: Session = Depends(get_db)):
    items = [i.model_dump() for i in payload.items]
    return services.create_order(db, items)


@app.get("/api/orders")
def api_list_orders(db: Session = Depends(get_db)):
    orders = db.query(models.Order).order_by(models.Order.id.desc()).all()
    return [
        {
            "id": o.id,
            "created_at": o.created_at,
            "status": o.status,
            "reason": o.reason,
            "items": [
                {
                    "dish": db.query(models.Dish).get(i.dish_id).name,
                    "quantity": i.quantity,
                } for i in o.items
            ],
        } for o in orders
    ]


# ---------- Stop-list ----------
@app.get("/api/stop-list")
def api_stop_list(db: Session = Depends(get_db)):
    return services.get_stop_list(db)


# ---------- Hot offers ----------
@app.get("/api/hot-offers")
def api_hot_offers(db: Session = Depends(get_db)):
    return services.get_hot_offers(db)


# ---------- Analytics ----------
@app.get("/api/analytics")
def api_analytics(db: Session = Depends(get_db)):
    return services.get_analytics(db)


# ---------- Dashboard ----------
@app.get("/api/dashboard")
def api_dashboard(db: Session = Depends(get_db)):
    return services.get_dashboard(db)


# ---------- Expire ----------
@app.post("/api/expire")
def api_expire(db: Session = Depends(get_db)):
    count = services.expire_spoiled(db)
    return {"spoiled": count}


# ---------- Event generator (для имитации) ----------
def _random_supply_payload():
    products = [
        ("Курица", 30, 3), ("Салат Романо", 20, 2), ("Пармезан", 10, 10),
        ("Соус Цезарь", 15, 5), ("Мука", 50, 90), ("Томаты", 40, 4),
        ("Моцарелла", 25, 7), ("Базилик", 5, 2), ("Говядина", 20, 5),
        ("Булочка", 60, 5), ("Сыр Чеддер", 15, 10), ("Огурец", 30, 5),
        ("Фета", 12, 10), ("Оливки", 10, 30),
    ]
    return {
        "number": "SUP-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=6)),
        "batches": [
            {"product_name": name, "quantity": random.uniform(5, 40), "shelf_life_days": life}
            for name, _, life in random.sample(products, k=random.randint(1, 4))
        ],
    }


def _random_order_payload():
    dishes = ["Цезарь", "Маргарита", "Бургер", "Греческий салат"]
    return {
        "items": [
            {"dish_name": d, "quantity": random.randint(1, 3)}
            for d in random.sample(dishes, k=random.randint(1, 2))
        ]
    }


@app.post("/api/generator/supply")
def gen_supply(db: Session = Depends(get_db)):
    payload = _random_supply_payload()
    return services.create_supply(db, payload["number"], payload["batches"])


@app.post("/api/generator/order")
def gen_order(db: Session = Depends(get_db)):
    payload = _random_order_payload()
    return services.create_order(db, payload["items"])


# ---------- SSE ----------
@app.get("/api/events")
async def sse_events():
    async def event_generator():
        while True:
            await asyncio.sleep(3)
            db = next(get_db())
            try:
                services.expire_spoiled(db)
                data = {
                    "stock": services.get_stock(db),
                    "stop_list": services.get_stop_list(db),
                    "hot_offers": services.get_hot_offers(db),
                    "dashboard": services.get_dashboard(db),
                    "ts": datetime.utcnow().isoformat(),
                }
            finally:
                db.close()
            yield {"event": "tick", "data": json.dumps(data, default=str)}

    return EventSourceResponse(event_generator())