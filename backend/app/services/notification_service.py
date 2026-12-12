import base64
from datetime import datetime, timedelta, timezone
import html
from typing import Any
import uuid

import httpx
from pydantic import BaseModel, ConfigDict, Field
import structlog

from app.core.config import settings
from app.core.exceptions import PlaymaticError

logger = structlog.get_logger(__name__)


class EmailRecipient(BaseModel):
    """Recipient address and optional display name for Brevo API v3."""

    model_config = ConfigDict(frozen=True)

    email: str
    name: str | None = None


class EmailAttachment(BaseModel):
    """Base64-encoded file attachment for Brevo API v3 (`/v3/smtp/email`)."""

    model_config = ConfigDict(frozen=True)

    name: str
    content: str = Field(description="Base64-encoded attachment payload")


class TransactionalEmailPayload(BaseModel):
    """Serializable payload passed to the ARQ background task `dispatch_transactional_email`."""

    model_config = ConfigDict(frozen=True)

    tenant_id: str
    event_type: str
    to: list[EmailRecipient]
    subject: str
    html_content: str
    attachment: list[EmailAttachment] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class NotificationService:
    """Builds and dispatches transactional emails (reservation confirmations + ICS, handoff alerts) via Brevo."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        api_url: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.BREVO_API_KEY
        self._api_url = api_url or settings.BREVO_API_URL
        self._http_client = http_client

    @staticmethod
    def generate_reservation_ics(
        *,
        reservation_id: uuid.UUID | str,
        restaurant_name: str,
        customer_name: str,
        party_size: int,
        start_time_utc: datetime,
        duration_minutes: int,
        location_address: str = "",
        special_requests: str | None = None,
    ) -> str:
        """Generate an RFC 5545 compliant iCalendar (`.ics`) content string."""
        if start_time_utc.tzinfo is None:
            start_time_utc = start_time_utc.replace(tzinfo=timezone.utc)
        else:
            start_time_utc = start_time_utc.astimezone(timezone.utc)

        end_time_utc = start_time_utc + timedelta(minutes=duration_minutes)
        now_utc = datetime.now(tz=timezone.utc)

        dt_fmt = "%Y%m%dT%H%M%SZ"
        dtstamp = now_utc.strftime(dt_fmt)
        dtstart = start_time_utc.strftime(dt_fmt)
        dtend = end_time_utc.strftime(dt_fmt)

        summary = f"Reserva en {restaurant_name} ({party_size} pax)"
        desc_parts = [
            f"Reserva confirmada a nombre de {customer_name} para {party_size} personas.",
        ]
        if special_requests:
            desc_parts.append(f"Notas / Alérgenos: {special_requests}")
        description = "\\n".join(desc_parts)

        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Playmatic SaaS//Reservation Engine//ES",
            "CALSCALE:GREGORIAN",
            "METHOD:REQUEST",
            "BEGIN:VEVENT",
            f"UID:res-{reservation_id}@playmatic.es",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART:{dtstart}",
            f"DTEND:{dtend}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:{description}",
            f"LOCATION:{location_address or restaurant_name}",
            "STATUS:CONFIRMED",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
        return "\r\n".join(lines) + "\r\n"

    @classmethod
    def build_reservation_confirmation_payload(
        cls,
        *,
        tenant_id: uuid.UUID | str,
        restaurant_name: str,
        notification_email: str | None,
        reservation_id: uuid.UUID | str,
        customer_name: str,
        customer_phone: str,
        customer_email: str | None,
        party_size: int,
        reservation_time_utc: datetime,
        reservation_time_local_str: str,
        duration_minutes: int,
        table_number: str | None = None,
        area_name: str | None = None,
        special_requests: str | None = None,
        location_address: str = "",
    ) -> TransactionalEmailPayload | None:
        """Construct the `TransactionalEmailPayload` (with Base64 `.ics` attachment) for a confirmed booking."""
        recipients: list[EmailRecipient] = []
        if customer_email and "@" in customer_email:
            recipients.append(EmailRecipient(email=customer_email.strip(), name=customer_name))
        if notification_email and "@" in notification_email:
            if not any(r.email.lower() == notification_email.strip().lower() for r in recipients):
                recipients.append(
                    EmailRecipient(email=notification_email.strip(), name=restaurant_name)
                )

        if not recipients:
            return None

        ics_raw = cls.generate_reservation_ics(
            reservation_id=reservation_id,
            restaurant_name=restaurant_name,
            customer_name=customer_name,
            party_size=party_size,
            start_time_utc=reservation_time_utc,
            duration_minutes=duration_minutes,
            location_address=location_address,
            special_requests=special_requests,
        )
        ics_b64 = base64.b64encode(ics_raw.encode("utf-8")).decode("ascii")

        manage_url = (
            f"{settings.DASHBOARD_BASE_URL.rstrip('/')}/reservations/{reservation_id}"
        )
        safe_restaurant = html.escape(restaurant_name)
        safe_customer = html.escape(customer_name)
        safe_phone = html.escape(customer_phone)
        safe_time = html.escape(reservation_time_local_str)
        safe_zone = html.escape(area_name or "Asignación en local")
        safe_table = html.escape(table_number or "Por asignar")
        safe_notes = html.escape(special_requests or "Ninguna")

        html_body = f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8"><title>Confirmación de Reserva - {safe_restaurant}</title></head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color: #1f2937; background-color: #f9fafb; padding: 24px;">
  <div style="max-width: 560px; margin: 0 auto; background: #ffffff; border-radius: 12px; padding: 28px; border: 1px solid #e5e7eb;">
    <h2 style="margin-top: 0; color: #111827;">Reserva Confirmada en {safe_restaurant}</h2>
    <p>Hola <strong>{safe_customer}</strong>, tu reserva ha quedado registrada correctamente.</p>
    <table style="width: 100%; border-collapse: collapse; margin: 20px 0;">
      <tr><td style="padding: 8px 0; color: #6b7280;">Fecha y Hora:</td><td style="padding: 8px 0; font-weight: 600;">{safe_time}</td></tr>
      <tr><td style="padding: 8px 0; color: #6b7280;">Comensales:</td><td style="padding: 8px 0; font-weight: 600;">{party_size} personas</td></tr>
      <tr><td style="padding: 8px 0; color: #6b7280;">Zona / Mesa:</td><td style="padding: 8px 0; font-weight: 600;">{safe_zone} ({safe_table})</td></tr>
      <tr><td style="padding: 8px 0; color: #6b7280;">Teléfono:</td><td style="padding: 8px 0;">{safe_phone}</td></tr>
      <tr><td style="padding: 8px 0; color: #6b7280;">Notas / Alérgenos:</td><td style="padding: 8px 0;">{safe_notes}</td></tr>
    </table>
    <p style="margin-top: 24px;">
      <a href="{manage_url}" style="display: inline-block; background-color: #2563eb; color: #ffffff; text-decoration: none; padding: 10px 18px; border-radius: 6px; font-weight: 600;">Gestionar o Cancelar Reserva</a>
    </p>
    <p style="font-size: 12px; color: #9ca3af; margin-top: 24px;">Adjuntamos invitación de calendario (.ics). Generado automáticamente por Playmatic.</p>
  </div>
</body>
</html>"""

        return TransactionalEmailPayload(
            tenant_id=str(tenant_id),
            event_type="reservation_confirmation",
            to=recipients,
            subject=f"Reserva Confirmada - {restaurant_name} ({reservation_time_local_str})",
            html_content=html_body,
            attachment=[
                EmailAttachment(
                    name=f"reserva-{reservation_id}.ics",
                    content=ics_b64,
                )
            ],
            tags=["playmatic", "reservation_confirmation"],
        )

    @classmethod
    def build_human_handoff_alert_payload(
        cls,
        *,
        tenant_id: uuid.UUID | str,
        restaurant_name: str,
        notification_email: str | None,
        conversation_id: uuid.UUID | str,
        channel_type: str,
        external_user_id: str,
        external_user_name: str | None,
        reason: str,
        urgency: str = "medium",
        last_customer_message: str = "",
    ) -> TransactionalEmailPayload | None:
        """Construct an urgent email alert payload when a conversation enters `HUMAN_HANDOFF`."""
        if not notification_email or "@" not in notification_email:
            return None

        chat_url = (
            f"{settings.DASHBOARD_BASE_URL.rstrip('/')}/conversations/{conversation_id}"
        )
        safe_restaurant = html.escape(restaurant_name)
        safe_user = html.escape(external_user_name or external_user_id)
        safe_reason = html.escape(reason)
        safe_msg = html.escape(last_customer_message)
        safe_urgency = html.escape(urgency.upper())

        html_body = f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8"><title>Alerta de Atención Humana - {safe_restaurant}</title></head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color: #1f2937; background-color: #fef2f2; padding: 24px;">
  <div style="max-width: 560px; margin: 0 auto; background: #ffffff; border-radius: 12px; padding: 28px; border: 2px solid #ef4444;">
    <h2 style="margin-top: 0; color: #b91c1c;">[URGENCIA {safe_urgency}] Atención Humana Requerida</h2>
    <p>El asistente de <strong>{safe_restaurant}</strong> ha pausado las respuestas automáticas y derivado una conversación al equipo del local.</p>
    <table style="width: 100%; border-collapse: collapse; margin: 16px 0;">
      <tr><td style="padding: 6px 0; color: #6b7280;">Cliente:</td><td style="padding: 6px 0; font-weight: 600;">{safe_user} ({html.escape(external_user_id)})</td></tr>
      <tr><td style="padding: 6px 0; color: #6b7280;">Canal:</td><td style="padding: 6px 0; font-weight: 600;">{html.escape(channel_type)}</td></tr>
      <tr><td style="padding: 6px 0; color: #6b7280;">Motivo:</td><td style="padding: 6px 0; font-weight: 600; color: #b91c1c;">{safe_reason}</td></tr>
      <tr><td style="padding: 6px 0; color: #6b7280;">Último mensaje:</td><td style="padding: 6px 0; font-style: italic;">"{safe_msg}"</td></tr>
    </table>
    <p style="margin-top: 24px;">
      <a href="{chat_url}" style="display: inline-block; background-color: #dc2626; color: #ffffff; text-decoration: none; padding: 10px 18px; border-radius: 6px; font-weight: 600;">Abrir Chat en Dashboard</a>
    </p>
  </div>
</body>
</html>"""

        return TransactionalEmailPayload(
            tenant_id=str(tenant_id),
            event_type="human_handoff_alert",
            to=[EmailRecipient(email=notification_email.strip(), name=restaurant_name)],
            subject=f"[{safe_urgency}] Atención Humana Requerida - {restaurant_name}",
            html_content=html_body,
            attachment=[],
            tags=["playmatic", "human_handoff"],
        )

    async def send_email(
        self,
        payload: TransactionalEmailPayload,
    ) -> dict[str, Any]:
        """Dispatch the transactional email via Brevo API v3 (`/v3/smtp/email`)."""
        if not self._api_key or self._api_key.startswith("your_"):
            logger.warning(
                "brevo_api_key_missing_skipping_send",
                event_type=payload.event_type,
                tenant_id=payload.tenant_id,
                recipients=[r.email for r in payload.to],
            )
            return {"status": "skipped_no_api_key", "event_type": payload.event_type}

        brevo_body: dict[str, Any] = {
            "sender": {
                "name": settings.BREVO_SENDER_NAME,
                "email": settings.BREVO_SENDER_EMAIL,
            },
            "to": [r.model_dump(exclude_none=True) for r in payload.to],
            "subject": payload.subject,
            "htmlContent": payload.html_content,
        }
        if payload.attachment:
            brevo_body["attachment"] = [a.model_dump() for a in payload.attachment]
        if payload.tags:
            brevo_body["tags"] = payload.tags

        headers = {
            "accept": "application/json",
            "api-key": self._api_key,
            "content-type": "application/json",
        }

        if self._http_client is not None:
            response = await self._http_client.post(
                self._api_url,
                headers=headers,
                json=brevo_body,
            )
        else:
            async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
                response = await client.post(
                    self._api_url,
                    headers=headers,
                    json=brevo_body,
                )

        if response.status_code >= 400:
            logger.error(
                "brevo_email_send_failed",
                status_code=response.status_code,
                response_text=response.text,
                event_type=payload.event_type,
                tenant_id=payload.tenant_id,
            )
            raise PlaymaticError(
                message=f"Brevo API error ({response.status_code}) sending transactional email.",
                status_code=502,
                code="BREVO_SEND_ERROR",
                details={"status_code": response.status_code, "body": response.text},
            )

        data: dict[str, Any] = response.json() if response.content else {}
        logger.info(
            "brevo_email_dispatched",
            event_type=payload.event_type,
            tenant_id=payload.tenant_id,
            message_id=data.get("messageId"),
            recipients=[r.email for r in payload.to],
        )
        return {"status": "sent", "message_id": data.get("messageId")}
