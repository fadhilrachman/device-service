from sqlalchemy import String, Integer, Boolean, DateTime, JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from lib.soft_delete import deleted_at_column
from lib.time import wib_now
from lib.utils import new_id
from datetime import datetime


class DeviceAssignment(Base):
    __tablename__ = "device_assignments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    booth_id: Mapped[str] = mapped_column(String(36), ForeignKey('booths.id', ondelete='CASCADE'))
    device_id: Mapped[str] = mapped_column(String(36), ForeignKey('devices.id', ondelete='CASCADE'))
    assigned_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    assigned_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(40), default='active')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=wib_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=wib_now, onupdate=wib_now)
    deleted_at: Mapped[datetime | None] = deleted_at_column()

    booth: Mapped["Booth"] = relationship("Booth")
    device: Mapped["Device"] = relationship("Device")