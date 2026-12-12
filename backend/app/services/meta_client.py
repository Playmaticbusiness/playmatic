import time
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict
import structlog

from app.core.config import settings
from app.core.exceptions import PlaymaticError
from app.domain.enums import ChannelType

logger = structlog.get_logger(__name__)

INSTAGRAM_MAX_TEXT_LENGTH = 1000
PROFILE_CACHE_TTL_SECONDS = 3600.0
NEGATIVE_PROFILE_CACHE_TTL_SECONDS = 900.0

_SHARED_HTTP_CLIENT: httpx.AsyncClient | None = None
_PROFILE_MEM_CACHE: dict[str, tuple[str | None, float]] = {}


def get_shared_meta_http_client() -> httpx.AsyncClient:
    """Return a process-wide persistent `httpx.AsyncClient` with TCP/TLS keep-alive pooling."""
    global _SHARED_HTTP_CLIENT
    if _SHARED_HTTP_CLIENT is None or _SHARED_HTTP_CLIENT.is_closed:
        _SHARED_HTTP_CLIENT = httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=3.0),
            limits=httpx.Limits(
                max_keepalive_connections=25,
                max_connections=60,
                keepalive_expiry=60.0,
            ),
        )
    return _SHARED_HTTP_CLIENT


async def close_shared_meta_http_client() -> None:
    """Close the shared `httpx.AsyncClient` on worker/server shutdown."""
    global _SHARED_HTTP_CLIENT
    if _SHARED_HTTP_CLIENT is not None and not _SHARED_HTTP_CLIENT.is_closed:
        await _SHARED_HTTP_CLIENT.aclose()
        _SHARED_HTTP_CLIENT = None


class OutboundDispatchResult(BaseModel):
    """Result of dispatching an outbound message to WhatsApp Cloud API or Instagram Direct."""

    model_config = ConfigDict(frozen=True)

    external_message_id: str | None
    raw_response: dict[str, Any]


class MetaGraphClient:
    """Async HTTP client for sending messages via Meta Graph API (WhatsApp Cloud API & Instagram Direct)."""

    def __init__(
        self,
        *,
        api_version: str = settings.META_GRAPH_API_VERSION,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = f"https://graph.facebook.com/{api_version}"
        self._http_client = http_client

    def _get_client(self) -> httpx.AsyncClient:
        if self._http_client is not None:
            return self._http_client
        return get_shared_meta_http_client()

    @staticmethod
    def is_master_managed_marker(access_token: str | None = None) -> bool:
        """Return True if the credential uses Playmatic's centralized master token instead of a custom token."""
        candidate = (access_token or "").strip()
        return (
            not candidate
            or candidate.startswith("EAABs_demo_")
            or candidate.startswith("EAAG_DEMO_")
            or candidate == "META_PAGE_ACCESS_TOKEN_NOT_SET"
            or candidate == "PLAYMATIC_MASTER_MANAGED"
            or candidate.startswith("pm_tok_")
        )

    @staticmethod
    def resolve_effective_token(access_token: str | None = None) -> str:
        """Resolve tenant access token or fall back to `settings.META_PAGE_ACCESS_TOKEN`.

        If the DB credential contains a Playmatic master-managed marker or placeholder token and
        `META_PAGE_ACCESS_TOKEN` is configured in `.env`, the master `META_PAGE_ACCESS_TOKEN` takes precedence.
        """
        candidate = (access_token or "").strip()
        env_token = settings.META_PAGE_ACCESS_TOKEN.strip()
        is_placeholder = MetaGraphClient.is_master_managed_marker(candidate)
        if is_placeholder and env_token:
            return env_token
        if candidate and not is_placeholder:
            return candidate
        return env_token

    async def exchange_or_upgrade_token(
        self,
        raw_token: str,
        target_page_id: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Attempt to upgrade a short-lived Instagram (`IG...`) or Facebook (`EAA...`) token into a long-lived/permanent token.

        Returns `(upgraded_token, metadata_dict)`. Never fails if Meta App Secret is not set for that token;
        simply returns the original token with diagnostic metadata.
        """
        clean_token = raw_token.strip()
        if not clean_token or self.is_master_managed_marker(clean_token):
            return clean_token, {"token_mode": "MASTER", "upgraded": False}

        client = self._get_client()
        app_secret = settings.META_MASTER_APP_SECRET.strip()
        app_id = settings.META_APP_ID.strip()
        has_real_secret = bool(
            app_secret
            and app_secret != "playmatic_master_app_secret_change_me"
            and not app_secret.startswith("REPLACE_")
        )

        # Case 1: Instagram Login token (IGAA... / IGQV...)
        if clean_token.startswith("IG"):
            ig_secret = settings.META_INSTAGRAM_APP_SECRET.strip() or app_secret
            if ig_secret and ig_secret != "playmatic_master_app_secret_change_me":
                try:
                    resp = await client.get(
                        "https://graph.instagram.com/access_token",
                        params={
                            "grant_type": "ig_exchange_token",
                            "client_secret": ig_secret,
                            "access_token": clean_token,
                        },
                        timeout=8.0,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        new_tok = (data.get("access_token") or "").strip()
                        expires_in = int(data.get("expires_in") or 5184000)
                        if new_tok:
                            return new_tok, {
                                "token_mode": "IG_LONG_LIVED",
                                "upgraded": True,
                                "expires_in_seconds": expires_in,
                                "refreshed_at_epoch": int(time.time()),
                            }
                except Exception as exc:
                    logger.debug("meta_ig_token_exchange_skipped", error=str(exc))

            return clean_token, {
                "token_mode": "IG_DIRECT",
                "upgraded": False,
                "refreshed_at_epoch": int(time.time()),
            }

        # Case 2: Facebook User / System User / Page token (EAA...)
        working_token = clean_token
        upgraded = False
        expires_in_sec: int | None = None

        if has_real_secret and app_id:
            try:
                fb_resp = await client.get(
                    f"{self._base_url}/oauth/access_token",
                    params={
                        "grant_type": "fb_exchange_token",
                        "client_id": app_id,
                        "client_secret": app_secret,
                        "fb_exchange_token": clean_token,
                    },
                    timeout=8.0,
                )
                if fb_resp.status_code == 200:
                    fb_data = fb_resp.json()
                    exchanged = (fb_data.get("access_token") or "").strip()
                    if exchanged:
                        working_token = exchanged
                        upgraded = True
                        expires_in_sec = fb_data.get("expires_in")
            except Exception as exc:
                logger.debug("meta_fb_token_exchange_skipped", error=str(exc))

        # If target_page_id is known, try to derive a non-expiring Page Access Token from /me/accounts
        if target_page_id:
            try:
                acc_resp = await client.get(
                    f"{self._base_url}/me/accounts",
                    params={
                        "fields": "id,access_token,instagram_business_account{id}",
                        "access_token": working_token,
                    },
                    timeout=8.0,
                )
                if acc_resp.status_code == 200:
                    for page_item in acc_resp.json().get("data", []):
                        p_id = str(page_item.get("id") or "")
                        ig_id = str(
                            (page_item.get("instagram_business_account") or {}).get("id") or ""
                        )
                        p_tok = (page_item.get("access_token") or "").strip()
                        if p_tok and target_page_id in (p_id, ig_id):
                            return p_tok, {
                                "token_mode": "PAGE_PERMANENT",
                                "upgraded": True,
                                "expires_in_seconds": None,
                                "refreshed_at_epoch": int(time.time()),
                            }
            except Exception as exc:
                logger.debug("meta_page_token_derivation_skipped", error=str(exc))

        return working_token, {
            "token_mode": "CUSTOM_LONG_LIVED" if upgraded else "CUSTOM",
            "upgraded": upgraded,
            "expires_in_seconds": expires_in_sec,
            "refreshed_at_epoch": int(time.time()),
        }

    async def refresh_long_lived_token(
        self,
        access_token: str,
    ) -> tuple[str, dict[str, Any]]:
        """Refresh a long-lived Instagram (`IG...`) or Facebook (`EAA...`) token before it expires."""
        clean_token = (access_token or "").strip()
        if not clean_token or self.is_master_managed_marker(clean_token):
            return clean_token, {"refreshed": False, "reason": "master_managed"}

        client = self._get_client()
        if clean_token.startswith("IG"):
            try:
                resp = await client.get(
                    "https://graph.instagram.com/refresh_access_token",
                    params={
                        "grant_type": "ig_refresh_token",
                        "access_token": clean_token,
                    },
                    timeout=8.0,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    new_tok = (data.get("access_token") or "").strip()
                    expires_in = int(data.get("expires_in") or 5184000)
                    if new_tok:
                        return new_tok, {
                            "refreshed": True,
                            "expires_in_seconds": expires_in,
                            "refreshed_at_epoch": int(time.time()),
                        }
            except Exception as exc:
                return clean_token, {"refreshed": False, "error": str(exc)}

        return await self.exchange_or_upgrade_token(clean_token)

    async def send_sender_action(
        self,
        *,
        recipient_id: str,
        sender_action: str = "typing_on",
        access_token: str | None = None,
        sender_identifier: str = "me",
        channel_type: ChannelType = ChannelType.INSTAGRAM,
    ) -> bool:
        """Send a sender action (e.g. `typing_on`, `typing_off`, `mark_seen`) via Meta Graph API.

        For Instagram Direct:
        `POST https://graph.facebook.com/{api_version}/me/messages`
        Payload: `{"recipient": {"id": recipient_id}, "sender_action": "typing_on"}`
        """
        effective_token = self.resolve_effective_token(access_token)
        if not effective_token or channel_type == ChannelType.WHATSAPP:
            return False

        headers = {
            "Authorization": f"Bearer {effective_token}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "recipient": {"id": recipient_id},
            "sender_action": sender_action,
        }
        is_ig_token = effective_token.startswith("IG")
        host_base = (
            f"https://graph.instagram.com/{settings.META_GRAPH_API_VERSION}"
            if is_ig_token
            else self._base_url
        )
        url = f"{host_base}/me/messages"
        try:
            response = await self._post_json(url=url, headers=headers, payload=payload)
            env_token = settings.META_PAGE_ACCESS_TOKEN.strip()
            if (
                not is_ig_token
                and response.status_code in (400, 401, 403)
                and env_token
                and env_token != effective_token
            ):
                headers["Authorization"] = f"Bearer {env_token}"
                response = await self._post_json(url=url, headers=headers, payload=payload)

            if response.status_code >= 400 and sender_identifier and sender_identifier != "me":
                fallback_url = f"{host_base}/{sender_identifier}/messages"
                response = await self._post_json(
                    url=fallback_url,
                    headers=headers,
                    payload=payload,
                )

            if response.status_code >= 400:
                logger.warning(
                    "meta_graph_sender_action_failed",
                    sender_action=sender_action,
                    recipient_id=recipient_id,
                    status_code=response.status_code,
                    response_body=response.text[:300],
                )
                return False

            logger.info(
                "meta_graph_sender_action_dispatched",
                sender_action=sender_action,
                recipient_id=recipient_id,
            )
            return True
        except Exception as exc:
            logger.warning(
                "meta_graph_sender_action_exception",
                sender_action=sender_action,
                recipient_id=recipient_id,
                error=str(exc),
            )
            return False

    async def send_instagram_dm(
        self,
        *,
        recipient_id: str,
        text: str,
        access_token: str | None = None,
        page_id: str = "me",
    ) -> OutboundDispatchResult:
        """Send an Instagram Direct message via `POST https://graph.facebook.com/{version}/{page_id}/messages`."""
        return await self.send_text_message(
            channel_type=ChannelType.INSTAGRAM,
            access_token=access_token or "",
            sender_identifier=page_id,
            recipient_id=recipient_id,
            text=text,
        )

    async def send_text_message(
        self,
        *,
        channel_type: ChannelType,
        access_token: str | None = None,
        sender_identifier: str = "me",
        recipient_id: str,
        text: str,
    ) -> OutboundDispatchResult:
        """Dispatch a text message to the customer on WhatsApp Cloud API or Instagram Direct."""
        effective_token = self.resolve_effective_token(access_token)
        if not effective_token:
            raise PlaymaticError(
                message="Missing Meta Page Access Token (configure META_PAGE_ACCESS_TOKEN or tenant credential).",
                status_code=500,
                code="META_ACCESS_TOKEN_MISSING",
            )

        headers = {
            "Authorization": f"Bearer {effective_token}",
            "Content-Type": "application/json",
        }

        if channel_type == ChannelType.WHATSAPP:
            url = f"{self._base_url}/{sender_identifier}/messages"
            payload: dict[str, Any] = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": recipient_id,
                "type": "text",
                "text": {"preview_url": False, "body": text},
            }
            response = await self._post_json(url=url, headers=headers, payload=payload)
        else:
            safe_text = (
                text[: INSTAGRAM_MAX_TEXT_LENGTH - 3] + "..."
                if len(text) > INSTAGRAM_MAX_TEXT_LENGTH
                else text
            )
            payload = {
                "recipient": {"id": recipient_id},
                "messaging_type": "RESPONSE",
                "message": {"text": safe_text},
            }
            primary_target = "me" if not sender_identifier else sender_identifier
            is_ig_token = effective_token.startswith("IG")
            host_base = (
                f"https://graph.instagram.com/{settings.META_GRAPH_API_VERSION}"
                if is_ig_token
                else self._base_url
            )
            url = f"{host_base}/me/messages"
            response = await self._post_json(url=url, headers=headers, payload=payload)
            env_token = settings.META_PAGE_ACCESS_TOKEN.strip()
            if (
                not is_ig_token
                and response.status_code in (400, 401, 403)
                and env_token
                and env_token != effective_token
            ):
                headers["Authorization"] = f"Bearer {env_token}"
                response = await self._post_json(url=url, headers=headers, payload=payload)

            if response.status_code >= 400 and primary_target != "me":
                fallback_url = f"{host_base}/{primary_target}/messages"
                logger.info(
                    "meta_graph_instagram_retrying_with_page_id",
                    fallback_url=fallback_url,
                    initial_status=response.status_code,
                )
                response = await self._post_json(
                    url=fallback_url,
                    headers=headers,
                    payload=payload,
                )

        if response.status_code >= 400:
            error_body = response.text
            logger.error(
                "meta_graph_send_failed",
                channel_type=channel_type.value,
                recipient_id=recipient_id,
                status_code=response.status_code,
                response_body=error_body,
            )
            raise PlaymaticError(
                message=f"Meta Graph API error ({response.status_code}) sending message.",
                status_code=502,
                code="META_GRAPH_SEND_ERROR",
                details={"status_code": response.status_code, "body": error_body},
            )

        data: dict[str, Any] = response.json()
        external_msg_id: str | None = None
        if channel_type == ChannelType.WHATSAPP:
            messages_list = data.get("messages")
            if isinstance(messages_list, list) and messages_list:
                external_msg_id = messages_list[0].get("id")
        else:
            external_msg_id = data.get("message_id")

        logger.info(
            "meta_graph_message_dispatched",
            channel_type=channel_type.value,
            external_message_id=external_msg_id,
            recipient_id=recipient_id,
        )
        return OutboundDispatchResult(
            external_message_id=external_msg_id,
            raw_response=data,
        )

    async def fetch_instagram_user_profile(
        self,
        *,
        igsid: str,
        access_token: str | None = None,
    ) -> str | None:
        """Resolve an Instagram Scoped User ID (IGSID) to `@username` with fast in-memory caching."""
        effective_token = self.resolve_effective_token(access_token)
        if not effective_token or not igsid:
            return None

        now = time.monotonic()
        cached_entry = _PROFILE_MEM_CACHE.get(igsid)
        if cached_entry is not None:
            cached_val, expires_at = cached_entry
            if now < expires_at:
                return cached_val

        is_ig_token = effective_token.startswith("IG")
        host_base = (
            f"https://graph.instagram.com/{settings.META_GRAPH_API_VERSION}"
            if is_ig_token
            else self._base_url
        )
        url = f"{host_base}/{igsid}"
        headers = {
            "Authorization": f"Bearer {effective_token}",
            "Accept": "application/json",
        }
        params = {"fields": "username,name"}
        try:
            client = self._get_client()
            res = await client.get(
                url,
                headers=headers,
                params=params,
                timeout=2.5,
            )
            if res.status_code == 200:
                data = res.json()
                username = (data.get("username") or "").strip()
                name = (data.get("name") or "").strip()
                resolved: str | None = None
                if username:
                    resolved = f"@{username.lstrip('@')}"
                elif name:
                    resolved = name
                _PROFILE_MEM_CACHE[igsid] = (
                    resolved,
                    now + (PROFILE_CACHE_TTL_SECONDS if resolved else NEGATIVE_PROFILE_CACHE_TTL_SECONDS),
                )
                return resolved
            _PROFILE_MEM_CACHE[igsid] = (None, now + NEGATIVE_PROFILE_CACHE_TTL_SECONDS)
        except Exception as exc:
            logger.debug("meta_graph_profile_lookup_skipped", igsid=igsid, error=str(exc))
            _PROFILE_MEM_CACHE[igsid] = (None, now + 120.0)
        return None

    async def _post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> httpx.Response:
        client = self._get_client()
        return await client.post(url, headers=headers, json=payload)
