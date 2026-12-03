# Despliegue en un Droplet de DigitalOcean

Los tres contenedores (db, backend, frontend) corren con Docker Compose en el Droplet. Solo el frontend
publica un puerto; la base de datos y la API quedan en la red interna de Compose.

## Requisitos del Droplet
- Docker Engine con el plugin `docker compose`.
- 1 GB de RAM alcanza para 25 productos; con 2 GB hay margen para compilar las imágenes en el Droplet.

## Pasos

```bash
# 1. Copiar el repositorio (git clone o rsync)
rsync -av --exclude node_modules --exclude .venv --exclude output ./ usuario@IP_DEL_DROPLET:/opt/altara/

# 2. En el Droplet
cd /opt/altara
cp .env.example .env && nano .env          # POSTGRES_PASSWORD, ALTARA_SECRET_KEY (openssl rand -hex 32),
                                           # ALTARA_ADMIN_EMAIL/PASSWORD, GEMINI_API_KEY, HTTP_PORT
mkdir -p output && sudo chown 1000:1000 output   # el backend corre con uid 1000 (cargas, resultados, caché)
docker compose up --build -d
# Procesa desde la interfaz (Cargas › Procesar) o por línea de comandos:
docker compose exec backend python -m altara.pipeline --no-llm
```

## HTTPS
Para exponerlo con un dominio, la opción más simple es poner Caddy delante (certificado automático) o
publicar `HTTP_PORT=80` y usar un Load Balancer de DigitalOcean con certificado. Con HTTPS activo pon
`ALTARA_COOKIE_SECURE=1`. La app exige inicio de sesión, pero no limita intentos fallidos: si la URL será
pública, conviene además restringir por IP en el firewall del Droplet.

## Respaldo
`output/` guarda los paquetes cargados, los resultados y la caché de la IA; la base guarda usuarios, reglas,
corridas y decisiones (`docker compose exec db pg_dump -U altara altara > respaldo.sql`).

## Actualizar
```bash
cd /opt/altara && git pull && docker compose up --build -d
```
