from typing import Any, Optional
from pydantic import BaseModel, ConfigDict

from schemas.catalog import BoothResponse, CampaignResponse  # noqa: F401 (re-export)
from schemas.device import DeviceResponse
from models.frame_template import PublishState

__all__ = [
    "BoothResponse",
    "CameraProfileResponse",
    "CampaignResponse",
    "DeviceConfigResponse",
    "DeviceResponse",
    "FrameTemplateResponse",
    "PrinterPrintEntitlement",
    "PrinterProfileResponse",
]


class CameraProfileResponse(BaseModel):
    """Nested camera shape (adapter/capture_settings/video_settings as JSON).

    Mirrors ``models.camera_profile.CameraProfile`` and
    ``schemas.plug.PlugCameraProfileResponse`` so GET /config returns the
    same fields the kiosk reports via POST /plug/camera_and_printer.
    """

    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    image: Optional[str] = None
    status: bool
    battery: Optional[int] = None
    source: Optional[str] = None
    adapter: Optional[dict[str, Any]] = None
    capture_settings: Optional[dict[str, Any]] = None
    video_settings: Optional[dict[str, Any]] = None


class PrinterPrintEntitlement(BaseModel):
    prints_per_session: int = 1
    max_reprint: int = 0
    copy_count: int = 5
    print_required: bool = False
    unhealthy_action: str = "continue"


class PrinterProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    battery: Optional[int] = None
    driver_type: Optional[str] = None
    transport: Optional[str] = None
    device_identifier: Optional[str] = None
    label_width: Optional[int] = None
    label_height: Optional[int] = None
    dpi: Optional[int] = None
    darkness: Optional[int] = None
    speed: Optional[int] = None
    cut: Optional[bool] = None
    feed: Optional[int] = None
    margins: object = None
    dither: Optional[str] = None
    qr_size: Optional[int] = None
    template: Optional[str] = None
    print_entitlement: Optional[PrinterPrintEntitlement] = None


class FrameTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    version: str
    assets: str
    aspect: str
    dimensions: str
    safe_area: str
    transforms: dict[str, Any]
    preview_variant: str
    print_variant: str
    digital_variant: str
    checksum: str
    compatibility: str
    publish_state: PublishState


class DeviceConfigResponse(BaseModel):
    device: Optional[DeviceResponse] = None
    camera_profile: Optional[CameraProfileResponse] = None
    printer_profile: Optional[PrinterProfileResponse] = None
    campaign: Optional[CampaignResponse] = None
    frames: list[FrameTemplateResponse] = []
    offline_vouchers: int = 0
