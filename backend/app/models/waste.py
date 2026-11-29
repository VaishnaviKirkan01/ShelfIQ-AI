from sqlalchemy import Column, Integer, Float, String, DateTime, ForeignKey, func
from app.db.session import Base


class WasteRecord(Base):
    __tablename__ = "waste_records"

    waste_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    batch_id = Column(Integer, ForeignKey("inventory_batches.batch_id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.product_id"), nullable=False, index=True)
    quantity_wasted = Column(Integer, nullable=False)
    reason = Column(String(250), nullable=False)
    unit_cost = Column(Float, nullable=False)
    total_cost = Column(Float, nullable=False)
    recorded_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
