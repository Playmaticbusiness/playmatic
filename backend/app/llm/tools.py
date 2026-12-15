from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import KnowledgeCategory


class SearchMenuAndPoliciesInput(BaseModel):
    """Input arguments for `search_menu_and_policies` semantic RAG tool."""

    model_config = ConfigDict(extra="ignore")

    query: str = Field(
        min_length=2,
        max_length=300,
        description=(
            "Natural language search query in Spanish describing the dish, ingredient, "
            "allergen (e.g. 'platos sin gluten', 'opciones veganas', 'precio risotto'), "
            "cancellation policy, or FAQ."
        ),
    )
    category: KnowledgeCategory | None = Field(
        default=None,
        description=(
            "Optional filter category: 'MENU_ITEM', 'ALLERGEN_INFO', 'POLICY', or 'FAQ'. "
            "Leave null to search across all knowledge categories."
        ),
    )



class GetBusinessInfoInput(BaseModel):
    """Input arguments for `get_business_info` tool."""

    model_config = ConfigDict(extra="ignore")

    category: Literal["all", "hours", "location", "policies", "allergens", "areas"] = Field(
        default="all",
        description=(
            "Category of business information requested by the customer: "
            "'hours' (opening shifts), 'location' (address/parking), 'policies' (pet/cancellation rules), "
            "'allergens' (dietary/allergen notes), 'areas' (dining zones like Terraza/Salón), or 'all'."
        ),
    )


class CheckTableAvailabilityInput(BaseModel):
    """Input arguments for `check_table_availability` tool."""

    model_config = ConfigDict(extra="ignore")

    reservation_datetime: str = Field(
        description=(
            "Target date and time for the reservation in ISO 8601 format (YYYY-MM-DDTHH:MM:00) "
            "in the restaurant's local timezone."
        )
    )
    party_size: int = Field(
        ge=1,
        le=50,
        description="Number of guests (comensales) for the table check.",
    )
    area_preference: str | None = Field(
        default=None,
        description="Optional preferred dining area name (e.g. 'Terraza', 'Salón Principal').",
    )

    @field_validator("reservation_datetime")
    @classmethod
    def validate_iso_datetime(cls, value: str) -> str:
        cleaned = value.strip()
        # Verify valid ISO-8601 parseability
        datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return cleaned


class BookTableInput(BaseModel):
    """Input arguments for `book_table` tool to commit a formal reservation in PostgreSQL."""

    model_config = ConfigDict(extra="ignore")

    customer_name: str = Field(
        min_length=2,
        max_length=160,
        description="Full name of the guest making the reservation.",
    )
    customer_phone: str = Field(
        min_length=5,
        max_length=40,
        description="Contact phone number of the guest.",
    )
    customer_email: str | None = Field(
        default=None,
        max_length=255,
        description="Optional email address of the guest for sending calendar reservation confirmation.",
    )
    party_size: int = Field(
        ge=1,
        le=50,
        description="Number of guests (comensales).",
    )
    reservation_datetime: str = Field(
        description=(
            "Confirmed date and time in ISO 8601 format (YYYY-MM-DDTHH:MM:00) "
            "in the restaurant's local timezone."
        )
    )
    area_preference: str | None = Field(
        default=None,
        description="Optional dining area preference (e.g. 'Terraza', 'Salón Principal').",
    )
    special_requests: str | None = Field(
        default=None,
        description="Optional allergies, intolerances, baby stroller/high-chair, or celebration notes.",
    )

    @field_validator("customer_name")
    @classmethod
    def validate_customer_name(cls, value: str) -> str:
        cleaned = value.strip()
        forbidden = {
            "cliente",
            "usuario",
            "no disponible",
            "desconocido",
            "unknown",
            "anonimo",
            "anónimo",
            "instagram",
            "whatsapp",
        }
        if len(cleaned) < 2 or cleaned.lower() in forbidden or cleaned.isdigit():
            raise ValueError(
                "Se requiere el nombre real del comensal (solicítalo antes de invocar book_table)."
            )
        return cleaned

    @field_validator("customer_phone")
    @classmethod
    def validate_customer_phone(cls, value: str) -> str:
        cleaned = value.strip()
        digit_count = sum(1 for ch in cleaned if ch.isdigit())
        if digit_count < 6:
            raise ValueError(
                "Se requiere un número de teléfono válido del comensal (mínimo 6 dígitos)."
            )
        return cleaned

    @field_validator("reservation_datetime")
    @classmethod
    def validate_iso_datetime(cls, value: str) -> str:
        cleaned = value.strip()
        datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return cleaned


class EscalateToHumanInput(BaseModel):
    """Input arguments for `escalate_to_human` tool when human intervention is required."""

    model_config = ConfigDict(extra="ignore")

    reason: str = Field(
        min_length=3,
        max_length=500,
        description=(
            "Concise explanation in Spanish of why the conversation is being transferred to restaurant staff "
            "(e.g. cancellation or modification of an existing reservation with its code/name/phone and requested change, "
            "large group event > max capacity, complaint, complex custom menu request, or explicit user request)."
        ),
    )
    urgency: Literal["low", "medium", "high"] = Field(
        default="medium",
        description="Urgency level of the handoff for staff notification.",
    )


def get_playmatic_tool_declarations() -> list[dict[str, Any]]:
    """Return Interactions API plain-dict function tool declarations derived from Pydantic v2 schemas."""
    return [
        {
            "type": "function",
            "name": "get_business_info",
            "description": (
                "Consulta información oficial del restaurante: horarios de apertura por día y turno, "
                "zonas/salones disponibles, dirección, políticas de reserva y alérgenos."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": ["all", "hours", "location", "policies", "allergens", "areas"],
                        "description": (
                            "Categoría solicitada: 'hours', 'location', 'policies', 'allergens', 'areas' o 'all'."
                        ),
                    }
                },
                "required": ["category"],
            },
        },
        {
            "type": "function",
            "name": "check_table_availability",
            "description": (
                "Verifica de forma determinista en la base de datos si hay mesas disponibles para "
                "`party_size` comensales en la fecha y hora (`reservation_datetime`) solicitadas. "
                "Si no hay hueco, devuelve horarios alternativos cercanos (+/- 30 min)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "reservation_datetime": {
                        "type": "string",
                        "description": "Fecha y hora en formato ISO 8601 local (YYYY-MM-DDTHH:MM:00).",
                    },
                    "party_size": {
                        "type": "integer",
                        "description": "Número total de comensales.",
                    },
                    "area_preference": {
                        "type": "string",
                        "description": "Zona preferida opcional (ej. 'Terraza', 'Salón Principal').",
                    },
                },
                "required": ["reservation_datetime", "party_size"],
            },
        },
        {
            "type": "function",
            "name": "book_table",
            "description": (
                "Formaliza y bloquea atómicamente una reserva NUEVA en la base de datos. "
                "SOLO invocar cuando se conozcan con certeza: `customer_name`, `customer_phone`, "
                "`party_size` y `reservation_datetime`. NUNCA confirmar una reserva al usuario sin "
                "que esta herramienta haya devuelto `status: 'CONFIRMED'`. "
                "PROHIBIDO usarla para cancelar o modificar una reserva existente (cambio de hora, "
                "fecha o número de comensales): eso dejaría la reserva original activa ocupando "
                "otra mesa. Toda cancelación o modificación debe derivarse a `escalate_to_human`."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {
                        "type": "string",
                        "description": "Nombre y apellido del cliente.",
                    },
                    "customer_phone": {
                        "type": "string",
                        "description": "Teléfono de contacto del cliente.",
                    },
                    "customer_email": {
                        "type": "string",
                        "description": "Email opcional del cliente para recibir confirmación y archivo de calendario (.ics).",
                    },
                    "party_size": {
                        "type": "integer",
                        "description": "Número de comensales.",
                    },
                    "reservation_datetime": {
                        "type": "string",
                        "description": "Fecha y hora confirmada en formato ISO 8601 local (YYYY-MM-DDTHH:MM:00).",
                    },
                    "area_preference": {
                        "type": "string",
                        "description": "Zona preferida opcional (ej. 'Terraza', 'Salón Principal').",
                    },
                    "special_requests": {
                        "type": "string",
                        "description": "Alergias, intolerancias, trona, carrito de bebé o notas especiales.",
                    },
                },
                "required": [
                    "customer_name",
                    "customer_phone",
                    "party_size",
                    "reservation_datetime",
                ],
            },
        },
        {
            "type": "function",
            "name": "escalate_to_human",
            "description": (
                "Transfiere la conversación al personal humano del restaurante (`HUMAN_HANDOFF`) "
                "cuando el cliente pide hablar con una persona, el grupo supera el aforo máximo por mesa, "
                "o existe una incidencia/consulta especial que requiere atención humana. "
                "OBLIGATORIO usarla para cualquier cancelación o modificación de una reserva ya "
                "existente (cambio de hora, fecha o comensales), porque el bot no puede cancelar ni "
                "modificar reservas: nunca crees otra reserva con `book_table` en su lugar. Incluye "
                "en `reason` el localizador, nombre, teléfono y el cambio solicitado."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "description": "Motivo detallado de la transferencia al equipo del restaurante.",
                    },
                    "urgency": {
                        "type": "string",
                        "enum": ["low", "medium", "high"],
                        "description": "Nivel de urgencia ('low', 'medium', 'high').",
                    },
                },
                "required": ["reason"],
            },
        },
        {
            "type": "function",
            "name": "search_menu_and_policies",
            "description": (
                "Realiza una búsqueda semántica (RAG) en la carta del restaurante, fichas de alérgenos, "
                "políticas de reserva/cancelación y preguntas frecuentes (FAQs). "
                "Úsala SIEMPRE que el comensal pregunte por platos, precios, ingredientes, opciones "
                "sin gluten/veganas/alérgenos, normas de mascotas o políticas del local."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "Consulta semántica en español (ej. 'platos de pasta sin gluten', "
                            "'postres y precios', 'política de cancelación o mascotas')."
                        ),
                    },
                    "category": {
                        "type": "string",
                        "enum": ["MENU_ITEM", "ALLERGEN_INFO", "POLICY", "FAQ"],
                        "description": "Filtro opcional por categoría de documento.",
                    },
                },
                "required": ["query"],
            },
        },
    ]
