"""Per-request kiosk liveness + sync bookkeeping.

Runs inside the request (after ProtectTokenMiddleware populated the token
claims) and, for any request carrying a device ``client_id``:

- success (2xx/3xx): ``connectivity = "connect"`` (always overwritten, so the
  vocabulary stays exactly disconnect / connect / error);
- a successful GET (except ``GET /devices/sync/status_trigger``, which is just
  polling) also logs one ``device_sync_logs`` row ``type="push"``, the
  server -> kiosk data delivery half, and stamps ``last_synced_at`` (the
  watermark the kiosk diffs against when it pulls config/vouchers). The row's
  ``tables`` counts the module's rows that changed since the device's last
  watermark: rows with ``updated_at > last_synced_at`` (exact columns differ
  per module; see ``_push_tables``), and ``meta.path`` keeps the raw endpoint.
- error (4xx/5xx): ``connectivity = "error"`` plus one ``device_sync_logs``
  row carrying the API path and the error message: ``type="push"`` for GETs,
  ``type="pull"`` for the bulk sync endpoint, NULL otherwise (``status``
  already says "failed");
- ``POST /sync/bulk`` logs its own row (``type="pull"``) inside the
  endpoint; the request also stamps the device's ``last_synced_at`` there.

Everything here is best-effort: bookkeeping must never break the kiosk
response, so all DB work is guarded and failures only log a warning.
"""

import json
import logging
from datetime import datetime

import anyio
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from api.config import _active_campaign, _device_vouchers
from database import remote_session
from lib.device_assignment import get_valid_assignment
from lib.time import wib_now
from models.booth import Booth
from models.campaign import Campaign
from models.camera_profile import CameraProfile
from models.device import Device
from models.device_sync_log import DeviceSyncLog
from models.frame_template import FrameTemplate, PublishState
from models.printer_profile import PrinterProfile
from models.voucher import Voucher

logger = logging.getLogger(__name__)

WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
STATUS_TRIGGER_PATH = "/devices/sync/status_trigger"
# The bulk sync lives at /sync/bulk (router prefix "/sync"), not /devices/*.
BULK_PATH = "/sync/bulk"
# Revoke sets connectivity='disconnect' itself; a successful 204 here must not
# be recorded as a live request, otherwise liveness flips it back to 'connect'.
REVOKE_PATH = "/auth/device/revoke"
_EPOCH = datetime(1970, 1, 1)


def _error_detail(status_code: int, body: bytes) -> str:
    """One-line message extracted from an error response body.

    FastAPI returns ``{"detail": ...}`` where ``detail`` may be a string, a
    dict with a ``message``/``msg``, or a list of validation errors. Some
    handlers put the message at the top level instead. Anything else falls
    back to the HTTP status so the log row never loses the code.
    """
    if not body:
        return f"HTTP {status_code}"
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        # Not JSON: keep plain-text bodies, ignore HTML error pages.
        text = body.decode("utf-8", errors="replace").strip()
        if text and not text.lstrip().startswith("<"):
            return text[:500]
        return f"HTTP {status_code}"
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, str) and detail.strip():
        return detail.strip()[:500]
    if isinstance(detail, dict):
        for key in ("message", "msg", "error"):
            value = detail.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:500]
        return f"HTTP {status_code}"
    if isinstance(detail, list):
        messages = []
        for item in detail:
            if isinstance(item, dict):
                msg = item.get("msg")
                if isinstance(msg, str) and msg.strip():
                    messages.append(msg.strip())
            elif isinstance(item, str) and item.strip():
                messages.append(item.strip())
        if messages:
            return "; ".join(messages)[:500]
    if isinstance(payload, dict):
        for key in ("message", "error", "msg"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:500]
    return f"HTTP {status_code}"


def _log_type(method: str, path: str) -> str | None:
    """Label a failed-request log row by delivery direction.

    GET = the server pushes data to the kiosk; the bulk sync (whatever failed
    method) is the kiosk -> server pull; other writes leave type NULL.
    """
    if method.upper() == "GET":
        return "push"
    if path.rstrip("/") == BULK_PATH:
        return "pull"
    return None


def _profile_newness(db: Session, profile, watermark: datetime) -> int:
    """1 (changed since the watermark) / 0 for a live (non-deleted) profile."""
    if profile is None or profile.deleted_at is not None:
        return 0
    return 1 if profile.updated_at and profile.updated_at > watermark else 0


def _public_frames_new(db: Session, watermark: datetime) -> int:
    """Published, live frames created after the watermark (the /config and
    /templates frame payloads only ever carry public frames)."""
    return (
        db.query(FrameTemplate)
        .filter(
            FrameTemplate.publish_state == PublishState.PUBLIC,
            FrameTemplate.deleted_at.is_(None),
            FrameTemplate.created_at > watermark,
        )
        .count()
    )


def _push_tables(db: Session, device: Device, path: str) -> dict | None:
    """New rows per module for a kiosk GET, mirroring what it just received.

    The watermark is the device's ``last_synced_at`` read BEFORE the request
    stamps it, so a GET counts rows changed since the kiosk last pulled; a
    NULL watermark is the epoch (count everything). Modules without a
    timestamp column piggyback on the assignment's ``assigned_from``: when the
    assignment row is new, its booth/campaign changed too. Returns None for
    paths without a meaningful payload (counts are best-effort observations;
    the GET itself always ships a full snapshot).
    """
    route = path.rstrip("/")
    watermark = device.last_synced_at or _EPOCH
    if route == "/config":
        device_new = 1 if device.updated_at and device.updated_at > watermark else 0
        camera = db.get(CameraProfile, device.camera_profile_id) if device.camera_profile_id else None
        printer = db.get(PrinterProfile, device.printer_profile_id) if device.printer_profile_id else None
        counts = {
            "device": device_new,
            "camera_profile": _profile_newness(db, camera, watermark),
            "printer_profile": _profile_newness(db, printer, watermark),
            "frames": _public_frames_new(db, watermark),
        }
        counts["total"] = sum(counts.values())
        return {"config": counts}
    if route == "/devices/me":
        counts = {"assignment": 0, "booth": 0, "campaign": 0}
        assignment = get_valid_assignment(db, device.id)
        if assignment:
            assignment_new = watermark == _EPOCH or (
                assignment.assigned_from is not None and assignment.assigned_from > watermark
            )
            if assignment_new:
                booth = db.get(Booth, assignment.booth_id)
                campaign = db.get(Campaign, booth.campaign_id) if booth and booth.campaign_id else None
                counts = {
                    "assignment": 1,
                    "booth": 1 if booth and booth.deleted_at is None else 0,
                    "campaign": 1 if campaign and campaign.deleted_at is None else 0,
                }
        counts["total"] = sum(counts.values())
        return {"assignment": counts}
    if route == "/vouchers":
        campaign = _active_campaign(db, device.id)
        if not campaign:
            return None
        query = _device_vouchers(db, device.id, campaign)
        new = query.filter(
            Voucher.updated_at.isnot(None), Voucher.updated_at > watermark
        ).count()
        total = query.count()
        return {"vouchers": {"new": new, "total": total}}
    if route == "/templates":
        new = _public_frames_new(db, watermark)
        return {"templates": {"frames_published": new, "total": new}}
    return None


def _record_liveness(
    client_id: str,
    method: str,
    path: str,
    status_code: int,
    body: bytes,
    started_at: datetime,
) -> None:
    try:
        with remote_session() as db:
            device = db.query(Device).filter(Device.device_code == client_id.strip()).first()
            if device is None:
                return
            now = wib_now()
            if status_code < 400:
                device.connectivity = "connect"
                is_push = method.upper() == "GET" and path.rstrip("/") != STATUS_TRIGGER_PATH
                if is_push:
                    tables = _push_tables(db, device, path)
                    # Stamp the request start, not its completion: a mutation
                    # that lands while the response is being built must remain
                    # pending for the next poll.
                    if device.last_synced_at is None or device.last_synced_at < started_at:
                        device.last_synced_at = started_at
                    db.add(
                        DeviceSyncLog(
                            device_id=device.id,
                            trigger="api",
                            type="push",
                            status="success",
                            tables=tables,
                            meta={"path": path},
                            started_at=now,
                            finished_at=now,
                        )
                    )
            else:
                device.connectivity = "error"
                db.add(
                    DeviceSyncLog(
                        device_id=device.id,
                        trigger="api",
                        type=_log_type(method, path),
                        status="failed",
                        error=f"{method.upper()} {path} -> {_error_detail(status_code, body)}",
                        started_at=now,
                        finished_at=now,
                    )
                )
            db.commit()
    except Exception as exc:
        logger.warning("device liveness record failed: %s", exc)


class DeviceLivenessMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        client_id = getattr(request.state, "sso_client_id", None)
        if not isinstance(client_id, str) or not client_id.strip():
            return await call_next(request)
        if request.url.path.rstrip("/") == REVOKE_PATH:
            return await call_next(request)
        started_at = wib_now()
        response = await call_next(request)
        # `call_next` hands back a _StreamingResponse, which has no `.body`
        # attribute, so the old `getattr(response, "body", b"")` always yielded
        # an empty body and _error_detail could never see the payload. Drain
        # error responses once so the detail reaches the log row, then swap in
        # a replay iterator so the client still receives the original bytes.
        body = b""
        if response.status_code >= 400:
            chunks: list = []
            async for chunk in response.body_iterator:
                chunks.append(chunk)
            body = b"".join(
                chunk.encode(response.charset) if isinstance(chunk, str) else bytes(chunk)
                for chunk in chunks
                if not isinstance(chunk, dict)
            )

            async def _replay():
                for chunk in chunks:
                    yield chunk

            response.body_iterator = _replay()
        try:
            await anyio.to_thread.run_sync(
                _record_liveness,
                client_id,
                request.method,
                request.url.path,
                response.status_code,
                body,
                started_at,
            )
        except Exception as exc:
            logger.warning("device liveness record failed: %s", exc)
        return response
