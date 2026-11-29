from datetime import date, datetime, timedelta
from pathlib import Path
import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, text
import joblib
import pandas as pd

from app.db.session import SessionLocal
from app.models.inventory import InventoryBatch
from app.models.product import Product
from app.models.sales import SalesRecord
from app.models.waste import WasteRecord

router = APIRouter(prefix="/api", tags=["Workspace analytics"])


class WasteCreate(BaseModel):
    batch_id: int
    quantity_wasted: int = Field(gt=0)
    reason: str = Field(min_length=2, max_length=250)


class SaleCreate(BaseModel):
    batch_id: int
    quantity_sold: int = Field(gt=0)
    unit_selling_price: Optional[float] = Field(default=None, ge=0)


def _inventory_rows(db):
    return db.query(InventoryBatch, Product).join(
        Product, InventoryBatch.product_id == Product.product_id
    ).all()


@router.get("/sales")
def sales_history(limit: int = Query(200, ge=1, le=1000)):
    db = SessionLocal()
    try:
        rows = (db.query(SalesRecord, Product, InventoryBatch)
                .join(Product, SalesRecord.product_id == Product.product_id)
                .join(InventoryBatch, SalesRecord.batch_id == InventoryBatch.batch_id)
                .order_by(SalesRecord.sold_at.desc(), SalesRecord.sale_id.desc())
                .limit(limit).all())
        items = [{
            "sale_id": s.sale_id, "batch_id": s.batch_id,
            "product_id": s.product_id, "product_name": p.product_name,
            "category": p.category, "quantity_sold": s.quantity_sold,
            "unit_selling_price": s.unit_selling_price,
            "total_amount": s.total_amount,
            "sold_at": s.sold_at.isoformat() if s.sold_at else None,
        } for s, p, _b in rows]
        return {"total": len(items), "items": items,
                "source": "Recorded sales transactions"}
    finally:
        db.close()


@router.post("/sales", status_code=201)
def record_sale(data: SaleCreate):
    db = SessionLocal()
    try:
        batch = db.query(InventoryBatch).filter(
            InventoryBatch.batch_id == data.batch_id).with_for_update().first()
        if batch is None:
            raise HTTPException(status_code=404, detail="Inventory batch not found")
        if batch.quantity_remaining < data.quantity_sold:
            raise HTTPException(status_code=409, detail=f"Only {batch.quantity_remaining} units are available")
        product = db.query(Product).filter(Product.product_id == batch.product_id).first()
        if product is None:
            raise HTTPException(status_code=404, detail="Product linked to this batch was not found")
        price = data.unit_selling_price if data.unit_selling_price is not None else float(batch.unit_price or product.selling_price or 0)
        record = SalesRecord(
            batch_id=batch.batch_id, product_id=product.product_id,
            quantity_sold=data.quantity_sold, unit_selling_price=price,
            total_amount=round(price * data.quantity_sold, 2), sold_at=datetime.now()
        )
        batch.quantity_remaining -= data.quantity_sold
        db.add(record)
        db.commit()
        db.refresh(record)
        return {"message": "Sale recorded and inventory updated", "sale_id": record.sale_id,
                "quantity_remaining": batch.quantity_remaining, "total_amount": record.total_amount}
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/forecast")
def demand_forecast(days: int = Query(7, ge=1, le=30)):
    db = SessionLocal()
    try:
        rows = _inventory_rows(db)
        grouped = {}
        for batch, product in rows:
            entry = grouped.setdefault(product.product_id, {
                "product_id": product.product_id, "product_name": product.product_name,
                "category": product.category, "stock": 0, "daily_rate": 0.0,
                "expiry_date": None, "unit_price": float(batch.unit_price or product.selling_price or 0),
                "discount_pct": int(batch.discount_pct or 0),
            })
            entry["stock"] += max(int(batch.quantity_remaining or 0), 0)
            entry["daily_rate"] = max(entry["daily_rate"], float(batch.avg_daily_sales_7d or 0))
            entry["discount_pct"] = max(entry["discount_pct"], int(batch.discount_pct or 0))
            if batch.expiry_date and (entry["expiry_date"] is None or batch.expiry_date < entry["expiry_date"]):
                entry["expiry_date"] = batch.expiry_date
        model_path = Path(__file__).resolve().parent.parent / "ml" / "artifacts" / "demand_forecast.joblib"
        model_used = False
        if model_path.exists() and grouped:
            try:
                artifact = joblib.load(model_path)
                today = date.today()
                features = pd.DataFrame([{
                    "product_id": item["product_id"], "opening_stock": item["stock"],
                    "units_received": 0, "unit_price": item["unit_price"],
                    "discount_pct": item["discount_pct"],
                    "days_to_expiry": (item["expiry_date"] - today).days if item["expiry_date"] else 7,
                    "temperature_c": 4.0, "category": item["category"],
                } for item in grouped.values()])
                predictions = artifact["pipeline"].predict(features)
                for item, prediction in zip(grouped.values(), predictions):
                    item["daily_rate"] = max(float(prediction), 0.0)
                model_used = True
            except Exception:
                # Keep the database's observed rate as a safe fallback if an artifact
                # cannot be loaded because the local ML environment differs.
                model_used = False
        items = []
        for entry in grouped.values():
            demand = round(entry["daily_rate"] * days, 2)
            items.append({**entry, "daily_rate": round(entry["daily_rate"], 2),
                          "forecast_demand": demand,
                          "projected_stock": round(entry["stock"] - demand, 2),
                          "status": "Potential shortage" if demand > entry["stock"] else "Stock sufficient",
                          "expiry_date": entry["expiry_date"].isoformat() if entry["expiry_date"] else None})
        method = ("Random Forest demand model trained on the supplied cleaned dataset; projected daily prediction multiplied by the selected horizon."
                  if model_used else "Baseline projection using avg_daily_sales_7d stored with inventory batches. Not an ML prediction.")
        return {"horizon_days": days, "items": items, "model_used": model_used,
                "method": method, "has_demand_inputs": any(x["daily_rate"] > 0 for x in items)}
    finally:
        db.close()


@router.get("/recommendations")
def inventory_recommendations():
    db = SessionLocal()
    try:
        today = date.today()
        items = []
        for batch, product in _inventory_rows(db):
            qty = max(int(batch.quantity_remaining or 0), 0)
            if qty <= 0:
                continue
            days_left = (batch.expiry_date - today).days if batch.expiry_date else None
            daily_rate = float(batch.avg_daily_sales_7d or 0)
            demand_left = daily_rate * max(days_left or 0, 0)
            if days_left is not None and days_left < 0:
                action, priority, reason = "Remove expired stock and record disposal", "Urgent", "The batch is past its expiry date."
            elif days_left is not None and days_left <= 3:
                action, priority, reason = "Prioritize sale or markdown immediately", "High", "The batch expires within 3 days."
            elif days_left is not None and days_left <= 7 and qty > demand_left:
                action, priority, reason = "Apply a targeted discount", "High", "Available stock is higher than estimated demand before expiry."
            elif daily_rate == 0:
                action, priority, reason = "Review sales velocity and reorder level", "Medium", "No recent daily-sales rate is available for this batch."
            elif qty < daily_rate * 3:
                action, priority, reason = "Review replenishment", "Medium", "Current stock is below approximately 3 days of estimated demand."
            else:
                action, priority, reason = "Maintain current pricing and monitor stock", "Low", "No immediate stock or expiry action is indicated."
            items.append({"batch_id": batch.batch_id, "product_id": product.product_id,
                          "product_name": product.product_name, "category": product.category,
                          "quantity_remaining": qty, "days_to_expiry": days_left,
                          "estimated_demand_before_expiry": round(demand_left, 2),
                          "priority": priority, "recommendation": action, "reason": reason})
        rank = {"Urgent": 0, "High": 1, "Medium": 2, "Low": 3}
        items.sort(key=lambda x: (rank[x["priority"]], x["days_to_expiry"] if x["days_to_expiry"] is not None else 9999))
        return {"total": len(items), "items": items,
                "method": "Rule-based recommendations derived from live stock, expiry dates and stored sales-rate fields."}
    finally:
        db.close()


@router.get("/waste")
def waste_reports():
    db = SessionLocal()
    try:
        rows = _inventory_rows(db)
        simulated_by_category, simulated_units, simulated_cost = {}, 0, 0.0
        for batch, product in rows:
            waste = max(int(batch.waste_units_actual_simulated or 0), 0)
            simulated_units += waste
            simulated_cost += waste * float(batch.unit_cost_batch or product.unit_cost or 0)
            key = product.category or "Uncategorized"
            simulated_by_category[key] = simulated_by_category.get(key, 0) + waste
        actual_rows = (db.query(WasteRecord, Product)
                       .join(Product, WasteRecord.product_id == Product.product_id)
                       .order_by(WasteRecord.recorded_at.desc()).limit(500).all())
        actual_items = [{"waste_id": w.waste_id, "batch_id": w.batch_id,
                         "product_name": p.product_name, "category": p.category,
                         "quantity_wasted": w.quantity_wasted, "reason": w.reason,
                         "total_cost": round(w.total_cost, 2),
                         "recorded_at": w.recorded_at.isoformat() if w.recorded_at else None}
                        for w, p in actual_rows]
        actual_units = sum(x["quantity_wasted"] for x in actual_items)
        actual_cost = sum(x["total_cost"] for x in actual_items)
        categories = sorted(set(simulated_by_category) | {x["category"] for x in actual_items})
        by_category = [{"category": category,
                        "simulated_waste_units": simulated_by_category.get(category, 0),
                        "recorded_waste_units": sum(x["quantity_wasted"] for x in actual_items if x["category"] == category)}
                       for category in categories]
        return {"recorded_waste_units": actual_units, "recorded_waste_cost": round(actual_cost, 2),
                "simulated_waste_units": simulated_units, "simulated_waste_cost": round(simulated_cost, 2),
                "by_category": by_category, "items": actual_items,
                "data_note": "Recorded waste comes from disposal transactions entered in ShelfIQ. Simulated waste is reported separately from the supplied dataset field waste_units_actual_simulated."}
    finally:
        db.close()


@router.post("/waste/records", status_code=201)
def record_waste(data: WasteCreate):
    db = SessionLocal()
    try:
        batch = db.query(InventoryBatch).filter(InventoryBatch.batch_id == data.batch_id).first()
        if batch is None:
            raise HTTPException(status_code=404, detail="Inventory batch not found")
        if batch.quantity_remaining < data.quantity_wasted:
            raise HTTPException(status_code=409, detail=f"Only {batch.quantity_remaining} units are available")
        product = db.query(Product).filter(Product.product_id == batch.product_id).first()
        if product is None:
            raise HTTPException(status_code=404, detail="Product linked to this batch was not found")
        unit_cost = float(batch.unit_cost_batch or product.unit_cost or 0)
        record = WasteRecord(batch_id=batch.batch_id, product_id=product.product_id,
                             quantity_wasted=data.quantity_wasted, reason=data.reason.strip(),
                             unit_cost=unit_cost, total_cost=round(unit_cost * data.quantity_wasted, 2),
                             recorded_at=datetime.now())
        batch.quantity_remaining -= data.quantity_wasted
        db.add(record)
        db.commit()
        db.refresh(record)
        return {"message": "Waste disposal recorded and inventory updated",
                "waste_id": record.waste_id, "quantity_remaining": batch.quantity_remaining,
                "total_cost": record.total_cost}
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@router.get("/model-metrics")
def model_metrics():
    root = Path(__file__).resolve().parent.parent
    artifact_dir = root / "ml" / "artifacts"
    metrics_file = artifact_dir / "metrics.json"
    artifacts = [p.name for p in artifact_dir.glob("*.joblib")] if artifact_dir.exists() else []
    report = json.loads(metrics_file.read_text(encoding="utf-8")) if metrics_file.exists() else None
    db = SessionLocal()
    try:
        batch_count = db.query(InventoryBatch).count()
        labelled_count = db.query(InventoryBatch).filter(InventoryBatch.expiry_risk_label.isnot(None)).count()
        demand_count = db.query(InventoryBatch).filter(InventoryBatch.avg_daily_sales_7d.isnot(None)).count()
        return {"model_artifacts_available": bool(artifacts), "artifacts": artifacts,
                "inventory_batches": batch_count, "expiry_label_coverage": labelled_count,
                "demand_input_coverage": demand_count,
                "evaluation_metrics": report,
                "status": "Trained ML artifacts and holdout metrics are available." if artifacts and report else "Model artifacts or evaluation report not found.",
                "note": "Metrics are from an 80/20 random holdout split of the supplied cleaned dataset, not live production monitoring. Data coverage counts are separate from model evaluation."}
    finally:
        db.close()


@router.get("/system-status")
def system_status():
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return {"api": "online", "database": "connected", "database_check": "SELECT 1 succeeded",
                "products": db.query(Product).count(), "inventory_batches": db.query(InventoryBatch).count(),
                "sales_records": db.query(SalesRecord).count(), "waste_records": db.query(WasteRecord).count()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database check failed: {type(exc).__name__}")
    finally:
        db.close()
