"""Unit tests for the error-body extraction used by the liveness middleware."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_TMPDIR = tempfile.mkdtemp(prefix="devicesvc_errdetail_")
os.environ["REMOTE_DATABASE_URL"] = f"sqlite:///{os.path.join(_TMPDIR, 'device.db')}"
os.environ["PAYMENT_PROVIDER"] = "stub"
os.environ["SSO_BASE_URL"] = "http://127.0.0.1:1"

from lib.device_liveness import _error_detail  # noqa: E402


def test_http_exception_string_detail():
    assert _error_detail(401, b'{"detail": "Invalid password"}') == "Invalid password"


def test_nested_message_detail():
    body = b'{"detail": {"message": "boom", "errors": {"a": ["x"]}}}'
    assert _error_detail(400, body) == "boom"


def test_validation_detail_list():
    body = (
        b'{"detail": [{"type": "string_too_short", "loc": ["body", "password"], '
        b'"msg": "String should have at least 1 character", "input": ""}]}'
    )
    assert _error_detail(422, body) == "String should have at least 1 character"


def test_validation_detail_list_joins_msgs():
    body = b'{"detail": [{"msg": "first"}, {"msg": "second"}]}'
    assert _error_detail(422, body) == "first; second"


def test_top_level_message():
    body = b'{"error": "unauthorized", "message": "Invalid token format."}'
    assert _error_detail(401, body) == "Invalid token format."


def test_plain_text_body():
    assert _error_detail(500, b"Internal Server Error") == "Internal Server Error"


def test_html_body_falls_back_to_status():
    body = b"<html><body><h1>500</h1></body></html>"
    assert _error_detail(500, body) == "HTTP 500"


def test_empty_body_falls_back_to_status():
    assert _error_detail(404, b"") == "HTTP 404"


def test_unknown_json_shape_falls_back_to_status():
    assert _error_detail(400, b'{"foo": 1}') == "HTTP 400"
    assert _error_detail(400, b'{"detail": {"errors": {"a": ["x"]}}}') == "HTTP 400"


def test_truncates_long_detail():
    body = ('{"detail": "%s"}' % ("x" * 600)).encode()
    assert len(_error_detail(400, body)) == 500
