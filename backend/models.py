from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from database import Base


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Store(Base):
    __tablename__ = "stores"

    id = Column(Integer, primary_key=True, index=True)
    tiendanube_store_id = Column(String, unique=True, index=True, nullable=False)
    access_token = Column(String, nullable=False)
    installed_at = Column(DateTime, default=_utc_now_naive)
    last_synced_at = Column(DateTime, nullable=True)


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(String, index=True, nullable=False)
    tiendanube_product_id = Column(String, index=True, nullable=False)
    name = Column(String, nullable=False)
    price = Column(Numeric(12, 2), nullable=True)
    image_url = Column(String, nullable=True)
    updated_at = Column(DateTime, default=_utc_now_naive, onupdate=_utc_now_naive)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(String, index=True, nullable=False)
    tiendanube_order_id = Column(String, index=True, nullable=False)
    customer_external_id = Column(String, index=True, nullable=True)
    customer_name = Column(String, nullable=True)
    customer_email = Column(String, nullable=True)
    customer_phone = Column(String, nullable=True)
    total = Column(Numeric(12, 2), nullable=False)
    payment_status = Column(String, nullable=True)
    shipping_status = Column(String, nullable=True)
    payment_method = Column(String, nullable=True)
    shipping_method = Column(String, nullable=True)
    created_at_tn = Column(DateTime, nullable=True)

    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    tiendanube_product_id = Column(String, index=True, nullable=False)
    product_name = Column(String, nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(12, 2), nullable=False)

    order = relationship("Order", back_populates="items")


class Insight(Base):
    __tablename__ = "insights"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(String, index=True, nullable=False)
    insight_type = Column(String, nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    metric_value = Column(String, nullable=True)
    created_at = Column(DateTime, default=_utc_now_naive)