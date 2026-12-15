"""Authorization URL must force re-authentication.

Regression: Meta silently reused the Instagram/Facebook session saved in the
browser, so connecting a restaurant while logged into another account never
asked for credentials and the wrong account got linked.
"""

from urllib.parse import parse_qs, urlparse

from app.api.v1.endpoints.dashboard_clients import (
    _build_meta_oauth_authorization_url,
)

REDIRECT_URI = "https://app.playmatic.es/oauth/meta/callback"
STATE = "signed-state-token"


def test_instagram_login_forces_reauth() -> None:
    url, app_id = _build_meta_oauth_authorization_url(
        provider="instagram", redirect_uri=REDIRECT_URI, state_token=STATE
    )
    parsed = urlparse(url)
    params = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.netloc == "www.instagram.com"
    assert parsed.path == "/oauth/authorize"
    assert params["force_reauth"] == ["true"]
    # Callback contract unchanged: same redirect, code flow, scopes and state.
    assert params["client_id"] == [app_id]
    assert params["redirect_uri"] == [REDIRECT_URI]
    assert params["response_type"] == ["code"]
    assert params["scope"] == [
        "instagram_business_basic,instagram_business_manage_messages"
    ]
    assert params["state"] == [STATE]


def test_facebook_login_forces_reauthenticate_and_rerequest() -> None:
    url, app_id = _build_meta_oauth_authorization_url(
        provider="facebook", redirect_uri=REDIRECT_URI, state_token=STATE
    )
    parsed = urlparse(url)
    params = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.netloc == "www.facebook.com"
    assert parsed.path.endswith("/dialog/oauth")
    assert params["auth_type"] == ["reauthenticate,rerequest"]
    assert params["client_id"] == [app_id]
    assert params["redirect_uri"] == [REDIRECT_URI]
    assert params["response_type"] == ["code"]
    assert params["state"] == [STATE]
    assert "instagram_manage_messages" in params["scope"][0]
