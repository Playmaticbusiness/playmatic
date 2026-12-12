# Despliegue en VPS: opciones, precios y pasos

Fecha: 13 de diciembre de 2026. Precios consultados en comparativas que citan
las páginas oficiales de cada proveedor (noviembre de 2026); verificar el
precio final en la web del proveedor antes de contratar, porque Hetzner
reajustó tarifas dos veces en 2026 y su gama barata ha tenido problemas de
disponibilidad.

## Qué necesita Playmatic

El stack de producción (`docker-compose.prod.yml`) levanta 6 contenedores:
Caddy, frontend Next.js, API FastAPI, worker ARQ, PostgreSQL con pgvector y
Redis. Mínimo viable: 2 vCPU y 4 GB de RAM. Cómodo para construir imágenes y
crecer con los primeros clientes: 4 vCPU y 8 GB.

## Opciones comparadas

| Proveedor | Plan | Recursos | Precio | Notas |
|---|---|---|---|---|
| OVHcloud | VPS-1 | 2 vCores, 4 GB, 40 GB NVMe | 3,81 €/mes + IVA (4,61 € con IVA), compromiso 12 meses | Tráfico ilimitado 500 Mbit/s, copia diaria incluida |
| OVHcloud | VPS-2 | 4 vCores, 8 GB, 75 GB NVMe | 7,21 €/mes + IVA (8,72 € con IVA) | 1 Gbit/s; margen cómodo |
| Contabo | Cloud VPS 4 | 4 vCPU, 8 GB, 100 GB SSD | 4,40 €/mes + IVA los primeros 24 meses (5,50 € tarifa) | Más recursos por euro; puerto 200 Mbit/s, soporte básico, cuota de alta en contrato mensual |
| Hetzner | CX23 | 2 vCPU, 4 GB, 40 GB NVMe | 5,99 €/mes + IVA con IPv4 | Solo Europa; disponibilidad irregular en 2026 |
| Hetzner | CX33 | 4 vCPU, 8 GB, 80 GB NVMe | 8,99 €/mes + IVA con IPv4 | 20 TB de tráfico; facturación por horas sin permanencia |

## Recomendación

- **Si Hetzner tiene stock**: CX33 (8,99 € + IVA), sin permanencia y con el
  script `deploy/setup_vps.sh` ya pensado para Hetzner/Ubuntu 24.04. Se puede
  apagar y dejar de pagar si el piloto no cuaja.
- **Si no hay stock o prima el precio**: OVHcloud VPS-2 (8,72 € con IVA) con
  copia diaria incluida, o VPS-1 (4,61 € con IVA) si se quiere gastar lo
  mínimo para el piloto aceptando 4 GB.
- Contabo es el más barato en recursos, pero exige 24 meses para el precio
  bueno; para un piloto sin validar, mejor sin permanencia.

## Pasos cuando se contrate

1. Crear el servidor con **Ubuntu 24.04** y añadir la clave SSH. Anotar la IP.
2. DNS de `playmatic.es`: registros A de `api` y `app` (y `www` si se mueve la
   web) apuntando a la IP. Esperar a que resuelvan antes de arrancar Caddy,
   que pide los certificados TLS automáticamente.
3. En el servidor: clonar el repo y ejecutar `sudo bash deploy/setup_vps.sh`
   (actualiza, crea swap de 2 GB, UFW, fail2ban, Docker).
4. Copiar `.env.prod.example` a `.env.prod` y rellenar valores reales:
   contraseñas nuevas de PostgreSQL y Redis (rotando las que estuvieron en el
   repo público), `SECRET_KEY` larga aleatoria, tokens y app secret de Meta
   regenerados, clave de Gemini y de Brevo. Nunca subir `.env.prod` a Git.
5. Ejecutar `bash deploy/deploy.sh`: valida secretos, hace copia previa y
   levanta el compose de producción con migraciones.
6. Comprobar `https://api.playmatic.es/api/v1/health` y entrar en
   `https://app.playmatic.es` creando el primer tenant (Playmatic) y su
   usuario.
7. En Meta for Developers, cambiar el callback del webhook de Instagram de
   Render a `https://api.playmatic.es/api/v1/webhooks/meta` con el verify
   token maestro, y probar un DM real de extremo a extremo.
8. Dejar Render como respaldo unos días y luego apagarlo. Programar copias de
   la base de datos fuera del servidor.

## Coste total estimado del piloto

VPS 5-11 €/mes con IVA según plan, más el consumo de la API de Gemini por
mensaje. Sin permanencia en Hetzner; 12 meses en OVHcloud para el precio
anunciado.
