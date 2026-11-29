from sqlalchemy import Column, Integer, Float, DateTime, ForeignKey, func
from app.db.session import Base


class SalesRecord(Base):
    __tablename__ = "sales_history"

    sale_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    batch_id = Column(Integer, ForeignKey("inventory_batches.batch_id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.product_id"), nullable=False, index=True)
    quantity_sold = Column(Integer, nullable=False)
    unit_selling_price = Column(Float, nullable=False)
    total_amount = Column(Float, nullable=False)
    sold_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
