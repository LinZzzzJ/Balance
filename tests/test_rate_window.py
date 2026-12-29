import pytest
from fastapi import HTTPException
from fittrack.mobile_auth import PairingLimiter


def test_throttle_holds_until_expiry(monkeypatch):
    limiter = PairingLimiter()
    clock = [0.0]
    monkeypatch.setattr("fittrack.mobile_auth.time.monotonic", lambda: clock[0])
    for _ in range(10):
        limiter.check("synthetic")
    for _ in range(3):
        with pytest.raises(HTTPException) as exc:
            limiter.check("synthetic")
        assert exc.value.status_code == 429
        assert exc.value.headers["Retry-After"] == "60"
    limiter.check("other")
    clock[0] = 61
    limiter.check("synthetic")
