from collections.abc import Generator
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    metadata = MetaData()


class Shop(Base):
    __tablename__ = "shops"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    language = Column(String, nullable=False, default="ta-IN")
    timezone = Column(String, nullable=False, default="Asia/Kolkata")
    address = Column(Text, nullable=True)


class Product(Base):
    __tablename__ = "products"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    canonical_name = Column(String, nullable=False)
    brand = Column(String, nullable=False, default="")
    pack_size = Column(String, nullable=False, default="")
    unit = Column(String, nullable=False, default="")
    mrp_paise = Column(Integer, nullable=False, default=0)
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
    phone = Column(String, nullable=True)
    aliases_json = Column(Text, nullable=False, default="[]")


class CustomerLedger(Base):
    __tablename__ = "customer_ledger"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    customer_id = Column(String, ForeignKey("customers.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)
    amount_paise = Column(Integer, nullable=False)
    ts = Column(String, nullable=False)
    ref = Column(String, nullable=False, default="")
    source = Column(String, nullable=False, default="seed")
    utterance_id = Column(String, nullable=True)
    idempotency_key = Column(String, nullable=True)


class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    aliases_json = Column(Text, nullable=False, default="[]")
    contact = Column(String, nullable=True)
    address = Column(Text, nullable=True)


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
    notes = Column(Text, nullable=True)


class POItem(Base):
    __tablename__ = "po_items"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    po_id = Column(String, ForeignKey("purchase_orders.id"), nullable=False, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=False)
    qty = Column(Integer, nullable=False)
    unit = Column(String, nullable=False)
    rate_paise = Column(Integer, nullable=False)
    source = Column(String, nullable=False, default="po")


class ImportRecord(Base):
    __tablename__ = "import_records"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)
    original_filename = Column(String, nullable=False)
    sheet_name = Column(String, nullable=False, default="Sheet1")
    file_hash = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    detected_columns_json = Column(Text, nullable=False, default="[]")
    mapping_json = Column(Text, nullable=False, default="{}")
    issues_json = Column(Text, nullable=False, default="[]")
    preview_json = Column(Text, nullable=False, default="[]")
    rows_json = Column(Text, nullable=False, default="[]")
    row_count = Column(Integer, nullable=False, default=0)
    duplicate_count = Column(Integer, nullable=False, default=0)
    source_document_id = Column(String, nullable=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))


class Document(Base):
    __tablename__ = "documents"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    receiving_session_id = Column(String, nullable=True, index=True)
    kind = Column(String, nullable=False, default="invoice")
    original_filename = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    file_hash = Column(String, nullable=False)
    provider = Column(String, nullable=False, default="fixture")
    status = Column(String, nullable=False, default="pending")
    extraction_json = Column(Text, nullable=True)
    arithmetic_ok = Column(Boolean, nullable=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)
    receiving_session_id = Column(String, nullable=True, index=True)
    line_no = Column(Integer, nullable=False)
    raw_description = Column(String, nullable=False)
    product_id = Column(String, nullable=True)
    match_decision = Column(String, nullable=False, default="NO_MATCH")
    qty = Column(Integer, nullable=False)
    unit = Column(String, nullable=False, default="")
    rate_paise = Column(Integer, nullable=False)
    amount_paise = Column(Integer, nullable=False)
    qty_confidence = Column(Float, nullable=False, default=1.0)
    rate_confidence = Column(Float, nullable=False, default=1.0)
    source_json = Column(Text, nullable=False, default="{}")
    original_product_id = Column(String, nullable=True)
    original_qty = Column(Integer, nullable=False)
    original_rate_paise = Column(Integer, nullable=False)
    corrected = Column(Boolean, nullable=False, default=False)
    corrected_at = Column(DateTime, nullable=True)


class ReceivingSession(Base):
    __tablename__ = "receiving_sessions"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False)
    po_id = Column(String, ForeignKey("purchase_orders.id"), nullable=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=True)
    mode = Column(String, nullable=False, default="three_way")
    status = Column(String, nullable=False, default="open")
    source = Column(String, nullable=False, default="tap")
    started_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))
    closed_at = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)


class ReceivedItem(Base):
    __tablename__ = "received_items"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    session_id = Column(String, ForeignKey("receiving_sessions.id"), nullable=False, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=False)
    accepted_qty = Column(Integer, nullable=False, default=0)
    damaged_qty = Column(Integer, nullable=False, default=0)
    unit = Column(String, nullable=False, default="")
    source = Column(String, nullable=False, default="tap")
    utterance_id = Column(String, nullable=True)
    transcript = Column(Text, nullable=True)
    recorded_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))


class EvidencePhoto(Base):
    __tablename__ = "evidence_photos"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    session_id = Column(String, ForeignKey("receiving_sessions.id"), nullable=False, index=True)
    line_id = Column(String, nullable=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    file_path = Column(String, nullable=False)
    file_hash = Column(String, nullable=False)
    captured_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))


class Claim(Base):
    __tablename__ = "claims"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    session_id = Column(String, ForeignKey("receiving_sessions.id"), nullable=False)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False)
    status = Column(String, nullable=False, default="draft")
    total_potential_paise = Column(Integer, nullable=False, default=0)
    reconciliation_json = Column(Text, nullable=False, default="{}")
    sources_json = Column(Text, nullable=False, default="[]")
    pdf_path = Column(String, nullable=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))
    approved_at = Column(DateTime, nullable=True)


class PendingAction(Base):
    __tablename__ = "pending_actions"
    id = Column(String, primary_key=True)
    shop_id = Column(String, ForeignKey("shops.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    readback = Column(Text, nullable=False)
    entity_kind = Column(String, nullable=False)
    entity_id = Column(String, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))
    resolved_at = Column(DateTime, nullable=True)
    via = Column(String, nullable=True)
    utterance_id = Column(String, nullable=True)
    transcript = Column(Text, nullable=True)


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


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("shop_id", "key", name="uq_idem_shop_key"),)
    id = Column(String, primary_key=True)
    shop_id = Column(String, nullable=False, index=True)
    key = Column(String, nullable=False, index=True)
    method = Column(String, nullable=False)
    path = Column(String, nullable=False)
    request_hash = Column(String, nullable=False)
    status_code = Column(Integer, nullable=False)
    response_json = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))


_engine_cache: dict[str, tuple[object, sessionmaker]] = {}


def get_session_factory(database_url: str | None = None) -> sessionmaker:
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
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
