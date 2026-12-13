from datetime import datetime, timedelta, timezone

from app.workers.tasks import token_needs_refresh

NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


def test_sin_caducidad_conocida_renueva():
    assert token_needs_refresh({}, NOW) is True
    assert token_needs_refresh(None, NOW) is True


def test_caduca_pronto_renueva():
    meta = {"token_expires_at": (NOW + timedelta(days=3)).isoformat()}
    assert token_needs_refresh(meta, NOW) is True


def test_caduca_lejos_no_renueva():
    meta = {"token_expires_at": (NOW + timedelta(days=40)).isoformat()}
    assert token_needs_refresh(meta, NOW) is False


def test_desde_refreshed_at_epoch():
    meta = {"refreshed_at_epoch": int(NOW.timestamp()), "expires_in_seconds": 5184000}
    assert token_needs_refresh(meta, NOW) is False
    meta_viejo = {"refreshed_at_epoch": int((NOW - timedelta(days=55)).timestamp()), "expires_in_seconds": 5184000}
    assert token_needs_refresh(meta_viejo, NOW) is True
