"""Tests for sessions.image persistence via POST /sync/bulk and /sessions."""

import base64
from datetime import datetime, timedelta
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_TMPDIR = tempfile.mkdtemp(prefix="devicesvc_imgsync_")
os.environ["REMOTE_DATABASE_URL"] = f"sqlite:///{os.path.join(_TMPDIR, 'device.db')}"
os.environ["PAYMENT_PROVIDER"] = "stub"
os.environ["SSO_BASE_URL"] = "http://127.0.0.1:1"

from fastapi.testclient import TestClient  # noqa: E402

from database import remote_session  # noqa: E402
from lib.time import wib_now  # noqa: E402
from main import app  # noqa: E402
from models.booth import Booth  # noqa: E402
from models.campaign import Campaign  # noqa: E402
from models.device import Device  # noqa: E402
from models.device_assignment import DeviceAssignment  # noqa: E402
from models.session import SessionModel  # noqa: E402
from models.session_device_log import SessionDeviceLog  # noqa: E402


def _make_token(client_id: str = "TEST-IMG-01") -> str:
    def _b64(data: dict) -> str:
        raw = json.dumps(data).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "user_id": "test-device-img",
        "device_id": "dev-img-1",
        "client_id": client_id,
        "iat": 0,
        "exp": int(time.time()) + 3600,
    }
    return f"{_b64(header)}.{_b64(payload)}.sig"


AUTH_HEADERS = {"Authorization": f"Bearer {_make_token()}"}

PASS = 0


def ok(msg: str) -> None:
    global PASS
    PASS += 1
    print("  OK ", msg)


with TestClient(app, headers=AUTH_HEADERS) as client:
    with remote_session() as db:
        db.add(
            Device(
                id="dev-img-1",
                device_code="TEST-IMG-01",
                name="Image Sync Device",
                status="active",
            )
        )
        db.add(Campaign(id="camp-img-1", name="Wedding Campaign", price=0))
        db.add(
            Booth(
                id="booth-img-1",
                name="Lobby Booth",
                status="active",
                campaign_id="camp-img-1",
            )
        )
        db.add(
            DeviceAssignment(
                booth_id="booth-img-1",
                device_id="dev-img-1",
                status="active",
                assigned_from=wib_now() - timedelta(days=1),
                assigned_until=datetime(2030, 1, 1),
            )
        )
        db.commit()

    # 1. Bulk sync saves trimmed sessions.image on initial insert
    img_url = "https://storage.arnatech.id/files/ses_img_1.jpg"
    r = client.post(
        "/sync/bulk",
        json={
            "sessions": [
                {
                    "session_local_id": "ses_img_1",
                    "state": "complete",
                    "campaign_id": "camp-img-1",
                    "booth_id": "booth-img-1",
                    "offline": True,
                    "image": f"  {img_url}  ",
                }
            ]
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["summary"]["session"] == {"ok": 1, "failed": 0}, r.json()
    sid1 = r.json()["results"]["sessions"][0]["id"]
    with remote_session() as db:
        row = db.get(SessionModel, sid1)
        assert row is not None and row.image == img_url, row and row.image
        logs_count = (
            db.query(SessionDeviceLog)
            .filter(SessionDeviceLog.session_id == sid1, SessionDeviceLog.reason == "synced")
            .count()
        )
        assert logs_count == 1, logs_count
    ok("POST /sync/bulk persists trimmed sessions.image on insert")

    # 2. Idempotent retry with identical image writes no duplicate synced log
    r = client.post(
        "/sync/bulk",
        json={
            "sessions": [
                {
                    "session_local_id": "ses_img_1",
                    "state": "complete",
                    "campaign_id": "camp-img-1",
                    "booth_id": "booth-img-1",
                    "offline": True,
                    "image": img_url,
                }
            ]
        },
    )
    assert r.status_code == 201, r.text
    with remote_session() as db:
        row = db.get(SessionModel, sid1)
        assert row.image == img_url
        logs_count = (
            db.query(SessionDeviceLog)
            .filter(SessionDeviceLog.session_id == sid1, SessionDeviceLog.reason == "synced")
            .count()
        )
        assert logs_count == 1, logs_count
    ok("POST /sync/bulk retry with same image is idempotent (no duplicate log)")

    # 3. Retry omitting image or sending whitespace preserves existing sessions.image
    for omitted_payload in (
        {
            "session_local_id": "ses_img_1",
            "state": "complete",
            "campaign_id": "camp-img-1",
            "booth_id": "booth-img-1",
            "offline": True,
        },
        {
            "session_local_id": "ses_img_1",
            "state": "complete",
            "campaign_id": "camp-img-1",
            "booth_id": "booth-img-1",
            "offline": True,
            "image": "   ",
        },
    ):
        r = client.post("/sync/bulk", json={"sessions": [omitted_payload]})
        assert r.status_code == 201, r.text
    with remote_session() as db:
        row = db.get(SessionModel, sid1)
        assert row.image == img_url, row.image
        logs_count = (
            db.query(SessionDeviceLog)
            .filter(SessionDeviceLog.session_id == sid1, SessionDeviceLog.reason == "synced")
            .count()
        )
        assert logs_count == 1, logs_count
    ok("POST /sync/bulk retry without/blank image preserves existing sessions.image")

    # 4. Initial sync without image, then later sync attaching image updates row & logs
    r = client.post(
        "/sync/bulk",
        json={
            "sessions": [
                {
                    "session_local_id": "ses_img_2",
                    "state": "complete",
                    "campaign_id": "camp-img-1",
                    "booth_id": "booth-img-1",
                    "offline": True,
                }
            ]
        },
    )
    assert r.status_code == 201, r.text
    sid2 = r.json()["results"]["sessions"][0]["id"]
    with remote_session() as db:
        assert db.get(SessionModel, sid2).image is None

    file_ref = "file_01J9WEDDINGPHOTO"
    r = client.post(
        "/sync/bulk",
        json={
            "sessions": [
                {
                    "session_local_id": "ses_img_2",
                    "state": "complete",
                    "campaign_id": "camp-img-1",
                    "booth_id": "booth-img-1",
                    "offline": True,
                    "image": file_ref,
                }
            ]
        },
    )
    assert r.status_code == 201, r.text
    with remote_session() as db:
        assert db.get(SessionModel, sid2).image == file_ref
        logs_count = (
            db.query(SessionDeviceLog)
            .filter(SessionDeviceLog.session_id == sid2, SessionDeviceLog.reason == "synced")
            .count()
        )
        assert logs_count == 2, logs_count
    ok("POST /sync/bulk populates sessions.image on subsequent sync and writes synced log")

    # 5. Image exceeding 500 chars -> 422 before DB truncation
    r = client.post(
        "/sync/bulk",
        json={
            "sessions": [
                {
                    "session_local_id": "ses_img_too_long",
                    "state": "complete",
                    "image": "x" * 501,
                }
            ]
        },
    )
    assert r.status_code == 422, r.text
    ok("POST /sync/bulk image > 500 chars -> 422")

    # 6. Direct /sessions endpoints persist, trim, preserve, clear, and return image
    direct_img = "https://storage.arnatech.id/files/direct_1.jpg"
    r = client.post("/sessions", json={"image": f" {direct_img} "})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["image"] == direct_img, body
    direct_sid = body["id"]

    r = client.get(f"/sessions/{direct_sid}")
    assert r.status_code == 200 and r.json()["image"] == direct_img, r.text

    # Patching state only preserves image
    r = client.patch(f"/sessions/{direct_sid}", json={"state": "complete"})
    assert r.status_code == 200 and r.json()["image"] == direct_img, r.text

    # Patching image updates & trims it
    updated_img = "https://storage.arnatech.id/files/direct_2.jpg"
    r = client.patch(f"/sessions/{direct_sid}", json={"image": f"  {updated_img}  "})
    assert r.status_code == 200 and r.json()["image"] == updated_img, r.text

    # Patching empty string clears image to null
    r = client.patch(f"/sessions/{direct_sid}", json={"image": "   "})
    assert r.status_code == 200 and r.json()["image"] is None, r.text

    # Oversized image on direct /sessions -> 422
    r = client.patch(f"/sessions/{direct_sid}", json={"image": "y" * 501})
    assert r.status_code == 422, r.text
    ok("POST/GET/PATCH /sessions handle image persistence, trim, clear, and max length")

    # 7. OpenAPI exposes BulkSessionItem.image (maxLength=500) and still hides /sessions
    openapi = client.get("/openapi.json").json()
    bulk_item_schema = openapi["components"]["schemas"]["BulkSessionItem"]["properties"]["image"]
    any_of = bulk_item_schema.get("anyOf") or []
    str_variant = next((v for v in any_of if v.get("type") == "string"), bulk_item_schema)
    assert str_variant.get("maxLength") == 500, bulk_item_schema
    assert not any(p.startswith("/sessions") for p in openapi["paths"])
    ok("OpenAPI exposes BulkSessionItem.image (maxLength=500) and hides /sessions")

print(f"\nALL {PASS} session image sync tests passed ({_TMPDIR})")
