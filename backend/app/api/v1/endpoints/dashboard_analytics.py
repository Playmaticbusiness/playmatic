from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone
import re
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUserDep, DBSessionDep
from app.domain.enums import (
    ChannelType,
    ConversationStatus,
    MessageSenderType,
    ReservationStatus,
)
from app.domain.models.conversation import Conversation, Message
from app.domain.models.reservation import (
    DiningArea,
    OperatingHours,
    Reservation,
    RestaurantTable,
)
from app.repositories.reservation_repository import ReservationRepository

router = APIRouter(
    prefix="/dashboard/analytics",
    tags=["Dashboard - Analytics"],
)


def _resolve_tz(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Europe/Madrid")


def _is_timestamp_within_open_hours(
    local_dt: datetime,
    hours_by_day: dict[int, list[OperatingHours]],
) -> bool:
    """Return True if `local_dt` falls inside any open OperatingHours shift for that weekday."""
    weekday = local_dt.weekday()
    local_t = local_dt.time()
    shifts = hours_by_day.get(weekday, [])

    for shift in shifts:
        if shift.is_closed:
            continue
        open_t = shift.open_time
        close_t = shift.close_time

        # Handle standard shift (e.g., 13:00 -> 16:30)
        if close_t > open_t:
            if open_t <= local_t <= close_t:
                return True
        else:
            # Handle overnight or midnight-closing shift (e.g., 20:00 -> 00:00 or 20:00 -> 01:30)
            if local_t >= open_t or local_t <= close_t:
                return True

    # Also check previous day's overnight shift spilling into early morning (e.g. 00:00 - 02:00)
    prev_weekday = (weekday - 1) % 7
    for shift in hours_by_day.get(prev_weekday, []):
        if shift.is_closed:
            continue
        if shift.close_time < shift.open_time and shift.close_time != time(0, 0):
            if local_t <= shift.close_time:
                return True

    return False


def _normalize_customer_key(name: str | None, phone: str | None) -> str:
    """Build a canonical identifier for grouping customer visits across reservations."""
    raw_phone = (phone or "").strip()
    digits = re.sub(r"\D+", "", raw_phone)
    if len(digits) >= 7:
        # Normalize local vs +34 prefixed Spanish numbers by keeping last 9 digits
        return f"tel:{digits[-9:]}"

    raw_name = (name or "").strip().lower()
    if raw_name.startswith("@"):
        return f"ig:{raw_name}"
    if raw_phone.startswith("@"):
        return f"ig:{raw_phone.lower()}"
    if raw_name and raw_name not in {"cliente", "cliente instagram", "cliente whatsapp"}:
        return f"name:{raw_name}"
    if raw_phone:
        return f"raw:{raw_phone.lower()}"
    return f"anon:{raw_name or 'unknown'}"


class TimeSlotBookingBreakdown(BaseModel):
    slot_key: str
    slot_label: str
    reservations_count: int
    pax_count: int
    percentage: float
    is_after_hours_typical: bool


class AfterHoursMetricsDTO(BaseModel):
    after_hours_reservations_count: int = Field(
        description="Reservas del bot creadas cuando el restaurante estaba cerrado"
    )
    after_hours_pax: int = Field(
        description="Comensales totales captados fuera del horario comercial"
    )
    in_hours_bot_reservations_count: int = Field(
        description="Reservas del bot creadas dentro del horario de apertura"
    )
    in_hours_bot_pax: int = Field(
        description="Comensales captados por el bot en horario de apertura"
    )
    after_hours_percentage: float = Field(
        description="Porcentaje de reservas del bot conseguidas fuera de horario comercial"
    )
    estimated_after_hours_revenue_eur: float = Field(
        description="Ingresos estimados (€) salvados fuera de horario comercial"
    )
    time_slot_breakdown: list[TimeSlotBookingBreakdown] = Field(default_factory=list)


class BotImpactMetricsDTO(BaseModel):
    total_bot_reservations: int
    total_bot_pax: int = Field(
        description="Total de personas (PAX) con reserva confirmada o completada vía bot"
    )
    seated_bot_pax: int = Field(
        description="Personas ya sentadas en mesa gracias al bot (COMPLETED o turno ya celebrado)"
    )
    upcoming_confirmed_bot_pax: int = Field(
        description="Personas con reserva confirmada futura captadas por el bot"
    )
    manual_reception_reservations: int
    manual_reception_pax: int
    total_restaurant_reservations: int
    total_restaurant_pax: int
    bot_share_percentage: float = Field(
        description="Porcentaje de comensales totales del restaurante traídos por el bot"
    )
    avg_party_size_bot: float
    avg_party_size_manual: float
    estimated_bot_revenue_eur: float


class ChannelActivityItemDTO(BaseModel):
    channel_type: str
    conversations_count: int
    customer_messages_count: int
    bot_replies_count: int
    reservations_count: int
    pax_count: int
    share_percentage: float


class ResponseTimeMetricsDTO(BaseModel):
    avg_response_seconds: float = Field(
        description="Tiempo medio de respuesta del bot en segundos"
    )
    median_response_seconds: float = Field(
        description="Mediana (P50) de tiempo de respuesta en segundos"
    )
    p95_response_seconds: float = Field(
        description="Percentil 95 de tiempo de respuesta en segundos"
    )
    under_5s_percentage: float = Field(
        description="Porcentaje de respuestas enviadas en menos de 5 segundos"
    )
    total_bot_replies: int
    total_customer_messages: int
    total_conversations: int
    autonomous_resolution_rate: float = Field(
        description="Porcentaje de conversaciones atendidas sin escalado humano (HUMAN_HANDOFF)"
    )
    handoff_conversations_count: int
    booking_conversion_rate: float = Field(
        description="Porcentaje de conversaciones que finalizaron con reserva creada"
    )
    channel_breakdown: list[ChannelActivityItemDTO] = Field(default_factory=list)


class ShiftOccupancyItemDTO(BaseModel):
    shift_key: str
    shift_name: str
    time_range_label: str
    reservations_count: int
    total_pax: int
    bot_pax: int
    active_days_count: int
    avg_daily_pax: float
    peak_shift_pax: int
    shift_capacity: int
    avg_occupancy_percentage: float = Field(
        description="Tasa media de ocupación del turno en los días con servicio (%)"
    )
    peak_occupancy_percentage: float = Field(
        description="Tasa de ocupación máxima alcanzada en el turno pico (%)"
    )
    share_of_total_pax_percentage: float


class AreaOccupancyItemDTO(BaseModel):
    area_id: str
    area_name: str
    tables_count: int
    area_capacity: int
    reservations_count: int
    total_pax: int
    avg_occupancy_percentage: float
    peak_occupancy_percentage: float
    share_of_total_pax_percentage: float


class RecurringCustomerItemDTO(BaseModel):
    customer_key: str
    customer_name: str
    customer_contact: str
    visits_count: int
    total_pax: int
    avg_party_size: float
    bot_visits_count: int
    last_reservation_at: datetime
    preferred_shift: str
    preferred_area: str


class CustomerRecurrenceMetricsDTO(BaseModel):
    unique_customers_count: int
    recurring_customers_count: int
    one_time_customers_count: int
    recurrence_rate_percentage: float = Field(
        description="Porcentaje de clientes que han reservado más de una vez"
    )
    recurring_pax_share_percentage: float = Field(
        description="Porcentaje del total de comensales aportado por clientes recurrentes"
    )
    avg_visits_per_customer: float
    no_show_count: int
    no_show_rate_percentage: float
    cancelled_count: int
    cancellation_rate_percentage: float
    attendance_fulfillment_rate: float
    top_recurring_customers: list[RecurringCustomerItemDTO] = Field(default_factory=list)


class UnmetDemandMetricsDTO(BaseModel):
    unconverted_booking_intents_count: int = Field(
        description="Conversaciones con intención de reserva que no finalizaron en mesa asignada"
    )
    large_group_escalations_count: int = Field(
        description="Conversaciones derivadas a atención humana por grupos grandes o eventos"
    )
    estimated_unmet_pax: int = Field(
        description="Comensales potenciales estimados de las solicitudes no convertidas"
    )
    estimated_unmet_revenue_eur: float = Field(
        description="Facturación potencial recuperable (€)"
    )


class ConsultedTopicItemDTO(BaseModel):
    topic_label: str
    category: str = Field(description="'Plato', 'Alérgeno' o 'Servicio'")
    mentions_count: int
    share_percentage: float


class DashboardAnalyticsResponse(BaseModel):
    tenant_id: str
    tenant_name: str
    timezone: str
    period_days: int | None
    avg_ticket_eur: float
    total_venue_capacity: int
    generated_at: datetime
    after_hours_metrics: AfterHoursMetricsDTO
    bot_impact_metrics: BotImpactMetricsDTO
    response_time_metrics: ResponseTimeMetricsDTO
    shift_occupancy_metrics: list[ShiftOccupancyItemDTO]
    area_occupancy_metrics: list[AreaOccupancyItemDTO]
    customer_recurrence_metrics: CustomerRecurrenceMetricsDTO
    unmet_demand_metrics: UnmetDemandMetricsDTO
    top_consulted_topics: list[ConsultedTopicItemDTO] = Field(default_factory=list)


@router.get(
    "",
    response_model=DashboardAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Comprehensive Operational & Business Analytics for Restaurant Administrator",
)
async def get_dashboard_analytics(
    current_user: CurrentUserDep,
    session: DBSessionDep,
    days: int | None = Query(
        default=30,
        ge=1,
        le=365,
        description="Lookback window in days (e.g., 7, 30, 90, 365). Omit or pass 365 for full history.",
    ),
    avg_ticket_eur: float = Query(
        default=28.0,
        ge=5.0,
        le=500.0,
        description="Estimated average ticket per guest (€) used to calculate economic impact.",
    ),
) -> DashboardAnalyticsResponse:
    """Compute operational KPIs for the restaurant administrator:
    - After-hours bot reservations & revenue saved
    - Total guests seated via bot vs. manual reception
    - Real bot response latency (avg, median P50, P95, <5s rate) & autonomous resolution
    - Shift occupancy rate (Comida vs. Cena) & dining area utilization
    - Customer recurrence rate, loyalty ranking & attendance quality
    """
    tenant_id = current_user.tenant_id
    repo = ReservationRepository(session)
    tenant = await repo.get_tenant(tenant_id)
    tz_name = tenant.timezone if tenant else "Europe/Madrid"
    tz = _resolve_tz(tz_name)
    now_utc = datetime.now(timezone.utc)

    cutoff_utc: datetime | None = None
    if days is not None:
        cutoff_utc = now_utc - timedelta(days=days)

    # 1. Load Operating Hours, Active Dining Areas, and Active Tables
    operating_hours_list = await repo.list_all_operating_hours(tenant_id)
    hours_by_day: dict[int, list[OperatingHours]] = defaultdict(list)
    for oh in operating_hours_list:
        hours_by_day[oh.day_of_week].append(oh)

    areas_stmt = (
        select(DiningArea)
        .options(selectinload(DiningArea.tables))
        .where(DiningArea.tenant_id == tenant_id, DiningArea.is_active.is_(True))
        .order_by(DiningArea.name.asc())
    )
    areas_res = await session.execute(areas_stmt)
    active_areas = list(areas_res.scalars().all())

    tables_stmt = select(RestaurantTable).where(
        RestaurantTable.tenant_id == tenant_id,
        RestaurantTable.is_active.is_(True),
    )
    tables_res = await session.execute(tables_stmt)
    active_tables = list(tables_res.scalars().all())

    physical_tables_capacity = sum(t.capacity_max for t in active_tables)
    configured_max_party = 0
    if tenant and isinstance(tenant.settings, dict):
        raw_cap = tenant.settings.get("max_concurrent_party_size")
        if isinstance(raw_cap, int) and raw_cap > 0:
            configured_max_party = raw_cap

    total_venue_capacity = max(physical_tables_capacity, configured_max_party, 40)

    # 2. Load Reservations in the selected window (either created_at or reservation_time in window)
    res_stmt = (
        select(Reservation)
        .options(
            selectinload(Reservation.table).selectinload(RestaurantTable.dining_area),
            selectinload(Reservation.conversation),
        )
        .where(Reservation.tenant_id == tenant_id)
    )
    if cutoff_utc is not None:
        res_stmt = res_stmt.where(
            (Reservation.reservation_time >= cutoff_utc)
            | (Reservation.created_at >= cutoff_utc)
        )
    res_stmt = res_stmt.order_by(Reservation.reservation_time.desc())
    res_result = await session.execute(res_stmt)
    all_reservations = list(res_result.scalars().all())

    active_statuses = {
        ReservationStatus.CONFIRMED,
        ReservationStatus.COMPLETED,
        ReservationStatus.PENDING_CONFIRMATION,
    }
    valid_reservations = [r for r in all_reservations if r.status in active_statuses]
    bot_valid_reservations = [
        r for r in valid_reservations if r.conversation_id is not None
    ]
    manual_valid_reservations = [
        r for r in valid_reservations if r.conversation_id is None
    ]

    # =========================================================================
    # METRIC 1: Reservas conseguidas fuera de horario comercial
    # =========================================================================
    after_hours_count = 0
    after_hours_pax = 0
    in_hours_bot_count = 0
    in_hours_bot_pax = 0

    slot_defs = [
        ("madrugada", "Madrugada (00:00 - 08:59)", True),
        ("manana", "Mañana pre-apertura (09:00 - 12:59)", True),
        ("comida", "Horario Comida (13:00 - 16:59)", False),
        ("tarde", "Tarde entre-turnos (17:00 - 19:59)", True),
        ("cena", "Horario Cena (20:00 - 23:59)", False),
    ]
    slot_counts: dict[str, int] = {k: 0 for k, _, _ in slot_defs}
    slot_pax: dict[str, int] = {k: 0 for k, _, _ in slot_defs}

    for r in bot_valid_reservations:
        created_local = r.created_at.astimezone(tz)
        is_open = _is_timestamp_within_open_hours(created_local, hours_by_day)
        if is_open:
            in_hours_bot_count += 1
            in_hours_bot_pax += r.party_size
        else:
            after_hours_count += 1
            after_hours_pax += r.party_size

        hr = created_local.hour
        if 0 <= hr < 9:
            s_key = "madrugada"
        elif 9 <= hr < 13:
            s_key = "manana"
        elif 13 <= hr < 17:
            s_key = "comida"
        elif 17 <= hr < 20:
            s_key = "tarde"
        else:
            s_key = "cena"
        slot_counts[s_key] += 1
        slot_pax[s_key] += r.party_size

    total_bot_res_count = len(bot_valid_reservations)
    after_hours_pct = (
        round((after_hours_count / total_bot_res_count) * 100.0, 1)
        if total_bot_res_count > 0
        else 0.0
    )

    time_slot_breakdown = [
        TimeSlotBookingBreakdown(
            slot_key=k,
            slot_label=label,
            reservations_count=slot_counts[k],
            pax_count=slot_pax[k],
            percentage=(
                round((slot_counts[k] / total_bot_res_count) * 100.0, 1)
                if total_bot_res_count > 0
                else 0.0
            ),
            is_after_hours_typical=is_ah,
        )
        for k, label, is_ah in slot_defs
    ]

    after_hours_metrics = AfterHoursMetricsDTO(
        after_hours_reservations_count=after_hours_count,
        after_hours_pax=after_hours_pax,
        in_hours_bot_reservations_count=in_hours_bot_count,
        in_hours_bot_pax=in_hours_bot_pax,
        after_hours_percentage=after_hours_pct,
        estimated_after_hours_revenue_eur=round(after_hours_pax * avg_ticket_eur, 2),
        time_slot_breakdown=time_slot_breakdown,
    )

    # =========================================================================
    # METRIC 2: Personas totales sentadas gracias al bot de la plataforma
    # =========================================================================
    total_bot_pax = sum(r.party_size for r in bot_valid_reservations)
    seated_bot_pax = sum(
        r.party_size
        for r in bot_valid_reservations
        if r.status == ReservationStatus.COMPLETED
        or (
            r.status == ReservationStatus.CONFIRMED
            and r.reservation_time <= now_utc
        )
    )
    upcoming_confirmed_bot_pax = max(0, total_bot_pax - seated_bot_pax)

    manual_res_count = len(manual_valid_reservations)
    manual_pax = sum(r.party_size for r in manual_valid_reservations)

    total_rest_res = len(valid_reservations)
    total_rest_pax = total_bot_pax + manual_pax
    bot_share_pct = (
        round((total_bot_pax / total_rest_pax) * 100.0, 1)
        if total_rest_pax > 0
        else 0.0
    )

    avg_party_bot = (
        round(total_bot_pax / total_bot_res_count, 1)
        if total_bot_res_count > 0
        else 0.0
    )
    avg_party_manual = (
        round(manual_pax / manual_res_count, 1) if manual_res_count > 0 else 0.0
    )

    bot_impact_metrics = BotImpactMetricsDTO(
        total_bot_reservations=total_bot_res_count,
        total_bot_pax=total_bot_pax,
        seated_bot_pax=seated_bot_pax,
        upcoming_confirmed_bot_pax=upcoming_confirmed_bot_pax,
        manual_reception_reservations=manual_res_count,
        manual_reception_pax=manual_pax,
        total_restaurant_reservations=total_rest_res,
        total_restaurant_pax=total_rest_pax,
        bot_share_percentage=bot_share_pct,
        avg_party_size_bot=avg_party_bot,
        avg_party_size_manual=avg_party_manual,
        estimated_bot_revenue_eur=round(total_bot_pax * avg_ticket_eur, 2),
    )

    # =========================================================================
    # METRIC 3: Tiempo medio de respuesta y Eficiencia Conversacional
    # =========================================================================
    conv_stmt = select(Conversation).where(Conversation.tenant_id == tenant_id)
    if cutoff_utc is not None:
        conv_stmt = conv_stmt.where(Conversation.last_message_at >= cutoff_utc)
    conv_res = await session.execute(conv_stmt)
    conversations = list(conv_res.scalars().all())

    msg_stmt = select(Message).where(Message.tenant_id == tenant_id)
    if cutoff_utc is not None:
        msg_stmt = msg_stmt.where(Message.sent_at >= cutoff_utc)
    msg_stmt = msg_stmt.order_by(Message.conversation_id.asc(), Message.sent_at.asc())
    msg_res = await session.execute(msg_stmt)
    messages = list(msg_res.scalars().all())

    messages_by_conv: dict[Any, list[Message]] = defaultdict(list)
    customer_msg_count = 0
    bot_msg_count = 0
    channel_cust_msgs: Counter[str] = Counter()
    channel_bot_msgs: Counter[str] = Counter()

    for m in messages:
        messages_by_conv[m.conversation_id].append(m)
        ch_str = m.channel_type.value if hasattr(m.channel_type, "value") else str(m.channel_type)
        if m.sender_type == MessageSenderType.CUSTOMER:
            customer_msg_count += 1
            channel_cust_msgs[ch_str] += 1
        elif m.sender_type == MessageSenderType.BOT:
            bot_msg_count += 1
            channel_bot_msgs[ch_str] += 1

    response_deltas: list[float] = []
    for conv_msgs in messages_by_conv.values():
        pending_customer_ts: datetime | None = None
        for m in conv_msgs:
            if m.sender_type == MessageSenderType.CUSTOMER:
                # Keep timestamp of latest customer message before bot replies
                pending_customer_ts = m.sent_at
            elif m.sender_type == MessageSenderType.BOT and pending_customer_ts is not None:
                delta_sec = (m.sent_at - pending_customer_ts).total_seconds()
                # Include realistic automated bot responses (0.05s to 180s)
                if 0.0 <= delta_sec <= 180.0:
                    response_deltas.append(delta_sec)
                pending_customer_ts = None
            elif m.sender_type == MessageSenderType.HUMAN_AGENT:
                pending_customer_ts = None

    if response_deltas:
        sorted_deltas = sorted(response_deltas)
        avg_resp_sec = round(sum(sorted_deltas) / len(sorted_deltas), 2)
        med_resp_sec = round(float(median(sorted_deltas)), 2)
        p95_idx = min(len(sorted_deltas) - 1, int(len(sorted_deltas) * 0.95))
        p95_resp_sec = round(sorted_deltas[p95_idx], 2)
        under_5s_count = sum(1 for d in sorted_deltas if d <= 5.0)
        under_5s_pct = round((under_5s_count / len(sorted_deltas)) * 100.0, 1)
    else:
        avg_resp_sec = 0.0
        med_resp_sec = 0.0
        p95_resp_sec = 0.0
        under_5s_pct = 100.0

    total_convs = len(conversations)
    handoff_convs = sum(
        1 for c in conversations if c.status == ConversationStatus.HUMAN_HANDOFF
    )
    autonomous_rate = (
        round(((total_convs - handoff_convs) / total_convs) * 100.0, 1)
        if total_convs > 0
        else 100.0
    )

    convs_with_booking = len(
        {r.conversation_id for r in bot_valid_reservations if r.conversation_id is not None}
    )
    booking_conv_rate = (
        round(min(100.0, (convs_with_booking / total_convs) * 100.0), 1)
        if total_convs > 0
        else 0.0
    )

    # Channel breakdown (Instagram vs WhatsApp)
    channel_convs: Counter[str] = Counter()
    for c in conversations:
        ch_str = c.channel_type.value if hasattr(c.channel_type, "value") else str(c.channel_type)
        channel_convs[ch_str] += 1

    channel_res_count: Counter[str] = Counter()
    channel_pax_count: Counter[str] = Counter()
    for r in bot_valid_reservations:
        if r.conversation is not None:
            ch_str = (
                r.conversation.channel_type.value
                if hasattr(r.conversation.channel_type, "value")
                else str(r.conversation.channel_type)
            )
        else:
            ch_str = ChannelType.INSTAGRAM.value
        channel_res_count[ch_str] += 1
        channel_pax_count[ch_str] += r.party_size

    channel_breakdown: list[ChannelActivityItemDTO] = []
    for ch in [ChannelType.INSTAGRAM.value, ChannelType.WHATSAPP.value]:
        c_cnt = channel_convs[ch]
        r_cnt = channel_res_count[ch]
        p_cnt = channel_pax_count[ch]
        share = (
            round((c_cnt / total_convs) * 100.0, 1)
            if total_convs > 0
            else (100.0 if ch == ChannelType.INSTAGRAM.value else 0.0)
        )
        channel_breakdown.append(
            ChannelActivityItemDTO(
                channel_type=ch,
                conversations_count=c_cnt,
                customer_messages_count=channel_cust_msgs[ch],
                bot_replies_count=channel_bot_msgs[ch],
                reservations_count=r_cnt,
                pax_count=p_cnt,
                share_percentage=share,
            )
        )

    response_time_metrics = ResponseTimeMetricsDTO(
        avg_response_seconds=avg_resp_sec,
        median_response_seconds=med_resp_sec,
        p95_response_seconds=p95_resp_sec,
        under_5s_percentage=under_5s_pct,
        total_bot_replies=bot_msg_count,
        total_customer_messages=customer_msg_count,
        total_conversations=total_convs,
        autonomous_resolution_rate=autonomous_rate,
        handoff_conversations_count=handoff_convs,
        booking_conversion_rate=booking_conv_rate,
        channel_breakdown=channel_breakdown,
    )

    # =========================================================================
    # METRIC 4: Tasa de ocupación por turno (Comida vs. Cena) y por Zona
    # =========================================================================
    # Determine typical Comida and Cena labels from OperatingHours
    comida_label = "13:00 - 16:30"
    cena_label = "20:00 - 23:45"
    for oh in operating_hours_list:
        if oh.is_closed:
            continue
        lower_name = oh.shift_name.lower()
        fmt_open = oh.open_time.strftime("%H:%M")
        fmt_close = oh.close_time.strftime("%H:%M")
        if "comida" in lower_name or "mediod" in lower_name or oh.open_time.hour < 17:
            comida_label = f"{fmt_open} - {fmt_close}"
        elif "cena" in lower_name or "noche" in lower_name or oh.open_time.hour >= 17:
            cena_label = f"{fmt_open} - {fmt_close}"

    shift_buckets: dict[str, dict[str, Any]] = {
        "comida": {
            "shift_name": "Turno de Comida",
            "time_range_label": comida_label,
            "reservations_count": 0,
            "total_pax": 0,
            "bot_pax": 0,
            "daily_pax": defaultdict(int),
        },
        "cena": {
            "shift_name": "Turno de Cena",
            "time_range_label": cena_label,
            "reservations_count": 0,
            "total_pax": 0,
            "bot_pax": 0,
            "daily_pax": defaultdict(int),
        },
    }

    for r in valid_reservations:
        res_local = r.reservation_time.astimezone(tz)
        local_date_str = res_local.strftime("%Y-%m-%d")
        # Classify shift: before 17:30 is Comida, 17:30 onwards is Cena
        if (res_local.hour, res_local.minute) < (17, 30):
            s_key = "comida"
        else:
            s_key = "cena"

        bucket = shift_buckets[s_key]
        bucket["reservations_count"] += 1
        bucket["total_pax"] += r.party_size
        if r.conversation_id is not None:
            bucket["bot_pax"] += r.party_size
        bucket["daily_pax"][local_date_str] += r.party_size

    shift_occupancy_metrics: list[ShiftOccupancyItemDTO] = []
    for s_key in ("comida", "cena"):
        b = shift_buckets[s_key]
        daily_vals = list(b["daily_pax"].values())
        active_days = len(daily_vals)
        avg_daily = round(sum(daily_vals) / active_days, 1) if active_days > 0 else 0.0
        peak_pax = max(daily_vals) if daily_vals else 0

        avg_occ_pct = (
            round(min(100.0, (avg_daily / total_venue_capacity) * 100.0), 1)
            if total_venue_capacity > 0 and active_days > 0
            else 0.0
        )
        peak_occ_pct = (
            round(min(100.0, (peak_pax / total_venue_capacity) * 100.0), 1)
            if total_venue_capacity > 0 and peak_pax > 0
            else 0.0
        )
        share_pax_pct = (
            round((b["total_pax"] / total_rest_pax) * 100.0, 1)
            if total_rest_pax > 0
            else 0.0
        )

        shift_occupancy_metrics.append(
            ShiftOccupancyItemDTO(
                shift_key=s_key,
                shift_name=b["shift_name"],
                time_range_label=b["time_range_label"],
                reservations_count=b["reservations_count"],
                total_pax=b["total_pax"],
                bot_pax=b["bot_pax"],
                active_days_count=active_days,
                avg_daily_pax=avg_daily,
                peak_shift_pax=peak_pax,
                shift_capacity=total_venue_capacity,
                avg_occupancy_percentage=avg_occ_pct,
                peak_occupancy_percentage=peak_occ_pct,
                share_of_total_pax_percentage=share_pax_pct,
            )
        )

    # Area Occupancy breakdown
    area_stats: dict[str, dict[str, Any]] = {}
    for area in active_areas:
        area_tables = [t for t in area.tables if t.is_active]
        t_cap = sum(t.capacity_max for t in area_tables)
        effective_cap = area.max_capacity if (area.max_capacity and area.max_capacity > 0) else max(t_cap, 12)
        area_stats[str(area.id)] = {
            "area_id": str(area.id),
            "area_name": area.name,
            "tables_count": len(area_tables),
            "area_capacity": effective_cap,
            "reservations_count": 0,
            "total_pax": 0,
            "shift_Slot_pax": defaultdict(int),
        }

    for r in valid_reservations:
        if r.table and r.table.dining_area:
            a_id = str(r.table.dining_area.id)
            if a_id not in area_stats:
                area_stats[a_id] = {
                    "area_id": a_id,
                    "area_name": r.table.dining_area.name,
                    "tables_count": 1,
                    "area_capacity": r.table.dining_area.max_capacity or 20,
                    "reservations_count": 0,
                    "total_pax": 0,
                    "shift_Slot_pax": defaultdict(int),
                }
            res_local = r.reservation_time.astimezone(tz)
            shift_tag = "comida" if (res_local.hour, res_local.minute) < (17, 30) else "cena"
            slot_id = f"{res_local.strftime('%Y-%m-%d')}_{shift_tag}"
            area_stats[a_id]["reservations_count"] += 1
            area_stats[a_id]["total_pax"] += r.party_size
            area_stats[a_id]["shift_Slot_pax"][slot_id] += r.party_size

    area_occupancy_metrics: list[AreaOccupancyItemDTO] = []
    for a_data in area_stats.values():
        slot_vals = list(a_data["shift_Slot_pax"].values())
        a_cap = max(a_data["area_capacity"], 1)
        avg_slot_pax = (sum(slot_vals) / len(slot_vals)) if slot_vals else 0.0
        peak_slot_pax = max(slot_vals) if slot_vals else 0
        avg_occ = round(min(100.0, (avg_slot_pax / a_cap) * 100.0), 1) if slot_vals else 0.0
        peak_occ = round(min(100.0, (peak_slot_pax / a_cap) * 100.0), 1) if peak_slot_pax > 0 else 0.0
        share_pct = (
            round((a_data["total_pax"] / total_rest_pax) * 100.0, 1)
            if total_rest_pax > 0
            else 0.0
        )
        area_occupancy_metrics.append(
            AreaOccupancyItemDTO(
                area_id=a_data["area_id"],
                area_name=a_data["area_name"],
                tables_count=a_data["tables_count"],
                area_capacity=a_cap,
                reservations_count=a_data["reservations_count"],
                total_pax=a_data["total_pax"],
                avg_occupancy_percentage=avg_occ,
                peak_occupancy_percentage=peak_occ,
                share_of_total_pax_percentage=share_pct,
            )
        )

    # =========================================================================
    # METRIC 5: Tasa de recurrencia según el cliente y Calidad de Asistencia
    # =========================================================================
    customer_groups: dict[str, list[Reservation]] = defaultdict(list)
    for r in valid_reservations:
        c_key = _normalize_customer_key(r.customer_name, r.customer_phone)
        customer_groups[c_key].append(r)

    unique_customers = len(customer_groups)
    recurring_customers = sum(1 for visits in customer_groups.values() if len(visits) >= 2)
    one_time_customers = max(0, unique_customers - recurring_customers)

    recurrence_rate_pct = (
        round((recurring_customers / unique_customers) * 100.0, 1)
        if unique_customers > 0
        else 0.0
    )

    recurring_pax = sum(
        sum(v.party_size for v in visits)
        for visits in customer_groups.values()
        if len(visits) >= 2
    )
    recurring_pax_share_pct = (
        round((recurring_pax / total_rest_pax) * 100.0, 1)
        if total_rest_pax > 0
        else 0.0
    )

    avg_visits = (
        round(len(valid_reservations) / unique_customers, 2)
        if unique_customers > 0
        else 0.0
    )

    total_all_res = len(all_reservations)
    no_show_count = sum(
        1 for r in all_reservations if r.status == ReservationStatus.NO_SHOW
    )
    cancelled_count = sum(
        1 for r in all_reservations if r.status == ReservationStatus.CANCELLED
    )
    no_show_rate_pct = (
        round((no_show_count / total_all_res) * 100.0, 1)
        if total_all_res > 0
        else 0.0
    )
    cancellation_rate_pct = (
        round((cancelled_count / total_all_res) * 100.0, 1)
        if total_all_res > 0
        else 0.0
    )
    attendance_rate = round(max(0.0, 100.0 - no_show_rate_pct - cancellation_rate_pct), 1)

    # Build top customers ranking (sorted by visits_count DESC, then total_pax DESC)
    customer_ranking_items: list[RecurringCustomerItemDTO] = []
    for c_key, visits in customer_groups.items():
        visits_sorted = sorted(visits, key=lambda x: x.reservation_time, reverse=True)
        latest = visits_sorted[0]
        v_count = len(visits_sorted)
        v_pax = sum(v.party_size for v in visits_sorted)
        bot_v_count = sum(1 for v in visits_sorted if v.conversation_id is not None)

        # Pick best display name (prefer @username or full name)
        display_name = latest.customer_name
        for v in visits_sorted:
            if v.customer_name and v.customer_name.startswith("@"):
                display_name = v.customer_name
                break
            if v.conversation and v.conversation.external_user_name:
                ext_n = v.conversation.external_user_name.strip()
                if ext_n.startswith("@"):
                    display_name = ext_n
                    break

        shift_counter: Counter[str] = Counter()
        area_counter: Counter[str] = Counter()
        for v in visits_sorted:
            v_local = v.reservation_time.astimezone(tz)
            s_lbl = "Comida" if (v_local.hour, v_local.minute) < (17, 30) else "Cena"
            shift_counter[s_lbl] += 1
            if v.table and v.table.dining_area:
                area_counter[v.table.dining_area.name] += 1

        pref_shift = shift_counter.most_common(1)[0][0] if shift_counter else "Cena"
        pref_area = area_counter.most_common(1)[0][0] if area_counter else "Salón Principal"

        customer_ranking_items.append(
            RecurringCustomerItemDTO(
                customer_key=c_key,
                customer_name=display_name,
                customer_contact=latest.customer_phone,
                visits_count=v_count,
                total_pax=v_pax,
                avg_party_size=round(v_pax / v_count, 1),
                bot_visits_count=bot_v_count,
                last_reservation_at=latest.reservation_time,
                preferred_shift=pref_shift,
                preferred_area=pref_area,
            )
        )

    customer_ranking_items.sort(
        key=lambda item: (item.visits_count, item.total_pax, item.last_reservation_at),
        reverse=True,
    )

    customer_recurrence_metrics = CustomerRecurrenceMetricsDTO(
        unique_customers_count=unique_customers,
        recurring_customers_count=recurring_customers,
        one_time_customers_count=one_time_customers,
        recurrence_rate_percentage=recurrence_rate_pct,
        recurring_pax_share_percentage=recurring_pax_share_pct,
        avg_visits_per_customer=avg_visits,
        no_show_count=no_show_count,
        no_show_rate_percentage=no_show_rate_pct,
        cancelled_count=cancelled_count,
        cancellation_rate_percentage=cancellation_rate_pct,
        attendance_fulfillment_rate=attendance_rate,
        top_recurring_customers=customer_ranking_items[:10],
    )

    # =========================================================================
    # METRIC 6: Demanda Insatisfecha y Platos/Alérgenos más Consultados
    # =========================================================================
    booked_conv_ids = {
        r.conversation_id for r in bot_valid_reservations if r.conversation_id is not None
    }
    booking_intent_keywords = (
        "reserv",
        "mesa",
        "personas",
        "comensales",
        "cenar",
        "comer",
        "hueco",
        "sitio",
        "disponibilidad",
    )
    unconverted_intents = 0
    for c in conversations:
        if c.id in booked_conv_ids:
            continue
        c_msgs = messages_by_conv.get(c.id, [])
        has_intent = any(
            m.sender_type == MessageSenderType.CUSTOMER
            and any(kw in (m.content or "").lower() for kw in booking_intent_keywords)
            for m in c_msgs
        )
        if has_intent or c.status == ConversationStatus.HUMAN_HANDOFF:
            unconverted_intents += 1

    est_party = avg_party_bot if avg_party_bot > 0 else 3.0
    est_unmet_pax = int(round(unconverted_intents * est_party))
    unmet_demand_metrics = UnmetDemandMetricsDTO(
        unconverted_booking_intents_count=unconverted_intents,
        large_group_escalations_count=handoff_convs,
        estimated_unmet_pax=est_unmet_pax,
        estimated_unmet_revenue_eur=round(est_unmet_pax * avg_ticket_eur, 2),
    )

    # Analyze customer messages for dishes, allergens, and service topics
    topic_counts: Counter[tuple[str, str]] = Counter()
    raw_menu_items = (
        tenant.settings.get("menu_knowledge_items", [])
        if (tenant and isinstance(tenant.settings, dict))
        else []
    )
    menu_patterns: list[tuple[str, list[str]]] = []
    if isinstance(raw_menu_items, list):
        for item in raw_menu_items:
            if not isinstance(item, dict):
                continue
            d_name = str(item.get("name") or "").strip()
            if not d_name:
                continue
            words = [
                w.lower()
                for w in re.split(r"\W+", d_name)
                if len(w) >= 4 and w.lower() not in {"para", "con", "del", "las", "los", "una"}
            ]
            if words:
                menu_patterns.append((d_name, words))

    allergen_rules: list[tuple[str, tuple[str, ...]]] = [
        ("Opciones Sin Gluten / Celíacos", ("gluten", "celiac", "celíac", "trigo")),
        ("Intolerancia a la Lactosa / Lácteos", ("lactosa", "lácteo", "lacteo", "leche", "queso")),
        ("Opciones Veganas / Vegetarianas", ("vegan", "vegetarian", "vegetal")),
        ("Alergia a Frutos Secos / Marisco", ("frutos secos", "nueces", "cacahuete", "marisco", "alergi", "alérgeno")),
    ]
    service_rules: list[tuple[str, tuple[str, ...]]] = [
        ("Mesas en Terraza", ("terraza", "exterior", "fuera", "aire libre")),
        ("Grupos y Eventos Especiales", ("grupo", "cumpleaños", "evento", "celebración", "degustación")),
        ("Recomendaciones de Carta / Platos", ("recomend", "plato", "carta", "menú", "menu", "especialidad", "jamón", "jamon", "pasta", "pizza", "risotto")),
        ("Niños / Tronas / Mascotas", ("trona", "niño", "carrito", "perro", "mascota")),
    ]

    for m in messages:
        if m.sender_type != MessageSenderType.CUSTOMER:
            continue
        txt = (m.content or "").lower()
        if not txt:
            continue

        for d_name, keywords in menu_patterns:
            if d_name.lower() in txt or any(kw in txt for kw in keywords[:2]):
                topic_counts[(d_name, "Plato")] += 1

        for label, kws in allergen_rules:
            if any(kw in txt for kw in kws):
                topic_counts[(label, "Alérgeno")] += 1

        for label, kws in service_rules:
            if any(kw in txt for kw in kws):
                topic_counts[(label, "Servicio")] += 1

    total_topic_mentions = sum(topic_counts.values())
    top_consulted_topics: list[ConsultedTopicItemDTO] = []
    for (t_label, t_cat), cnt in topic_counts.most_common(8):
        top_consulted_topics.append(
            ConsultedTopicItemDTO(
                topic_label=t_label,
                category=t_cat,
                mentions_count=cnt,
                share_percentage=(
                    round((cnt / total_topic_mentions) * 100.0, 1)
                    if total_topic_mentions > 0
                    else 0.0
                ),
            )
        )

    return DashboardAnalyticsResponse(
        tenant_id=str(tenant_id),
        tenant_name=tenant.name if tenant else "Playmatic Restaurant",
        timezone=tz_name,
        period_days=days,
        avg_ticket_eur=avg_ticket_eur,
        total_venue_capacity=total_venue_capacity,
        generated_at=now_utc,
        after_hours_metrics=after_hours_metrics,
        bot_impact_metrics=bot_impact_metrics,
        response_time_metrics=response_time_metrics,
        shift_occupancy_metrics=shift_occupancy_metrics,
        area_occupancy_metrics=area_occupancy_metrics,
        customer_recurrence_metrics=customer_recurrence_metrics,
        unmet_demand_metrics=unmet_demand_metrics,
        top_consulted_topics=top_consulted_topics,
    )
