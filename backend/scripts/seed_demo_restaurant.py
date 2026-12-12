"""Bootstrap script to seed 'La Mafia Se Sienta a la Mesa (Málaga Centro)' demo tenant.

Usage:
    python -m scripts.seed_demo_restaurant
"""
import asyncio
from datetime import time
import hashlib
import math
from typing import Any
import uuid

from sqlalchemy import select
import structlog

from app.core.config import settings
from app.core.logging import setup_logging
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal, engine
from app.domain.enums import ChannelType, KnowledgeCategory, UserRole
from app.domain.models.channel_credential import ChannelCredential
from app.domain.models.knowledge import KnowledgeDocument
from app.domain.models.reservation import (
    DiningArea,
    OperatingHours,
    RestaurantTable,
)
from app.domain.models.tenant import Tenant
from app.domain.models.user import User
from app.services.rag_service import GoogleGenAIEmbeddingProvider

logger = structlog.get_logger(__name__)

DEMO_TENANT_SLUG = "la-mafia-malaga-centro"
DEMO_ADMIN_EMAIL = "admin@playmatic.es"
DEMO_ADMIN_PASSWORD = "PlaymaticAdmin2026!"


def deterministic_fallback_vector(text: str, dims: int = 768) -> list[float]:
    """Generate a normalized deterministic 768-dim vector when GEMINI_API_KEY is not set in local dev."""
    raw_values: list[float] = []
    for i in range(dims):
        digest = hashlib.sha256(f"{text}:{i}".encode("utf-8")).digest()
        val = (int.from_bytes(digest[:4], "big") / 0xFFFFFFFF) * 2.0 - 1.0
        raw_values.append(val)
    norm = math.sqrt(sum(v * v for v in raw_values)) or 1.0
    return [round(v / norm, 6) for v in raw_values]


async def compute_seed_embedding(text: str) -> list[float]:
    """Use GoogleGenAIEmbeddingProvider if `GEMINI_API_KEY` is configured, else deterministic L2 vector."""
    if settings.GEMINI_API_KEY and not settings.GEMINI_API_KEY.startswith("your_"):
        provider = GoogleGenAIEmbeddingProvider()
        return await provider.embed_text(text, task_type="RETRIEVAL_DOCUMENT")
    return deterministic_fallback_vector(text, dims=settings.EMBEDDING_DIMENSIONS)


DEMO_KNOWLEDGE_ITEMS: list[dict[str, Any]] = [
    {
        "category": KnowledgeCategory.MENU_ITEM,
        "title": "Risotto Tartufato e Funghi con Ibérico",
        "content": (
            "Arroz carnaroli cremoso con crema de trufa negra, setas variadas salteadas, "
            "virutas de jamón ibérico de bellota y queso Grana Padano D.O.P. Precio: 17,90 €. "
            "Disponible opción sin gluten bajo petición."
        ),
        "metadata": {
            "price_eur": 17.90,
            "course": "Risottos",
            "allergens": ["lácteos", "sulfitos"],
            "gluten_free_available": True,
        },
    },
    {
        "category": KnowledgeCategory.MENU_ITEM,
        "title": "Gigantoni de Cordero Lechal en Salsa Pedro Ximénez",
        "content": (
            "Pasta fresca rellena de cordero lechal asado a baja temperatura con reducción de "
            "vino dulce Pedro Ximénez, uvas pasas y piñones tostados. Precio: 19,50 €. "
            "Alérgenos: gluten, huevo, lácteos, frutos de cáscara (piñones), sulfitos."
        ),
        "metadata": {
            "price_eur": 19.50,
            "course": "Top Tradizionale & Originale",
            "allergens": ["gluten", "huevo", "lácteos", "frutos_de_cascara", "sulfitos"],
            "gluten_free_available": False,
        },
    },
    {
        "category": KnowledgeCategory.MENU_ITEM,
        "title": "Pizza Scamorza e Melanzane (Opción Vegetariana)",
        "content": (
            "Base de masa artesana fermentada 48h con tomate San Marzano, mozzarella, "
            "queso scamorza ahumado, berenjena asada, tomates cherry confitados y albahaca fresca. "
            "Precio: 15,80 €. Alérgenos: gluten, lácteos."
        ),
        "metadata": {
            "price_eur": 15.80,
            "course": "Pizzas Artesanas",
            "allergens": ["gluten", "lácteos"],
            "vegetarian": True,
        },
    },
    {
        "category": KnowledgeCategory.ALLERGEN_INFO,
        "title": "Protocolo para Celíacos y Platos Sin Gluten",
        "content": (
            "Disponemos de pasta sin gluten (penne rigate) y bases de pizza sin gluten elaboradas "
            "en zona controlada para evitar contaminación cruzada. Todos nuestros risottos son "
            "naturalmente libres de gluten. Es imprescindible indicarlo al hacer la reserva."
        ),
        "metadata": {
            "allergens_covered": ["gluten"],
            "cross_contamination_protocol": True,
        },
    },
    {
        "category": KnowledgeCategory.POLICY,
        "title": "Política de Reservas, Tiempo de Cortesía y Mascotas",
        "content": (
            "Guardamos la mesa durante 15 minutos de cortesía tras la hora reservada. "
            "Para grupos de más de 8 personas se requiere confirmación con el encargado. "
            "Se admiten mascotas educadas únicamente en las mesas de la Terraza Exterior."
        ),
        "metadata": {
            "grace_period_minutes": 15,
            "max_auto_party_size": 8,
            "pets_allowed_zone": "Terraza",
        },
    },
]


async def seed_demo_restaurant() -> dict[str, Any]:
    """Idempotently seed the demo restaurant, credentials, shifts, areas, tables, admin user, and RAG items."""
    setup_logging()
    async with AsyncSessionLocal() as session:
        existing_stmt = select(Tenant).where(Tenant.slug == DEMO_TENANT_SLUG)
        tenant = (await session.execute(existing_stmt)).scalar_one_or_none()

        if tenant is None:
            tenant = Tenant(
                id=uuid.uuid4(),
                name="La Mafia Se Sienta a la Mesa (Málaga Centro)",
                slug=DEMO_TENANT_SLUG,
                timezone="Europe/Madrid",
                contact_email="malaga@lamafia.es",
                contact_phone="+34952001122",
                is_active=True,
                settings={
                    "auto_assign_tables": True,
                    "default_reservation_duration_minutes": 90,
                    "turnover_buffer_minutes": 15,
                    "notification_email": "reservas.malaga@playmatic.es",
                    "location": {
                        "address": "Calle Bolsa 7, 29015 Málaga",
                        "parking": "Parking Camas y Parking Plaza de la Marina a 3 min a pie",
                    },
                    "policies": {
                        "grace_period_minutes": 15,
                        "pets": "Permitidas en Terraza Exterior",
                    },
                },
                system_prompt_override=(
                    "Destaca nuestra especialidad en cocina italo-mediterránea y recuerda "
                    "preguntar siempre si algún comensal necesita pasta o pizza sin gluten."
                ),
            )
            session.add(tenant)
            await session.flush()

            # Channel Credentials (WhatsApp + Instagram)
            wa_cred = ChannelCredential(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                channel_type=ChannelType.WHATSAPP,
                external_account_id="WABA_MALAGA_001",
                phone_number_id="PHONE_MALAGA_001",
                display_identifier="+34952001122",
                access_token="EAAG_DEMO_WHATSAPP_TOKEN",
                app_secret=None,
                verify_token="lamafia_malaga_verify_token",
                is_active=True,
            )
            ig_cred = ChannelCredential(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                channel_type=ChannelType.INSTAGRAM,
                external_account_id="IG_MALAGA_001",
                phone_number_id="IG_MALAGA_001",
                display_identifier="@lamafiamalaga",
                access_token="EAAG_DEMO_INSTAGRAM_TOKEN",
                app_secret=None,
                verify_token="lamafia_malaga_verify_token",
                is_active=True,
            )
            session.add_all([wa_cred, ig_cred])

            # Operating Hours: Monday(0) to Sunday(6) - Comida (13:00-16:30) and Cena (20:00-23:30)
            for day_idx in range(7):
                session.add_all(
                    [
                        OperatingHours(
                            id=uuid.uuid4(),
                            tenant_id=tenant.id,
                            day_of_week=day_idx,
                            shift_name="Comida",
                            open_time=time(13, 0),
                            close_time=time(16, 30),
                            is_closed=False,
                        ),
                        OperatingHours(
                            id=uuid.uuid4(),
                            tenant_id=tenant.id,
                            day_of_week=day_idx,
                            shift_name="Cena",
                            open_time=time(20, 0),
                            close_time=time(23, 30),
                            is_closed=False,
                        ),
                    ]
                )

            # Dining Areas: Salón Principal & Terraza
            salon = DiningArea(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                name="Salón Principal",
                description="Salón interior climatizado con decoración italo-mediterránea",
                max_capacity=40,
                is_active=True,
            )
            terraza = DiningArea(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                name="Terraza",
                description="Terraza peatonal en Calle Bolsa (pet-friendly)",
                max_capacity=24,
                is_active=True,
            )
            session.add_all([salon, terraza])
            await session.flush()

            # 8 Restaurant Tables across Salón Principal (5 tables) and Terraza (3 tables)
            table_specs = [
                (salon.id, "S-01", 1, 2, False),
                (salon.id, "S-02", 2, 4, True),
                (salon.id, "S-03", 2, 4, True),
                (salon.id, "S-04", 4, 6, True),
                (salon.id, "S-05", 6, 8, False),
                (terraza.id, "T-01", 1, 2, False),
                (terraza.id, "T-02", 2, 4, True),
                (terraza.id, "T-03", 4, 6, True),
            ]
            for area_id, number, c_min, c_max, combinable in table_specs:
                session.add(
                    RestaurantTable(
                        id=uuid.uuid4(),
                        tenant_id=tenant.id,
                        area_id=area_id,
                        table_number=number,
                        capacity_min=c_min,
                        capacity_max=c_max,
                        is_combinable=combinable,
                        is_active=True,
                    )
                )

            # Owner User (`admin@playmatic.es`)
            owner_user = User(
                id=uuid.uuid4(),
                tenant_id=tenant.id,
                email=DEMO_ADMIN_EMAIL,
                hashed_password=hash_password(DEMO_ADMIN_PASSWORD),
                full_name="Administrador Playmatic Málaga",
                role=UserRole.OWNER,
                is_active=True,
            )
            session.add(owner_user)

            # Knowledge Base Documents with 768-dim embeddings
            for item in DEMO_KNOWLEDGE_ITEMS:
                combined = f"{item['title']}\n{item['content']}"
                vec = await compute_seed_embedding(combined)
                session.add(
                    KnowledgeDocument(
                        id=uuid.uuid4(),
                        tenant_id=tenant.id,
                        category=item["category"],
                        title=item["title"],
                        content=item["content"],
                        doc_metadata=item["metadata"],
                        embedding=vec,
                        is_active=True,
                    )
                )

            await session.commit()
            logger.info(
                "seed_demo_restaurant_completed",
                tenant_id=str(tenant.id),
                slug=tenant.slug,
                admin_email=DEMO_ADMIN_EMAIL,
            )
        else:
            logger.info(
                "seed_demo_restaurant_already_exists",
                tenant_id=str(tenant.id),
                slug=tenant.slug,
            )

        return {
            "tenant_id": str(tenant.id),
            "slug": tenant.slug,
            "admin_email": DEMO_ADMIN_EMAIL,
        }


async def _main() -> None:
    try:
        await seed_demo_restaurant()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
