"""Tests for POST /auth/device/revoke/ local-disconnect behavior.

The SSO revoke call is disabled temporarily, so the endpoint must only mark
the local device disconnected. The device is resolved from the Bearer token's
``client_id`` claim first, then from the body ``device_id`` (local id).

The liveness middleware must skip this path: otherwise the successful 204
would be recorded as a live request and flip connectivity back to "connect".

REMOTE_DATABASE_URL points at a temp SQLite file; SSO_BASE_URL is unreachable,
so a 204 proves no upstream call is made.
"""

import base64
import json
import os
import sys
import tempfile
import time

from fastapi.testclient import TestClient
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_TMPDIR = tempfile.mkdtemp(prefix="devicesvc_revoke_")
os.environ["REMOTE_DATABASE_URL"] = f"sqlite:///{os.path.join(_TMPDIR, 'device.db')}"
os.environ["PAYMENT_PROVIDER"] = "stub"
os.environ["SSO_BASE_URL"] = "http://127.0.0.1:1"

from database import remote_session  # noqa: E402
from main import app  # noqa: E402
from models.device import Device  # noqa: E402

DEVICE_ID_TOKEN = "11111111-1111-4111-8111-111111111111"
DEVICE_ID_FALLBACK = "22222222-2222-4222-8222-222222222222"
UNKNOWN_DEVICE_ID = "33333333-3333-4333-8333-333333333333"


def _b64(data):
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def _make_token(client_id=None):
    payload = {"sub": "operator", "iat": 0, "exp": int(time.time()) + 3600}
    if client_id is not None:
        payload["client_id"] = client_id
    return f"{_b64({'alg': 'HS256', 'typ': 'JWT'})}.{_b64(payload)}.sig"


def _auth(client_id=None):
    return {"Authorization": f"Bearer {_make_token(client_id)}"}


def _connectivity(device_id):
    with remote_session() as db:
        return db.get(Device, device_id).connectivity


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        with remote_session() as db:
            db.add(
                Device(
                    id=DEVICE_ID_TOKEN,
                    device_code="TEST-REVOKE-TOKEN",
                    name="Revoke Token Device",
                    status="active",
                    connectivity="connect",
                )
            )
            db.add(
                Device(
                    id=DEVICE_ID_FALLBACK,
                    device_code="TEST-REVOKE-BODY",
                    name="Revoke Body Device",
                    status="active",
                    connectivity="connect",
                )
            )
            db.commit()
        yield c


def test_token_client_id_marks_disconnect(client):
    r = client.post(
        "/auth/device/revoke/",
        json={"device_id": UNKNOWN_DEVICE_ID},
        headers=_auth("TEST-REVOKE-TOKEN"),
    )
    assert r.status_code == 204, r.text
    assert _connectivity(DEVICE_ID_TOKEN) == "disconnect"


def test_body_device_id_fallback_marks_disconnect(client):
    r = client.post(
        "/auth/device/revoke/",
        json={"device_id": DEVICE_ID_FALLBACK},
        headers=_auth(),
    )
    assert r.status_code == 204, r.text
    assert _connectivity(DEVICE_ID_FALLBACK) == "disconnect"


def test_unknown_device_returns_404(client):
    r = client.post(
        "/auth/device/revoke/",
        json={"device_id": UNKNOWN_DEVICE_ID},
        headers=_auth("GHOST-DEVICE"),
    )
    assert r.status_code == 404, r.text


def test_missing_token_returns_401():
    with TestClient(app) as bare:
        r = bare.post(
            "/auth/device/revoke/",
            json={"device_id": UNKNOWN_DEVICE_ID},
        )
    assert r.status_code == 401, r.text
