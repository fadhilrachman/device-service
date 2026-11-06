from decimal import Decimal
from datetime import datetime

from sqlalchemy import String, Integer, Boolean, DateTime, JSON, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from lib.soft_delete import deleted_at_column
from lib.time import wib_now
from lib.utils import new_id
from models.campaign_frame_template import campaign_frame_templates


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(40), default='draft', index=True)
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    payment_plan_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    payment_price_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    session_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    active_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    activation_rules: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    frame_set: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    print_policy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    delivery_policy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=wib_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=wib_now, onupdate=wib_now)
    deleted_at: Mapped[datetime | None] = deleted_at_column()

    frame_templates: Mapped[list["FrameTemplate"]] = relationship(
        "FrameTemplate",
        secondary=campaign_frame_templates,
        back_populates="campaigns",
    )