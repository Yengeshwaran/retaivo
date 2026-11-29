"""SQLAlchemy 2 SQLite setup and core table definitions."""

from collections.abc import Generator
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base ORM class."""

    metadata = MetaData()


class Shop(Base):
    __tablename__ = "shops"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    language = Column(String, nullable=False, default="ta-IN")
    timezone = Column(String, nullable=False, default="Asia/Kolkata")


class Product(Base):
    __tablename__ = "products"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    canonical_name = Column(String, nullable=False)
    brand = Column(String, nullable=False)
    pack_size = Column(String, nullable=False)
    unit = Column(String, nullable=False)
    mrp_paise = Column(Integer, nullable=False)
    active = Column(Boolean, nullable=False, default=True)


class ProductAlias(Base):
    __tablename__ = "product_aliases"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=False, index=True)
    alias = Column(String, nullable=False)
    alias_norm = Column(String, nullable=False, index=True)
    language = Column(String, nullable=False, default="en-IN")
    source = Column(String, nullable=False, default="seed")
    hits = Column(Integer, nullable=False, default=0)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    locality = Column(String, nullable=False, default="")
    aliases_json = Column(Text, nullable=False, default="[]")


class CustomerLedger(Base):
    __tablename__ = "customer_ledger"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)  # opening | credit_sale | payment
    amount_paise = Column(Integer, nullable=False)
    ts = Column(String, nullable=False)
    ref = Column(String, nullable=False, default="")
    source = Column(String, nullable=False, default="seed")


class Supplier(Base):
    __tablename__ = "suppliers"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    aliases_json = Column(Text, nullable=False, default="[]")


class SupplierPriceHistory(Base):
    __tablename__ = "supplier_price_history"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=False, index=True)
    rate_paise = Column(Integer, nullable=False)
    date = Column(String, nullable=False)
    source = Column(String, nullable=False)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False, index=True)
    date = Column(String, nullable=False)
    status = Column(String, nullable=False, default="confirmed")


class POItem(Base):
    __tablename__ = "po_items"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    po_id = Column(String, ForeignKey("purchase_orders.id"), nullable=False, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=False)
    qty = Column(Integer, nullable=False)
    unit = Column(String, nullable=False)
    rate_paise = Column(Integer, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    ts = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))
    actor = Column(String, nullable=False)
    action = Column(String, nullable=False)
    entity = Column(String, nullable=False)
    entity_id = Column(String, nullable=False, index=True)
    before_json = Column(Text, nullable=True)
    after_json = Column(Text, nullable=True)
    via = Column(String, nullable=False, default="system")


_engine_cache: dict[str, tuple[object, sessionmaker]] = {}


def get_session_factory(database_url: str | None = None) -> sessionmaker:
    """Create or reuse SQLAlchemy engine and sessionmaker for SQLite."""
    settings = get_settings()
    url = database_url or settings.effective_database_url
    if url not in _engine_cache:
        if url.startswith("sqlite:///"):
            settings.data_dir.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        engine = create_engine(url, connect_args=connect_args, future=True)
        Base.metadata.create_all(bind=engine)
        factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
        _engine_cache[url] = (engine, factory)
    return _engine_cache[url][1]


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()

