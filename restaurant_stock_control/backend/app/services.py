import math
from datetime import datetime, timedelta
from typing import List, Dict
from sqlalchemy.orm import Session
from sqlalchemy import func

from . import models
from .database import SessionLocal

EXPIRY_WARNING_DAYS = 2.0


# ---------- Products ----------
def get_or_create_product(db: Session, name: str, unit: str = "шт") -> models.Product:
    p = db.query(models.Product).filter(models.Product.name == name).first()
    if not p:
        p = models.Product(name=name, unit=unit)
        db.add(p)
        db.flush()
    return p


# ---------- Supply ----------
def create_supply(db: Session, number: str, batches: list) -> models.Supply:
    now = datetime.utcnow()
    supply = models.Supply(number=number, created_at=now)
    db.add(supply)
    db.flush()
    for b in batches:
        product = get_or_create_product(db, b["product_name"])
        expires = now + timedelta(days=b["shelf_life_days"])
        db.add(models.Batch(
            supply_id=supply.id,
            product_id=product.id,
            quantity=b["quantity"],
            initial_quantity=b["quantity"],
            shelf_life_days=b["shelf_life_days"],
            received_at=now,
            expires_at=expires,
        ))
    db.commit()
    db.refresh(supply)
    return supply


# ---------- Stock ----------
def get_stock(db: Session) -> List[dict]:
    products = db.query(models.Product).all()
    result = []
    for p in products:
        batches = (
            db.query(models.Batch)
            .filter(models.Batch.product_id == p.id,
                    models.Batch.quantity > 0,
                    models.Batch.is_spoiled == False)
            .order_by(models.Batch.expires_at.asc())
            .all()
        )
        total = sum(b.quantity for b in batches)
        result.append({
            "product_id": p.id,
            "product_name": p.name,
            "total_quantity": round(total, 3),
            "batches": [
                {
                    "id": b.id,
                    "product_id": b.product_id,
                    "product_name": p.name,
                    "quantity": b.quantity,
                    "initial_quantity": b.initial_quantity,
                    "shelf_life_days": b.shelf_life_days,
                    "received_at": b.received_at,
                    "expires_at": b.expires_at,
                    "days_left": math.ceil(max(0, (b.expires_at - datetime.utcnow()).total_seconds() / 86400)),
                    "is_spoiled": b.is_spoiled,
                } for b in batches
            ],
        })
    return result


# ---------- Orders ----------
def check_order_availability(db: Session, items: list) -> dict:
    required: Dict[int, float] = {}
    dish_map = {}
    for it in items:
        dish = db.query(models.Dish).filter(models.Dish.name == it["dish_name"]).first()
        if not dish:
            return {"ok": False, "missing": [{"dish": it["dish_name"], "reason": "dish_not_found"}]}
        dish_map[dish.id] = dish
        for ing in dish.ingredients:
            required[ing.product_id] = required.get(ing.product_id, 0) + ing.quantity * it["quantity"]

    missing = []
    for product_id, need in required.items():
        p = db.query(models.Product).get(product_id)
        available = (
            db.query(func.coalesce(func.sum(models.Batch.quantity), 0.0))
            .filter(models.Batch.product_id == product_id,
                    models.Batch.quantity > 0,
                    models.Batch.is_spoiled == False)
            .scalar()
        )
        if available + 1e-9 < need:
            missing.append({
                "product": p.name if p else f"id={product_id}",
                "required": need,
                "available": float(available),
            })
    return {"ok": len(missing) == 0, "missing": missing}


def create_order(db: Session, items: list) -> dict:
    # авто-списание просроченных партий перед проверкой
    expire_spoiled(db)
    check = check_order_availability(db, items)
    if not check["ok"]:
        order = models.Order(status="rejected", reason=str(check["missing"]))
        db.add(order)
        db.commit()
        return {"status": "rejected", "reason": check["missing"], "order_id": order.id}

    order = models.Order(status="accepted")
    db.add(order)
    db.flush()
    for it in items:
        dish = db.query(models.Dish).filter(models.Dish.name == it["dish_name"]).first()
        db.add(models.OrderItem(order_id=order.id, dish_id=dish.id, quantity=it["quantity"]))
        for ing in dish.ingredients:
            write_off_fefo(db, ing.product_id, ing.quantity * it["quantity"], reason="order")
    db.commit()
    db.refresh(order)
    return {"status": "accepted", "order_id": order.id}


def write_off_fefo(db: Session, product_id: int, quantity: float, reason: str = "order"):
    batches = (
        db.query(models.Batch)
        .filter(models.Batch.product_id == product_id,
                models.Batch.quantity > 0,
                models.Batch.is_spoiled == False)
        .order_by(models.Batch.expires_at.asc())
        .all()
    )
    left = quantity
    for b in batches:
        if left <= 1e-9:
            break
        take = min(b.quantity, left)
        b.quantity -= take
        left -= take
        db.add(models.WriteOff(
            batch_id=b.id, product_id=product_id,
            quantity=take, reason=reason,
        ))
    if left > 1e-9:
        raise ValueError(f"Недостаточно продукта id={product_id}: не хватило {left}")


# ---------- Expired ----------
def expire_spoiled(db: Session) -> int:
    now = datetime.utcnow()
    spoiled = (
        db.query(models.Batch)
        .filter(models.Batch.quantity > 0,
                models.Batch.is_spoiled == False,
                models.Batch.expires_at < now)
        .all()
    )
    count = 0
    for b in spoiled:
        qty = b.quantity
        b.quantity = 0
        b.is_spoiled = True
        db.add(models.WriteOff(batch_id=b.id, product_id=b.product_id,
                               quantity=qty, reason="expired"))
        count += 1
    db.commit()
    return count


# ---------- Stop-list ----------
def get_stop_list(db: Session) -> List[dict]:
    expire_spoiled(db)
    dishes = db.query(models.Dish).all()
    stop = []
    for dish in dishes:
        missing = []
        for ing in dish.ingredients:
            available = (
                db.query(func.coalesce(func.sum(models.Batch.quantity), 0.0))
                .filter(models.Batch.product_id == ing.product_id,
                        models.Batch.quantity > 0,
                        models.Batch.is_spoiled == False)
                .scalar()
            )
            if available + 1e-9 < ing.quantity:
                p = db.query(models.Product).get(ing.product_id)
                missing.append({
                    "product": p.name if p else str(ing.product_id),
                    "required": ing.quantity,
                    "available": float(available),
                })
        if missing:
            stop.append({"dish_id": dish.id, "dish_name": dish.name, "missing": missing})
    return stop


# ---------- Hot offers ----------
def get_hot_offers(db: Session) -> List[dict]:
    expire_spoiled(db)
    now = datetime.utcnow()
    dishes = db.query(models.Dish).all()
    offers = []
    for dish in dishes:
        # блюдо должно быть доступно (не в стоп-листе)
        available_ok = True
        for ing in dish.ingredients:
            available = (
                db.query(func.coalesce(func.sum(models.Batch.quantity), 0.0))
                .filter(models.Batch.product_id == ing.product_id,
                        models.Batch.quantity > 0,
                        models.Batch.is_spoiled == False)
                .scalar()
            )
            if available + 1e-9 < ing.quantity:
                available_ok = False
                break
        if not available_ok:
            continue

        priority = 0.0
        reasons = []
        min_days = float("inf")
        for ing in dish.ingredients:
            batches = (
                db.query(models.Batch)
                .filter(models.Batch.product_id == ing.product_id,
                        models.Batch.quantity > 0,
                        models.Batch.is_spoiled == False)
                .order_by(models.Batch.expires_at.asc())
                .all()
            )
            if not batches:
                continue
            # ближайшая партия
            first = batches[0]
            days_left = max(0.0, (first.expires_at - now).total_seconds() / 86400)
            min_days = min(min_days, days_left)
            # чем меньше дней, тем больше вклад
            urgency = 1.0 / (1.0 + days_left)
            # сколько партий скоро истекает
            soon = sum(1 for b in batches if (b.expires_at - now).days <= 2)
            # вклад с учётом количества в блюде
            priority += urgency * ing.quantity * (1 + soon)
            if days_left <= 2:
                reasons.append(f"{first.product.name}: осталось {math.ceil(days_left)} дн.")
        if reasons:
            offers.append({
                "dish_id": dish.id,
                "dish_name": dish.name,
                "priority": round(priority, 3),
                "reason": "; ".join(reasons[:3]),
                "expires_in_days": math.ceil(min_days) if min_days != float("inf") else None,
            })
    offers.sort(key=lambda x: x["priority"], reverse=True)
    return offers


# ---------- Analytics ----------
def get_analytics(db: Session) -> dict:
    total_spoiled = (
        db.query(func.coalesce(func.sum(models.WriteOff.quantity), 0.0))
        .filter(models.WriteOff.reason == "expired")
        .scalar()
    )
    by_product = (
        db.query(models.Product.name, func.sum(models.WriteOff.quantity))
        .join(models.WriteOff, models.WriteOff.product_id == models.Product.id)
        .filter(models.WriteOff.reason == "expired")
        .group_by(models.Product.name)
        .all()
    )
    spoiled_by_product = [{"product": n, "quantity": round(q, 3)} for n, q in by_product]

    # дефицитные ингредиенты: сколько нужно на все блюда vs остаток
    deficit = []
    products = db.query(models.Product).all()
    for p in products:
        need = (
            db.query(func.coalesce(func.sum(models.DishIngredient.quantity), 0.0))
            .filter(models.DishIngredient.product_id == p.id)
            .scalar()
        )
        available = (
            db.query(func.coalesce(func.sum(models.Batch.quantity), 0.0))
            .filter(models.Batch.product_id == p.id,
                    models.Batch.quantity > 0,
                    models.Batch.is_spoiled == False)
            .scalar()
        )
        if need > 0 and available < need:
            deficit.append({
                "product": p.name,
                "need_per_all_dishes": float(need),
                "available": float(available),
            })
    return {
        "total_spoiled": round(float(total_spoiled), 3),
        "spoiled_by_product": spoiled_by_product,
        "deficit_ingredients": deficit,
    }


# ---------- Dashboard ----------
def get_dashboard(db: Session) -> dict:
    expire_spoiled(db)
    batches = (
        db.query(models.Batch)
        .filter(models.Batch.quantity > 0, models.Batch.is_spoiled == False)
        .all()
    )
    now = datetime.utcnow()
    expiring = [b for b in batches if (b.expires_at - now).days <= EXPIRY_WARNING_DAYS]
    stock_total = sum(b.quantity for b in batches)
    stop = get_stop_list(db)
    hot = get_hot_offers(db)
    return {
        "total_batches": len(batches),
        "total_quantity": round(stock_total, 3),
        "expiring_soon": [
            {
                "product_id": b.product_id,
                "product_name": db.query(models.Product).get(b.product_id).name,
                "quantity": b.quantity,
                "expires_at": b.expires_at.isoformat(),
                "days_left": math.ceil((b.expires_at - datetime.utcnow()).total_seconds() / 86400),
            } for b in expiring
        ],
        "stop_list_count": len(stop),
        "hot_offers_count": len(hot),
        "updated_at": datetime.utcnow().isoformat(),
    }