from sqlalchemy import String, Integer, Boolean, DateTime, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from database import Base
from lib.soft_delete import deleted_at_column
from lib.time import wib_now
from lib.utils import new_id
from datetime import datetime


def default_print_entitlement() -> dict:
    return {
        "prints_per_session": 1,
        "max_reprint": 0,
        "copy_count": 5,
        "print_required": False,
        "unhealthy_action": "continue",
    }


class PrinterProfile(Base):
    __tablename__ = "printer_profiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    battery: Mapped[int | None] = mapped_column(Integer, nullable=True)
    driver_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    transport: Mapped[str | None] = mapped_column(String(50), nullable=True)
    device_identifier: Mapped[str | None] = mapped_column(String(100), nullable=True)
    label_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    label_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dpi: Mapped[int | None] = mapped_column(Integer, nullable=True)
    darkness: Mapped[int | None] = mapped_column(Integer, nullable=True)
    speed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cut: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    feed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    margins: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    dither: Mapped[str | None] = mapped_column(String(50), nullable=True)
    qr_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    template: Mapped[str | None] = mapped_column(String(200), nullable=True)
    print_entitlement: Mapped[dict | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"),
        nullable=True,
        default=default_print_entitlement,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=wib_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=wib_now, onupdate=wib_now)
    deleted_at: Mapped[datetime | None] = deleted_at_column()