from enum import Enum
from sqlalchemy import String, Integer, Boolean, DateTime, JSON, ForeignKey
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from lib.soft_delete import deleted_at_column
from lib.utils import new_id
from lib.time import wib_now
from datetime import datetime


def _enum_values(members) -> list[str]:
    return [m.value for m in members]


class ActivationMode(str, Enum):
    QR = "qr"
    VOUCHER = "voucher"


class SessionState(str, Enum):
    STARTED = "started"
    PAYMENT_CHOICE = "payment_choice"
    SIMULATION = "simulation"
    TAKE_PHOTO = "take_photo"
    RE_TAKE = "re_take"
    PRINT = "print"
    COMPLETE = "complete"
    CANCELLED = "cancelled"


class SessionModel(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    campaign_id: Mapped[str | None] = mapped_column(String(36), ForeignKey('campaigns.id', ondelete='SET NULL'), nullable=True, index=True)
    booth_id: Mapped[str | None] = mapped_column(String(36), ForeignKey('booths.id', ondelete='SET NULL'), nullable=True, index=True)
    device_id: Mapped[str | None] = mapped_column(String(36), ForeignKey('devices.id', ondelete='SET NULL'), nullable=True, index=True)
    frame_template_id: Mapped[str | None] = mapped_column(String(36), ForeignKey('frame_templates.id', ondelete='SET NULL'), nullable=True, index=True)
    activation_mode: Mapped[ActivationMode | None] = mapped_column(
        SAEnum(ActivationMode, name="activation_mode", values_callable=_enum_values),
        nullable=True,
    )
    state: Mapped[SessionState] = mapped_column(
        SAEnum(SessionState, name="session_state", values_callable=_enum_values),
        default=SessionState.STARTED,
        index=True,
    )
    config_snapshot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    client_ref: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    # Server-generated human-readable code (SES-XXXXXXXX). Nullable so rows
    # created before the column existed stay valid; always filled on write.
    code: Mapped[str | None] = mapped_column(String(20), nullable=True, unique=True, index=True)
    offline: Mapped[bool] = mapped_column(Boolean, default=False)
    image: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=wib_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=wib_now, onupdate=wib_now)
    deleted_at: Mapped[datetime | None] = deleted_at_column()

    device_logs: Mapped[list["SessionDeviceLog"]] = relationship(
        "SessionDeviceLog",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="SessionDeviceLog.created_at",
    )