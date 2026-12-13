# Revisión del flujo de reservas (backend Playmatic)

**Alcance:** revisión exclusiva de `backend/app/services/reservation_service.py` y `backend/app/llm/tools.py`.
**Criterio de priorización:** impacto directo en un restaurante piloto real (pérdida de mesas, sobreventa, clientes mal atendidos o fallos en hora punta).

## Resumen de prioridades

| Prioridad | Riesgo para cliente piloto | Huecos clave |
|---|---|---|
| **P0 (Bloqueante)** | Reservas fantasma/duplicadas, imposibilidad de cancelar/modificar, reservas en el pasado o con sala cerrada por emergencia | 1. Evento publicado antes de `commit` y reteniendo locks · 2. Sin cancelación/modificación · 3. Sin validación de fecha pasada ni límite futuro · 4. `create_reservation_atomic` ignora `emergency_booking_pause` · 5. Sin idempotencia ni protección frente a dobles envíos |
| **P1 (Alto)** | Falsos "completo", reservas desplazadas 1-2 h, datos basura en ficha de sala y caídas por configuración incompleta | 6. Cálculo erróneo de aforo simultáneo · 7. Desfase horario si el LLM envía `Z`/offset y fechas sin hora · 8. Alternativas en el pasado o sin fecha tras medianoche · 9. Teléfono, email, `party_size` y `area_preference` mal validados · 10. Caída por `tenant.settings` nulo o con claves `None` |
| **P2 (Medio)** | Casos borde en turnos especiales, mantenimiento y desincronización de esquemas | 11. Ventana fija `±6 h` y mesas `table_id=None` · 12. Corte fijo `17:30` en pausa de emergencia y DST · 13. Concurrencia con otros escritores y errores de BD sin capturar · 14. Esquemas JSON desincronizados de Pydantic y código muerto |

---

## P0 — Bloqueantes para cliente piloto

### 1. Fallo a mitad: evento publicado antes de `commit` y reteniendo locks `FOR UPDATE`
- **Ubicación:** `backend/app/services/reservation_service.py:45, 310, 380, 414-430, 467-472`
- **Problema:** `create_reservation_atomic` adquiere `FOR UPDATE` sobre `Tenant` (`:310`) y las mesas candidatas (`:380`), inserta la reserva vía repositorio (`:414`) y llama inmediatamente a `await self._event_publisher.publish_reservation_created(...)` (`:467-470`) sin controlar el `commit` (de hecho `self._session` en `:45` no se usa en toda la clase).
  - Si el `commit` posterior del llamador falla, ya se habrá emitido confirmación/notificación de una reserva que **no existe en BD** (reserva fantasma).
  - Si falla `publish_reservation_created`, la excepción aborta el flujo tras insertar: si el repositorio ya hizo `commit`, el LLM recibe error y reintenta creando una **doble reserva**; si hace `rollback`, el cliente pierde una reserva válida por un fallo de notificación.
  - Además, el `FOR UPDATE` sobre `Tenant` queda retenido durante I/O externo (`publish_reservation_created`), bloqueando todas las reservas concurrentes del restaurante si el bus/webhook se ralentiza.
- **Corrección mínima:**
  1. Garantizar que el `commit` de la transacción de BD ocurre **antes** de publicar el evento (o usar patrón outbox / `after_commit` en el llamador), nunca dentro del bloque con `FOR UPDATE`.
  2. Envolver `publish_reservation_created` en `try/except` con log estructurado `error` tras el `commit` para que un fallo de notificación nunca rompa ni provoque reintentos sobre una reserva ya confirmada.

### 2. Inexistencia total de cancelación, modificación y consulta de reservas
- **Ubicación:** `backend/app/services/reservation_service.py` (ausente en toda la clase `ReservationService`) y `backend/app/llm/tools.py:177-329` (no existe ninguna tool de consulta, modificación ni cancelación)
- **Problema:** el bot puede crear reservas (`book_table`) y responder políticas de cancelación (`get_business_info` / `search_menu_and_policies`), pero no puede buscar, cancelar ni modificar una reserva existente. En un piloto real, cuando un cliente escriba *"cambiamos a las 21:30"* o *"somos 6 en vez de 4"*, el LLM tenderá a invocar `book_table` de nuevo dejando la reserva original `CONFIRMED` y bloqueando dos mesas. Tampoco `escalate_to_human` (`tools.py:278-284`) instruye derivar cambios/cancelaciones.
- **Corrección mínima:**
  - **Para salir al piloto hoy:** actualizar la descripción de `escalate_to_human` (`tools.py:280-284`) y `book_table` (`tools.py:231-236`) indicando explícitamente que cualquier cancelación o modificación debe derivarse a `escalate_to_human` (nunca crear otra reserva con `book_table`).
  - **Siguiente iteración mínima:** añadir `cancel_reservation(tenant_id, reservation_code_or_phone)` y `reschedule_reservation(...)` en `ReservationService` (reutilizando el lock `for_update=True` de `Tenant`) y exponer sus tools en `tools.py`.

### 3. Sin validación de fechas pasadas ni horizonte máximo de reserva
- **Ubicación:** `backend/app/llm/tools.py:69-75, 150-155` y `backend/app/services/reservation_service.py:111-113, 314-316`
- **Problema:** ni Pydantic (`validate_iso_datetime`) ni `ReservationService` (`check_availability` y `create_reservation_atomic`) comprueban que `target_utc` sea futuro respecto a `datetime.now(timezone.utc)` (ni un margen mínimo de antelación, ni un tope máximo como 90/180 días). Si el LLM se equivoca de año o calcula una hora ya pasada del mismo día, el backend **confirma y guarda la reserva en el pasado**.
- **Corrección mínima:** añadir una validación centralizada en `ReservationService` (llamada al inicio de `check_availability` tras `:113` y en `create_reservation_atomic` tras `:316`) que rechace `target_utc < now_utc + timedelta(minutes=min_lead_minutes)` (ej. `0` o `15` min configurables) con código `PAST_RESERVATION_TIME`, y `target_local.date() > today_local + timedelta(days=max_advance_days)` (ej. `90`) con `TOO_FAR_IN_ADVANCE`.

### 4. `create_reservation_atomic` omite el bloqueo de emergencia (`emergency_booking_pause`)
- **Ubicación:** `backend/app/services/reservation_service.py:127-156` (solo en `check_availability`) frente a `:299-413` (`create_reservation_atomic`)
- **Problema:** el encargado activa la pausa de emergencia porque la sala está desbordada, pero `create_reservation_atomic` no la comprueba. Si el LLM llama directamente a `book_table`, o si el encargado activa la pausa entre `check_table_availability` y `book_table` (condición de carrera TOCTOU), **la reserva entra igualmente**.
- **Corrección mínima:** extraer la comprobación de `emergency_booking_pause` a un método privado `_is_emergency_paused(tenant, target_local) -> bool` e invocarlo al inicio de `create_reservation_atomic` (justo tras `:316`, ya con el lock `for_update=True` sobre `Tenant`), lanzando `ReservationConflictError(code="SHIFT_CLOSED_BY_MANAGER")`.

### 5. Sin idempotencia ni prevención de reservas duplicadas por reintento
- **Ubicación:** `backend/app/services/reservation_service.py:299-430` y `backend/app/llm/tools.py:78-116`
- **Problema:** no existe clave de idempotencia ni verificación de duplicados recientes para el mismo `customer_phone` o `conversation_id` en el mismo servicio/franja. Ante un reintento de webhook, una doble invocación del LLM o un timeout de red, la segunda llamada entra tras liberarse el lock y **asigna una segunda mesa al mismo comensal**.
- **Corrección mínima:** dentro de `create_reservation_atomic` (ya bajo el lock de `Tenant`), comprobar si ya existe una reserva activa (`CONFIRMED`/`PENDING`) para el mismo `tenant_id` + `customer_phone` (normalizado) dentro de `±duration` (o mismo turno/fecha) y, si coincide `party_size` y `target_utc`, devolver esa reserva de forma idempotente (o lanzar `ReservationConflictError(code="DUPLICATE_RESERVATION")`).
