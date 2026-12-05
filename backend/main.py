from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from products import router as products_router
from inventory import router as inventory_router
from analytics import router as analytics_router
from app.models.sales import SalesRecord
from app.models.waste import WasteRecord
from database import engine

app = FastAPI(
    title="ShelfIQ",
    description="Food inventory, expiry risk, sales and waste management system",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
   allow_origins=[
    "http://localhost:5173",
    "http://localhost:5174",
    "http://localhost:5175",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
    "http://127.0.0.1:5175",
],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(inventory_router)

app.include_router(products_router)
app.include_router(analytics_router)

@app.on_event("startup")
def ensure_sales_table():
    # Add only the new transaction table; existing product/inventory tables are untouched.
    SalesRecord.__table__.create(bind=engine, checkfirst=True)
    WasteRecord.__table__.create(bind=engine, checkfirst=True)

@app.get("/")
def home():
    return {"message": "Welcome to WasteWise AI", "status": "Backend is running"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}
