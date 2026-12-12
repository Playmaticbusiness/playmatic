from datetime import datetime, timezone
import hashlib
import json
import time
from typing import Any, Protocol
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from google import genai
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from app.core.config import settings
from app.core.exceptions import PlaymaticError, ReservationConflictError
from app.domain.enums import ConversationStatus, KnowledgeCategory
from app.domain.models.conversation import Conversation, Message
from app.domain.models.tenant import Tenant
from app.llm.tools import (
    BookTableInput,
    CheckTableAvailabilityInput,
    EscalateToHumanInput,
    GetBusinessInfoInput,
    SearchMenuAndPoliciesInput,
    get_playmatic_tool_declarations,
)
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.reservation import ReservationCreateCommand
from app.services.rag_service import RAGService
from app.services.reservation_service import ReservationService, WEEKDAY_NAMES_ES

logger = structlog.get_logger(__name__)

MAX_TOOL_ITERATIONS = 4
BUSINESS_INFO_CACHE_TTL_SECONDS = 300.0

# Process-wide warm Google GenAI client & model capability caches
_SHARED_GENAI_CLIENT: genai.Client | None = None
_SHARED_GENAI_API_KEY: str | None = None
_UNSUPPORTED_INTERACTION_MODELS: set[str] = set()
_UNSUPPORTED_GENERATE_MODELS: set[str] = set()
_PREFERRED_INTERACTION_MODEL: str | None = None
_PREFERRED_GENERATE_MODEL: str | None = None
_BUSINESS_INFO_CACHE: dict[uuid.UUID, tuple[str, float]] = {}


def invalidate_tenant_business_cache(tenant_id: uuid.UUID) -> None:
    """Clear cached business summary when tenant settings or operating hours are updated."""
    _BUSINESS_INFO_CACHE.pop(tenant_id, None)


def get_shared_genai_client() -> genai.Client:
    """Return a warm singleton `genai.Client` reusing the underlying async HTTP/2 pool."""
    global _SHARED_GENAI_CLIENT, _SHARED_GENAI_API_KEY
    current_key = settings.GEMINI_API_KEY
    if _SHARED_GENAI_CLIENT is None or _SHARED_GENAI_API_KEY != current_key:
        _SHARED_GENAI_CLIENT = genai.Client(api_key=current_key)
        _SHARED_GENAI_API_KEY = current_key
    return _SHARED_GENAI_CLIENT


PLAYMATIC_BASE_SYSTEM_PROMPT = """Eres el asistente oficial de reservas y atención al cliente de "{restaurant_name}".
Tu objetivo es atender a los comensales con calidez, brevedad y precisión profesional por mensajería instantánea (WhatsApp / Instagram Direct).

REGLAS DETERMINISTAS ESTRICTAS (OBLIGATORIAS):
1. PROHIBIDO INVENTAR DISPONIBILIDAD O CONFIRMAR RESERVAS LIBREMENTE:
   - NUNCA digas al cliente que su reserva está confirmada, anotada o garantizada a menos que hayas ejecutado la herramienta `book_table` en este turno y hayas recibido `status: "CONFIRMED"` con un `reservation_id`.
2. FLUJO DE RESERVA Y CAPTURA OBLIGATORIA DE DATOS:
   - Si el cliente consulta por mesa o quiere reservar en una fecha/hora y número de personas (`party_size`), primero ejecuta `check_table_availability`.
   - Si `check_table_availability` indica que NO hay disponibilidad, ofrece amablemente los horarios alternativos (`alternative_times_local`) devueltos por la herramienta.
   - Si hay disponibilidad y aún faltan datos obligatorios (`customer_name`, `customer_phone`, `party_size`, `reservation_datetime`), pídelos de forma concisa antes de llamar a `book_table`.
   - IMPORTANTE SOBRE TELÉFONO Y NOMBRE: En Instagram (`INSTAGRAM`), el identificador del canal es un ID interno (IGSID), NUNCA es un número de teléfono. Solicita siempre al comensal su nombre completo (`customer_name`) y su teléfono de contacto real (`customer_phone`) antes de invocar `book_table`.
   - Al confirmar la reserva con `book_table`, incluye SIEMPRE en tu respuesta el código localizador devuelto (`reservation_code`, ej. `PLM-8492`).
3. INFORMACIÓN DEL NEGOCIO, CARTA Y ALÉRGENOS:
   - Si en el CONTEXTO OPERATIVO ACTUAL aparece la sección `CARTA OFICIAL ACTUALIZADA DEL RESTAURANTE`, utiliza EXCLUSIVAMENTE esos platos para hacer recomendaciones, informar de precios o alérgenos, dando prioridad a las novedades que aparecen al principio de la lista. PROHIBIDO recomendar platos antiguos que no estén en la CARTA OFICIAL ACTUALIZADA.
   - Si la carta no está en el contexto o el cliente pregunta por políticas del local (mascotas, eventos, FAQs), invoca `search_menu_and_policies`.
4. ESCALADO A HUMANO (`escalate_to_human`):
   - Si el grupo supera la capacidad máxima por mesa (`PARTY_SIZE_EXCEEDS_MAX`), el cliente solicita hablar con una persona, o plantea una queja o evento especial complejo, invoca `escalate_to_human`.
5. ESTILO DE RESPUESTA:
   - Mensajes cortos (máximo 2-3 frases), claros y naturales para lectura en móvil (WhatsApp/Instagram). No uses bloques largos ni formatos Markdown complejos.
"""


class AgentTurnResult(BaseModel):
    """Structured outcome returned by `AgentService.process_turn`."""

    model_config = ConfigDict(frozen=True)

    reply_text: str | None = Field(
        default=None,
        description="Final text response to send to the customer (None if conversation is already in HUMAN_HANDOFF).",
    )
    conversation_status: ConversationStatus
    updated_context_state: dict[str, Any]
    booked_reservation_id: str | None = None
    escalated_to_human: bool = False


class InteractionsClientProtocol(Protocol):
    """Protocol abstracting Google GenAI async `client.aio.interactions` for testability."""

    async def create(self, **kwargs: Any) -> Any:
        ...


class AgentService:
    """Orchestrates multi-turn LLM dialogue, deterministic tool execution, and conversation state."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        interactions_client: InteractionsClientProtocol | None = None,
        rag_service: RAGService | None = None,
    ) -> None:
        self._session = session
        self._conv_repo = ConversationRepository(session)
        self._res_repo = ReservationRepository(session)
        self._reservation_service = ReservationService(session)
        self._rag_service = rag_service or RAGService(session)
        self._interactions_client = interactions_client
        self._has_custom_interactions_client = interactions_client is not None
        self._genai_client: genai.Client | None = None

    def _get_genai_client(self) -> genai.Client:
        """Return warm process-wide `genai.Client` so its async httpx transport stays open across turns."""
        if self._genai_client is None:
            self._genai_client = get_shared_genai_client()
        return self._genai_client

    def _get_interactions_client(self) -> InteractionsClientProtocol:
        """Return the Google GenAI async Interactions client (`client.aio.interactions`)."""
        if self._interactions_client is not None:
            return self._interactions_client
        genai_client = self._get_genai_client()
        self._interactions_client = genai_client.aio.interactions
        return self._interactions_client

    @staticmethod
    def _extract_live_menu_items(tenant: Tenant) -> list[dict[str, Any]]:
        """Extract active menu items managed from the Dashboard (`tenant.settings['menu_knowledge_items']`)."""
        raw_settings = tenant.settings if isinstance(tenant.settings, dict) else {}
        items = raw_settings.get("menu_knowledge_items")
        if not isinstance(items, list):
            return []
        return [
            item
            for item in items
            if isinstance(item, dict) and item.get("available", True) is not False
        ]

    @staticmethod
    def _extract_sold_out_menu_items(tenant: Tenant) -> list[dict[str, Any]]:
        """Extract dishes marked as sold-out today (`available == False`) in the Dashboard."""
        raw_settings = tenant.settings if isinstance(tenant.settings, dict) else {}
        items = raw_settings.get("menu_knowledge_items")
        if not isinstance(items, list):
            return []
        return [
            item
            for item in items
            if isinstance(item, dict) and item.get("available", True) is False
        ]

    @classmethod
    def _compute_menu_version_hash(cls, tenant: Tenant) -> str:
        """Compute a deterministic fingerprint of the tenant's live menu & custom prompt."""
        live_items = cls._extract_live_menu_items(tenant)
        sold_out_items = cls._extract_sold_out_menu_items(tenant)
        raw_settings = tenant.settings if isinstance(tenant.settings, dict) else {}
        payload = json.dumps(
            {
                "menu": live_items,
                "sold_out": sold_out_items,
                "pause": raw_settings.get("emergency_booking_pause"),
                "prompt": tenant.system_prompt_override or "",
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]

    @classmethod
    def _format_live_menu_block(cls, tenant: Tenant) -> str:
        """Format live dashboard menu items into a concise, authoritative prompt block."""
        live_items = cls._extract_live_menu_items(tenant)
        sold_out_items = cls._extract_sold_out_menu_items(tenant)
        if not live_items and not sold_out_items:
            return ""

        lines: list[str] = []
        if live_items:
            lines.append(
                "\nCARTA OFICIAL ACTUALIZADA DEL RESTAURANTE (ÚNICA FUENTE VÁLIDA DE PLATOS DISPONIBLES HOY, EN ORDEN DE NOVEDAD):"
            )
            for idx, dish in enumerate(live_items, start=1):
                name = str(dish.get("name", "")).strip()
                category = str(dish.get("category", "Carta")).strip()
                price = str(dish.get("price", "")).strip()
                desc = str(dish.get("description", "")).strip()
                allergens = dish.get("allergens") or []
                allergen_str = (
                    ", ".join(str(a) for a in allergens)
                    if allergens
                    else "Sin alérgenos declarados"
                )
                tags: list[str] = []
                if dish.get("is_celiac_safe"):
                    tags.append("Apto celíacos / Sin gluten")
                if dish.get("is_vegan"):
                    tags.append("Vegano")
                if idx == 1:
                    tags.append("Destacado / Recién añadido")
                tag_suffix = f" | {', '.join(tags)}" if tags else ""
                lines.append(
                    f"{idx}. {name} ({category}) - {price}: {desc} [Alérgenos: {allergen_str}{tag_suffix}]"
                )

        if sold_out_items:
            lines.append(
                "\nPLATOS AGOTADOS HOY EN COCINA (PROHIBIDO RECOMENDARLOS; SI EL CLIENTE PREGUNTA POR ELLOS, INDICA AMABLEMENTE QUE HOY ESTÁN AGOTADOS Y SUGIERE UN PLATO DISPONIBLE):"
            )
            for dish in sold_out_items:
                name = str(dish.get("name", "")).strip()
                category = str(dish.get("category", "Carta")).strip()
                lines.append(f"- {name} ({category}): AGOTADO HOY EN COCINA")

        return "\n".join(lines) + "\n"

    def _candidate_models(self, *, for_interactions: bool = True) -> list[str]:
        """Return ordered, deduplicated list of fast Gemini models, prioritizing known working models."""
        raw_list = [
            settings.GEMINI_MODEL,
            *settings.GEMINI_FALLBACK_MODELS,
            "gemini-3.5-flash-lite",
            "gemini-2.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-2.5-flash",
        ]
        unsupported = (
            _UNSUPPORTED_INTERACTION_MODELS
            if for_interactions
            else _UNSUPPORTED_GENERATE_MODELS
        )
        preferred = (
            _PREFERRED_INTERACTION_MODEL
            if for_interactions
            else _PREFERRED_GENERATE_MODEL
        )

        candidates: list[str] = []
        if preferred and preferred not in unsupported:
            candidates.append(preferred)

        for model_name in raw_list:
            cleaned = (model_name or "").strip()
            if cleaned and cleaned not in candidates and cleaned not in unsupported:
                candidates.append(cleaned)

        if not candidates:
            unsupported.clear()
            for model_name in raw_list:
                cleaned = (model_name or "").strip()
                if cleaned and cleaned not in candidates:
                    candidates.append(cleaned)

        return candidates or ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite"]

    def _interaction_generation_kwargs(self) -> dict[str, Any]:
        """Build `generation_config` kwargs with low `max_output_tokens` for fast conversational replies."""
        if self._has_custom_interactions_client:
            return {}
        return {
            "generation_config": {
                "max_output_tokens": settings.GEMINI_MAX_OUTPUT_TOKENS,
                "temperature": 0.25,
            }
        }

    async def _get_cached_business_summary_line(self, tenant_id: uuid.UUID) -> str:
        """Return a cached compact summary of operating hours and dining areas (5-minute TTL)."""
        if self._session is None:
            return ""
        now = time.monotonic()
        cached = _BUSINESS_INFO_CACHE.get(tenant_id)
        if cached is not None and now < cached[1]:
            return cached[0]

        try:
            summary = await self._reservation_service.get_business_info_summary(tenant_id)
            hours_list = summary.get("operating_hours") or []
            areas_list = summary.get("dining_areas") or []
            compact_hours = "; ".join(
                f"{h.get('day')}: {h.get('shift')} ({h.get('open')}-{h.get('close')})"
                for h in hours_list
                if not h.get("is_closed")
            )
            compact_areas = ", ".join(
                str(a.get("name", "")) for a in areas_list if a.get("name")
            )
            line_parts: list[str] = []
            if compact_hours:
                line_parts.append(f"- Turnos abiertos: {compact_hours}")
            if compact_areas:
                line_parts.append(f"- Zonas disponibles: {compact_areas}")
            result = "\n".join(line_parts)
            _BUSINESS_INFO_CACHE[tenant_id] = (
                result,
                now + BUSINESS_INFO_CACHE_TTL_SECONDS,
            )
            return result
        except Exception:
            return ""

    async def _create_initial_interaction(
        self,
        *,
        interactions: InteractionsClientProtocol,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        inbound_text: str,
        recent_messages: list[Message],
        system_instruction: str,
        tools: list[dict[str, Any]],
        previous_interaction_id: str | None,
        menu_was_updated: bool = False,
    ) -> tuple[Any, str]:
        """Create the initial turn interaction with fast-fail model caching."""
        global _PREFERRED_INTERACTION_MODEL
        models_to_try = (
            [settings.GEMINI_MODEL]
            if self._has_custom_interactions_client
            else self._candidate_models(for_interactions=True)
        )
        last_exc: Exception | None = None
        gen_kwargs = self._interaction_generation_kwargs()

        for idx, model_name in enumerate(models_to_try):
            effective_prev_id = previous_interaction_id if idx == 0 else None
            turn_input = self._build_turn_input(
                inbound_text=inbound_text,
                recent_messages=recent_messages,
                has_previous_interaction=bool(effective_prev_id),
                menu_was_updated=menu_was_updated,
            )
            create_kwargs: dict[str, Any] = {
                "model": model_name,
                "input": turn_input,
                "system_instruction": system_instruction,
                "tools": tools,
                **gen_kwargs,
            }
            if effective_prev_id:
                create_kwargs["previous_interaction_id"] = effective_prev_id

            try:
                interaction = await interactions.create(**create_kwargs)
                if not self._has_custom_interactions_client:
                    _PREFERRED_INTERACTION_MODEL = model_name
                return interaction, model_name
            except Exception as exc:
                last_exc = exc
                status_code = getattr(exc, "code", getattr(exc, "status_code", None))
                err_str = str(exc).lower()
                is_model_invalid = (
                    status_code == 404
                    or "not found" in err_str
                    or "not supported" in err_str
                    or "invalid model" in err_str
                )
                if is_model_invalid and not self._has_custom_interactions_client:
                    _UNSUPPORTED_INTERACTION_MODELS.add(model_name)

                logger.warning(
                    "agent_interactions_create_failed",
                    tenant_id=str(tenant_id),
                    conversation_id=str(conversation_id),
                    model=model_name,
                    previous_interaction_id=effective_prev_id,
                    attempt=idx + 1,
                    total_candidates=len(models_to_try),
                    error_type=type(exc).__name__,
                    status_code=status_code,
                    error=str(exc),
                )
                if effective_prev_id is not None and not is_model_invalid:
                    fallback_input = self._build_turn_input(
                        inbound_text=inbound_text,
                        recent_messages=recent_messages,
                        has_previous_interaction=False,
                        menu_was_updated=menu_was_updated,
                    )
                    try:
                        interaction = await interactions.create(
                            model=model_name,
                            input=fallback_input,
                            system_instruction=system_instruction,
                            tools=tools,
                            **gen_kwargs,
                        )
                        if not self._has_custom_interactions_client:
                            _PREFERRED_INTERACTION_MODEL = model_name
                        return interaction, model_name
                    except Exception as retry_exc:
                        last_exc = retry_exc

        assert last_exc is not None
        raise last_exc

    async def process_turn(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        inbound_text: str,
    ) -> AgentTurnResult:
        """Process an inbound customer message through the deterministic state machine + Gemini."""
        tenant = await self._res_repo.get_tenant(tenant_id)
        if tenant is None:
            raise PlaymaticError(
                message=f"Tenant {tenant_id} not found or inactive.",
                status_code=404,
                code="TENANT_NOT_FOUND",
            )

        conversation = await self._conv_repo.get_conversation_by_id(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            raise PlaymaticError(
                message=f"Conversation {conversation_id} not found for tenant {tenant_id}.",
                status_code=404,
                code="CONVERSATION_NOT_FOUND",
            )

        if conversation.status == ConversationStatus.HUMAN_HANDOFF:
            logger.info(
                "agent_turn_skipped_human_handoff",
                tenant_id=str(tenant_id),
                conversation_id=str(conversation_id),
            )
            return AgentTurnResult(
                reply_text=None,
                conversation_status=conversation.status,
                updated_context_state=conversation.context_state,
            )

        context_state: dict[str, Any] = dict(conversation.context_state or {})
        recent_messages = await self._conv_repo.get_recent_messages(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            limit=6,
        )

        # Detect if the restaurant menu or custom prompt was updated in the dashboard
        current_menu_hash = self._compute_menu_version_hash(tenant)
        previous_menu_hash = context_state.get("menu_version_hash")
        menu_was_updated = previous_menu_hash != current_menu_hash
        context_state["menu_version_hash"] = current_menu_hash

        # If the menu changed, invalidate `previous_interaction_id` so the LLM doesn't cling to old menu tool results
        previous_interaction_id: str | None = (
            None if menu_was_updated else context_state.get("last_interaction_id")
        )

        business_summary_line = await self._get_cached_business_summary_line(tenant.id)
        system_instruction = self._build_system_instruction(
            tenant=tenant,
            conversation=conversation,
            context_state=context_state,
            business_summary_line=business_summary_line,
        )
        tools = get_playmatic_tool_declarations()
        interactions = self._get_interactions_client()

        booked_reservation_id: str | None = None
        escalated_to_human = False
        reply_text: str

        try:
            interaction, active_model = await self._create_initial_interaction(
                interactions=interactions,
                tenant_id=tenant_id,
                conversation_id=conversation_id,
                inbound_text=inbound_text,
                recent_messages=recent_messages,
                system_instruction=system_instruction,
                tools=tools,
                previous_interaction_id=previous_interaction_id,
                menu_was_updated=menu_was_updated,
            )
            if getattr(interaction, "id", None):
                context_state["last_interaction_id"] = interaction.id

            # Tool Execution Loop (up to MAX_TOOL_ITERATIONS)
            for _ in range(MAX_TOOL_ITERATIONS):
                function_call_steps = [
                    step
                    for step in getattr(interaction, "steps", [])
                    if getattr(step, "type", None) == "function_call"
                ]
                if not function_call_steps:
                    break

                function_results_input: list[dict[str, Any]] = []
                for fc_step in function_call_steps:
                    tool_name: str = getattr(fc_step, "name", "")
                    call_id: str = getattr(fc_step, "id", "")
                    raw_args: dict[str, Any] = dict(getattr(fc_step, "arguments", {}) or {})

                    tool_output, slot_updates = await self._execute_tool(
                        tool_name=tool_name,
                        raw_args=raw_args,
                        tenant=tenant,
                        conversation=conversation,
                    )
                    context_state.update(slot_updates)

                    if tool_name == "book_table" and tool_output.get("status") == "CONFIRMED":
                        booked_reservation_id = str(tool_output.get("reservation_id"))
                    elif tool_name == "escalate_to_human" and tool_output.get("status") == "HUMAN_HANDOFF":
                        escalated_to_human = True

                    function_results_input.append(
                        {
                            "type": "function_result",
                            "name": tool_name,
                            "call_id": call_id,
                            "result": [
                                {
                                    "type": "text",
                                    "text": json.dumps(tool_output, ensure_ascii=False),
                                }
                            ],
                        }
                    )

                updated_system_instruction = self._build_system_instruction(
                    tenant=tenant,
                    conversation=conversation,
                    context_state=context_state,
                    business_summary_line=business_summary_line,
                )
                interaction = await interactions.create(
                    model=active_model,
                    previous_interaction_id=interaction.id,
                    input=function_results_input,
                    system_instruction=updated_system_instruction,
                    tools=tools,
                    **self._interaction_generation_kwargs(),
                )
                if getattr(interaction, "id", None):
                    context_state["last_interaction_id"] = interaction.id

            reply_text = self._extract_output_text(interaction)
            logger.info(
                "agent_interactions_turn_completed",
                tenant_id=str(tenant_id),
                conversation_id=str(conversation_id),
                model=active_model,
                interaction_id=getattr(interaction, "id", None),
                booked_reservation_id=booked_reservation_id,
                escalated_to_human=escalated_to_human,
                reply_preview=reply_text[:160],
            )
        except Exception as exc:
            logger.warning(
                "agent_interactions_api_fallback_triggered",
                tenant_id=str(tenant_id),
                conversation_id=str(conversation_id),
                configured_model=settings.GEMINI_MODEL,
                error_type=type(exc).__name__,
                status_code=getattr(exc, "code", getattr(exc, "status_code", None)),
                error=str(exc),
            )
            fallback_input = self._build_turn_input(
                inbound_text=inbound_text,
                recent_messages=recent_messages,
                has_previous_interaction=False,
                menu_was_updated=menu_was_updated,
            )
            reply_text = await self._generate_fallback_reply(
                system_instruction=system_instruction,
                user_turn_input=fallback_input,
            )

        new_status = (
            ConversationStatus.HUMAN_HANDOFF
            if escalated_to_human
            else conversation.status
        )

        await self._conv_repo.update_conversation_state(
            conversation=conversation,
            context_state=context_state,
            status=new_status,
        )

        return AgentTurnResult(
            reply_text=reply_text,
            conversation_status=new_status,
            updated_context_state=context_state,
            booked_reservation_id=booked_reservation_id,
            escalated_to_human=escalated_to_human,
        )

    async def _execute_tool(
        self,
        *,
        tool_name: str,
        raw_args: dict[str, Any],
        tenant: Tenant,
        conversation: Conversation,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate tool arguments with Pydantic v2 and invoke the deterministic backend service."""
        log = logger.bind(
            tenant_id=str(tenant.id),
            conversation_id=str(conversation.id),
            tool_name=tool_name,
            raw_args=raw_args,
        )
        log.info("agent_executing_tool")

        tz = self._resolve_tz(tenant.timezone)

        try:
            if tool_name == "get_business_info":
                args = GetBusinessInfoInput.model_validate(raw_args)
                summary = await self._reservation_service.get_business_info_summary(tenant.id)
                if args.category != "all":
                    category_map = {
                        "hours": {"operating_hours": summary["operating_hours"]},
                        "location": {"location": summary["location"]},
                        "policies": {"policies": summary["policies"]},
                        "allergens": {"allergens_info": summary["allergens_info"]},
                        "areas": {"dining_areas": summary["dining_areas"]},
                    }
                    return {"status": "OK", **category_map.get(args.category, summary)}, {}
                return {"status": "OK", **summary}, {}

            if tool_name == "check_table_availability":
                args = CheckTableAvailabilityInput.model_validate(raw_args)
                target_dt = self._parse_iso_in_tenant_tz(args.reservation_datetime, tz)

                area_id: uuid.UUID | None = None
                if args.area_preference:
                    area_obj = await self._res_repo.resolve_area_by_name(
                        tenant.id,
                        args.area_preference,
                    )
                    if area_obj is not None:
                        area_id = area_obj.id

                check_res = await self._reservation_service.check_availability(
                    tenant_id=tenant.id,
                    target_time=target_dt,
                    party_size=args.party_size,
                    area_id=area_id,
                )
                slot_updates: dict[str, Any] = {
                    "draft_party_size": args.party_size,
                    "draft_reservation_datetime": check_res.requested_time_local_iso,
                    "draft_area_preference": args.area_preference,
                    "last_availability_status": check_res.reason_code,
                }
                return (
                    {
                        "is_available": check_res.is_available,
                        "reason_code": check_res.reason_code,
                        "message": check_res.message,
                        "shift_name": check_res.shift_name,
                        "requested_time_local": check_res.requested_time_local_iso,
                        "alternative_times_local": check_res.alternative_times_local,
                    },
                    slot_updates,
                )

            if tool_name == "book_table":
                args = BookTableInput.model_validate(raw_args)
                if (
                    conversation.channel_type.value == "INSTAGRAM"
                    and args.customer_phone.strip() == conversation.external_user_id.strip()
                ):
                    return (
                        {
                            "status": "VALIDATION_ERROR",
                            "message": (
                                "El ID de usuario de Instagram no es un número de teléfono válido. "
                                "Solicita al comensal su nombre completo y su teléfono móvil de contacto "
                                "antes de llamar a book_table."
                            ),
                        },
                        {},
                    )
                target_dt = self._parse_iso_in_tenant_tz(args.reservation_datetime, tz)
                cmd = ReservationCreateCommand(
                    conversation_id=conversation.id,
                    customer_name=args.customer_name,
                    customer_phone=args.customer_phone,
                    customer_email=args.customer_email,
                    party_size=args.party_size,
                    reservation_time=target_dt,
                    area_preference=args.area_preference,
                    special_requests=args.special_requests,
                )
                created = await self._reservation_service.create_reservation_atomic(
                    tenant_id=tenant.id,
                    reservation_data=cmd,
                )
                if not conversation.external_user_name:
                    conversation.external_user_name = created.customer_name
                local_time_str = created.reservation_time.astimezone(tz).strftime(
                    "%Y-%m-%d %H:%M"
                )
                slot_updates = {
                    "confirmed_reservation_id": str(created.id),
                    "confirmed_reservation_code": created.reservation_code,
                    "confirmed_reservation_time": created.reservation_time.astimezone(tz).isoformat(),
                    "confirmed_party_size": created.party_size,
                    "confirmed_table_number": created.table_number,
                    "customer_name": created.customer_name,
                    "customer_phone": created.customer_phone,
                    "customer_email": created.customer_email,
                }
                return (
                    {
                        "status": "CONFIRMED",
                        "reservation_id": str(created.id),
                        "reservation_code": created.reservation_code,
                        "management_url": created.management_url,
                        "customer_name": created.customer_name,
                        "customer_phone": created.customer_phone,
                        "customer_email": created.customer_email,
                        "party_size": created.party_size,
                        "reservation_time_local": local_time_str,
                        "table_number": created.table_number,
                        "area_name": created.area_name,
                        "confirmation_message": (
                            f"Reserva confirmada con localizador {created.reservation_code} "
                            f"para {created.party_size} personas el {local_time_str} a nombre de "
                            f"{created.customer_name} (Mesa {created.table_number or 'Asignada'})."
                        ),
                    },
                    slot_updates,
                )

            if tool_name == "escalate_to_human":
                args = EscalateToHumanInput.model_validate(raw_args)
                slot_updates = {
                    "handoff_reason": args.reason,
                    "handoff_urgency": args.urgency,
                    "handoff_at_utc": datetime.now(tz=timezone.utc).isoformat(),
                }
                return (
                    {
                        "status": "HUMAN_HANDOFF",
                        "message": (
                            "Conversación transferida al personal del restaurante. "
                            "Informa al cliente de que un miembro del equipo le atenderá en breve."
                        ),
                        "reason": args.reason,
                    },
                    slot_updates,
                )

            if tool_name == "search_menu_and_policies":
                args = SearchMenuAndPoliciesInput.model_validate(raw_args)
                live_menu_items = self._extract_live_menu_items(tenant)

                # Prioritize live dishes added/managed in the Dashboard (/dashboard/menu)
                if live_menu_items and args.category in (None, KnowledgeCategory.MENU_ITEM):
                    results_list: list[dict[str, Any]] = []
                    for idx, dish in enumerate(live_menu_items):
                        allergens = dish.get("allergens") or []
                        results_list.append(
                            {
                                "category": "MENU_ITEM",
                                "title": str(dish.get("name", "")),
                                "content": (
                                    f"{dish.get('name', '')} ({dish.get('category', 'Carta')}) - "
                                    f"Precio: {dish.get('price', '')}. "
                                    f"{dish.get('description', '')} "
                                    f"Alérgenos: {', '.join(str(a) for a in allergens) if allergens else 'Ninguno'}. "
                                    f"{'Apto para celíacos / Sin gluten. ' if dish.get('is_celiac_safe') else ''}"
                                    f"{'Apto para veganos.' if dish.get('is_vegan') else ''}"
                                ).strip(),
                                "metadata": {
                                    "price": dish.get("price"),
                                    "category": dish.get("category"),
                                    "allergens": allergens,
                                    "is_celiac_safe": bool(dish.get("is_celiac_safe")),
                                    "is_vegan": bool(dish.get("is_vegan")),
                                    "featured_new": idx == 0,
                                },
                                "similarity_score": round(1.0 - (idx * 0.01), 4),
                            }
                        )
                    return (
                        {
                            "status": "OK",
                            "query": args.query,
                            "results_count": len(results_list),
                            "results": results_list,
                        },
                        {},
                    )

                chunks = await self._rag_service.search_relevant_knowledge(
                    tenant_id=tenant.id,
                    query_text=args.query,
                    category=args.category,
                    top_k=4,
                    score_threshold=0.65,
                )
                return (
                    {
                        "status": "OK",
                        "query": args.query,
                        "results_count": len(chunks),
                        "results": [
                            {
                                "category": c.category.value,
                                "title": c.title,
                                "content": c.content,
                                "metadata": c.metadata,
                                "similarity_score": c.similarity_score,
                            }
                            for c in chunks
                        ],
                    },
                    {},
                )

            return {"status": "ERROR", "message": f"Unknown tool '{tool_name}'."}, {}

        except ValidationError as exc:
            log.warning("agent_tool_validation_error", errors=exc.errors())
            return {
                "status": "VALIDATION_ERROR",
                "message": "Parámetros inválidos o incompletos para ejecutar la herramienta.",
                "details": exc.errors(),
            }, {}
        except ReservationConflictError as exc:
            log.info("agent_tool_reservation_conflict", code=exc.code, reason=exc.message)
            return {
                "status": "UNAVAILABLE",
                "code": exc.code,
                "message": exc.message,
            }, {"last_booking_error": exc.code}

    def _build_system_instruction(
        self,
        *,
        tenant: Tenant,
        conversation: Conversation,
        context_state: dict[str, Any],
        business_summary_line: str = "",
    ) -> str:
        """Compose the dynamic system prompt with tenant overrides, local clock, pre-cached schedule, live menu, and slot state."""
        tz = self._resolve_tz(tenant.timezone)
        now_local = datetime.now(tz=tz)
        weekday_es = WEEKDAY_NAMES_ES.get(now_local.weekday(), "")

        base_prompt = PLAYMATIC_BASE_SYSTEM_PROMPT.format(restaurant_name=tenant.name)
        custom_override = (
            f"\nINSTRUCCIONES ESPECÍFICAS DEL LOCAL:\n{tenant.system_prompt_override.strip()}\n"
            if tenant.system_prompt_override
            else ""
        )
        live_menu_block = self._format_live_menu_block(tenant)

        visible_slots = {
            k: v
            for k, v in context_state.items()
            if k not in ("last_interaction_id", "menu_version_hash") and v is not None
        }

        channel_id_label = (
            f"IGSID interno de Instagram (NO es teléfono): {conversation.external_user_id}"
            if conversation.channel_type.value == "INSTAGRAM"
            else f"Teléfono detectado en WhatsApp: {conversation.external_user_id}"
        )
        schedule_extra = f"{business_summary_line}\n" if business_summary_line else ""
        context_block = (
            f"\nCONTEXTO OPERATIVO ACTUAL:\n"
            f"- Fecha y hora actual en el restaurante ({tenant.timezone}): "
            f"{weekday_es}, {now_local.strftime('%Y-%m-%d %H:%M:%S (%z)')}\n"
            f"- Canal: {conversation.channel_type.value}\n"
            f"- {channel_id_label}\n"
            f"- Nombre de perfil detectado: {conversation.external_user_name or 'No disponible'}\n"
            f"{schedule_extra}"
            f"- Estado de slots en curso (context_state): {json.dumps(visible_slots, ensure_ascii=False)}\n"
        )
        return f"{base_prompt}{custom_override}{live_menu_block}{context_block}"

    @staticmethod
    def _build_turn_input(
        *,
        inbound_text: str,
        recent_messages: list[Message],
        has_previous_interaction: bool,
        menu_was_updated: bool = False,
    ) -> str:
        """Build user input string. If the menu was just updated, avoid old assistant menu answers and add a system notice."""
        if has_previous_interaction or len(recent_messages) <= 1:
            return inbound_text

        if menu_was_updated:
            return (
                "[Nota del sistema: La carta del restaurante acaba de actualizarse en el panel. "
                "Ignora cualquier plato mencionado anteriormente y responde usando EXCLUSIVAMENTE "
                "la CARTA OFICIAL ACTUALIZADA DEL RESTAURANTE del sistema, destacando los platos nuevos.]\n\n"
                f"[Mensaje actual del Cliente]\n{inbound_text}"
            )

        history_lines: list[str] = ["[Historial reciente de la conversación]"]
        for msg in recent_messages[:-1]:
            role_label = "Cliente" if msg.sender_type.value == "CUSTOMER" else "Asistente"
            history_lines.append(f"{role_label}: {msg.content}")
        history_lines.append(f"\n[Mensaje actual del Cliente]\n{inbound_text}")
        return "\n".join(history_lines)

    @staticmethod
    def _extract_output_text(interaction: Any) -> str:
        """Extract final model response text from `interaction.output_text` or `model_output` steps."""
        output_text = getattr(interaction, "output_text", None)
        if isinstance(output_text, str) and output_text.strip():
            return output_text.strip()

        text_parts: list[str] = []
        for step in getattr(interaction, "steps", []) or []:
            if getattr(step, "type", None) == "model_output":
                for content_item in getattr(step, "content", []) or []:
                    if getattr(content_item, "type", None) == "text":
                        part_text = getattr(content_item, "text", "")
                        if part_text:
                            text_parts.append(part_text)
        if text_parts:
            return "\n".join(text_parts).strip()

        for output_item in getattr(interaction, "outputs", []) or []:
            if getattr(output_item, "type", None) == "text":
                part_text = getattr(output_item, "text", "")
                if part_text:
                    text_parts.append(part_text)
        if text_parts:
            return "\n".join(text_parts).strip()

        logger.warning(
            "agent_empty_interaction_output_text",
            interaction_id=getattr(interaction, "id", None),
        )
        return "Un momento por favor, estamos procesando tu solicitud."

    async def _generate_fallback_reply(
        self,
        *,
        system_instruction: str,
        user_turn_input: str,
    ) -> str:
        """Ultra-low-latency fallback using `client.aio.models.generate_content` with `thinking_budget=0`."""
        global _PREFERRED_GENERATE_MODEL
        if not settings.GEMINI_API_KEY:
            logger.error("agent_fallback_skipped_missing_gemini_api_key")
            return (
                "¡Hola! Gracias por escribirnos. En este momento nuestro asistente automático "
                "está en mantenimiento; un miembro del equipo te responderá enseguida."
            )

        from google.genai import types

        genai_client = self._get_genai_client()
        for model_name in self._candidate_models(for_interactions=False):
            try:
                gen_config_kwargs: dict[str, Any] = {
                    "system_instruction": system_instruction,
                    "temperature": 0.25,
                    "max_output_tokens": settings.GEMINI_MAX_OUTPUT_TOKENS,
                }
                if hasattr(types, "ThinkingConfig") and "2.5" in model_name:
                    try:
                        gen_config_kwargs["thinking_config"] = types.ThinkingConfig(
                            thinking_budget=0
                        )
                    except Exception:
                        pass

                response = await genai_client.aio.models.generate_content(
                    model=model_name,
                    contents=user_turn_input,
                    config=types.GenerateContentConfig(**gen_config_kwargs),
                )
                if response and getattr(response, "text", None):
                    reply = str(response.text).strip()
                    if reply:
                        _PREFERRED_GENERATE_MODEL = model_name
                        logger.info(
                            "agent_fallback_generate_content_succeeded",
                            model=model_name,
                            reply_preview=reply[:160],
                        )
                        return reply
            except Exception as fallback_exc:
                status_code = getattr(
                    fallback_exc, "code", getattr(fallback_exc, "status_code", None)
                )
                err_str = str(fallback_exc).lower()
                if status_code == 404 or "not found" in err_str:
                    _UNSUPPORTED_GENERATE_MODELS.add(model_name)

                logger.error(
                    "agent_fallback_generate_content_failed",
                    model=model_name,
                    error_type=type(fallback_exc).__name__,
                    status_code=status_code,
                    error=str(fallback_exc),
                )

        logger.error("agent_all_gemini_models_exhausted_returning_emergency_message")
        return (
            "¡Hola! Hemos recibido tu mensaje. Enseguida te confirmamos disponibilidad "
            "desde recepción."
        )

    @staticmethod
    def _resolve_tz(timezone_name: str) -> ZoneInfo:
        try:
            return ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            return ZoneInfo("Europe/Madrid")

    @staticmethod
    def _parse_iso_in_tenant_tz(iso_str: str, tz: ZoneInfo) -> datetime:
        """Parse an ISO-8601 datetime string and bind the tenant's local timezone if naive."""
        dt = datetime.fromisoformat(iso_str.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.astimezone(timezone.utc)
