"""Compute which kiosk modules have changed since the device's watermark.

``GET /devices/sync/status_trigger`` returns the same vocabulary as the admin
dashboard: ``config``, ``assignment``, ``vouchers`` and ``templates``. The
kiosk then fetches only those endpoints. Everything is derived from
``devices.last_synced_at`` and the affected rows' timestamps; there is no
stored boolean flag to clear.
"""

from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Session

from models.booth import Booth
from models.campaign import Campaign
from models.camera_profile import CameraProfile
from models.device import Device
from models.device_assignment import DeviceAssignment
from models.frame_template import FrameTemplate, PublishState
from models.printer_profile import PrinterProfile
from models.voucher import Voucher
from models.voucher_batch import VoucherBatch


SYNC_MODULES = ("config", "assignment", "vouchers", "templates")
_EPOCH = datetime(1970, 1, 1)


def _newest(row) -> datetime | None:
    stamps = [
        getattr(row, column, None)
        for column in ("created_at", "updated_at", "deleted_at")
    ]
    stamps = [stamp for stamp in stamps if stamp is not None]
    return max(stamps) if stamps else None


def _newer(row, watermark: datetime) -> bool:
    stamp = _newest(row)
    return stamp is not None and stamp > watermark


def _any_newer(rows, watermark: datetime) -> bool:
    return any(_newer(row, watermark) for row in rows)


def compute_has_update(db: Session, device: Device) -> list[str]:
    """Return the kiosk modules changed since ``device.last_synced_at``."""
    watermark = device.last_synced_at or _EPOCH
    modules: set[str] = set()

    if _newer(device, watermark):
        modules.update(("config", "assignment"))

    if device.camera_profile_id:
        camera = db.get(CameraProfile, device.camera_profile_id)
        if camera is not None and _newer(camera, watermark):
            modules.add("config")
    if device.printer_profile_id:
        printer = db.get(PrinterProfile, device.printer_profile_id)
        if printer is not None and _newer(printer, watermark):
            modules.add("config")

    assignments = (
        db.query(DeviceAssignment)
        .filter(DeviceAssignment.device_id == device.id)
        .all()
    )
    if _any_newer(assignments, watermark):
        modules.update(SYNC_MODULES)

    booth_ids = {assignment.booth_id for assignment in assignments if assignment.booth_id}
    booths = db.query(Booth).filter(Booth.id.in_(booth_ids)).all() if booth_ids else []
    if _any_newer(booths, watermark):
        modules.update(SYNC_MODULES)

    campaign_ids = {booth.campaign_id for booth in booths if booth.campaign_id}
    campaigns = (
        db.query(Campaign).filter(Campaign.id.in_(campaign_ids)).all()
        if campaign_ids
        else []
    )
    if _any_newer(campaigns, watermark):
        modules.update(SYNC_MODULES)

    vouchers = db.query(Voucher).filter(Voucher.device_id == device.id).all()
    if _any_newer(vouchers, watermark):
        modules.add("vouchers")
    batch_ids = {voucher.batch_id for voucher in vouchers if voucher.batch_id}
    batches = (
        db.query(VoucherBatch).filter(VoucherBatch.id.in_(batch_ids)).all()
        if batch_ids
        else []
    )
    if _any_newer(batches, watermark):
        modules.add("vouchers")

    frames = (
        db.query(FrameTemplate)
        .filter(
            or_(
                FrameTemplate.publish_state != PublishState.DRAFT,
                FrameTemplate.created_at <= watermark,
            )
        )
        .all()
    )
    if _any_newer(frames, watermark):
        modules.update(("config", "templates"))

    return [module for module in SYNC_MODULES if module in modules]
