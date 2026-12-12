#!/usr/bin/env bash
# ==============================================================================
# Playmatic (playmatic.es) — Zero/Minimal-Downtime Production Deployment Script
# Usage: bash deploy/deploy.sh [--seed-demo]
# ==============================================================================

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${PROJECT_ROOT}"

COMPOSE_FILE="docker-compose.prod.yml"
ENV_FILE=".env.prod"
BACKUP_DIR="${PROJECT_ROOT}/backups"

echo "======================================================================"
echo " 🚀 Iniciando despliegue de producción de Playmatic (playmatic.es)"
echo "======================================================================"

# 1. Validación previa de archivo .env.prod y secretos críticos
if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[ERROR] No se encontró '${ENV_FILE}' en ${PROJECT_ROOT}." >&2
  echo "        Copia .env.prod.example a .env.prod y configura los secretos antes de desplegar." >&2
  exit 1
fi

if grep -q "REPLACE_WITH_" "${ENV_FILE}"; then
  echo "[ERROR] El archivo '${ENV_FILE}' todavía contiene valores de plantilla ('REPLACE_WITH_...')." >&2
  echo "        Por seguridad, reemplaza todas las claves antes de continuar." >&2
  exit 1
fi

chmod 600 "${ENV_FILE}" || true

# Cargar variables de entorno para usarlas en docker compose
set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

DC_CMD="docker compose -f ${COMPOSE_FILE} --env-file ${ENV_FILE}"

# 2. Sincronización de código desde Git (si estamos en un repositorio Git)
if [[ -d ".git" ]]; then
  echo "-> [1/6] Actualizando código desde el repositorio Git..."
  git fetch --all --prune
  CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
  git pull --ff-only origin "${CURRENT_BRANCH}"
else
  echo "-> [1/6] Directorio sin .git detectado, omitiendo git pull..."
fi

# 3. Compilación de imágenes de producción (Backend API/Worker y Frontend Standalone)
echo "-> [2/6] Compilando imágenes Docker de producción..."
${DC_CMD} build --pull api worker frontend

# 4. Asegurar que PostgreSQL y Redis están levantados y saludables
echo "-> [3/6] Verificando estado de PostgreSQL 16 (pgvector) y Redis 7.4..."
${DC_CMD} up -d postgres redis

echo "   Esperando a que PostgreSQL acepte conexiones..."
for attempt in {1..30}; do
  if ${DC_CMD} exec -T postgres pg_isready -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" >/dev/null 2>&1; then
    echo "   [OK] PostgreSQL saludable."
    break
  fi
  if [[ "${attempt}" -eq 30 ]]; then
    echo "[ERROR] PostgreSQL no respondió a tiempo." >&2
    exit 1
  fi
  sleep 2
done

# 5. Backup preventivo de base de datos y ejecución de migraciones Alembic
mkdir -p "${BACKUP_DIR}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="${BACKUP_DIR}/playmatic_pre_deploy_${TIMESTAMP}.sql.gz"

echo "-> [4/6] Creando snapshot preventivo de base de datos en ${BACKUP_FILE}..."
${DC_CMD} exec -T postgres pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" | gzip > "${BACKUP_FILE}" || true
# Conservar únicamente los últimos 14 backups
ls -1t "${BACKUP_DIR}"/playmatic_pre_deploy_*.sql.gz 2>/dev/null | tail -n +15 | xargs -r rm -f

echo "   Ejecutando migraciones de esquema Alembic (alembic upgrade head)..."
${DC_CMD} run --rm api alembic upgrade head

if [[ "${1:-}" == "--seed-demo" ]]; then
  echo "   Ejecutando carga inicial de restaurante demo (--seed-demo)..."
  ${DC_CMD} run --rm api python -m scripts.seed_demo_restaurant
fi

# 6. Recreación gradual de servicios de aplicación y proxy Caddy
echo "-> [5/6] Actualizando contenedores de aplicación (api, worker, frontend, caddy)..."
${DC_CMD} up -d --remove-orphans api worker frontend caddy

# 7. Verificación de Healthcheck Post-Despliegue (/health/ready)
echo "-> [6/6] Verificando sondas de salud (/health/ready)..."
HEALTH_OK=false
for i in {1..25}; do
  if ${DC_CMD} exec -T api curl -fsS http://localhost:8000/health/ready >/dev/null 2>&1; then
    HEALTH_OK=true
    break
  fi
  sleep 2
done

if [[ "${HEALTH_OK}" != "true" ]]; then
  echo "[ERROR] El endpoint /health/ready del contenedor 'api' no reportó estado saludable." >&2
  ${DC_CMD} logs --tail=50 api
  exit 1
fi

# Limpieza de imágenes huérfanas antiguas
docker image prune -f >/dev/null 2>&1 || true

echo ""
echo "======================================================================"
echo " ✅ Despliegue completado con éxito — Playmatic está EN VIVO"
echo "    - Web & Dashboard: https://playmatic.es"
echo "    - API & Webhooks:  https://api.playmatic.es/api/v1/webhooks/meta"
echo "    - Stream SSE:      https://api.playmatic.es/api/v1/realtime/stream"
echo "======================================================================"
${DC_CMD} ps
