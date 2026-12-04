# Proyecto: Asistente de Crecimiento para Tiendanube (MVP)

## Objetivo

App embebida en Tiendanube enfocada en insights accionables para emprendedores (combos con Market Basket Analysis, segmentación RFM de clientes y diagnóstico de fricción en pagos/envíos). Sin facturación ni contabilidad.

## Stack Técnico

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy, Pydantic, Pandas, MLxtend, HTTPX.
- **Base de datos:** PostgreSQL (Supabase en la nube).
- **Frontend:** React, Vite, `@tiendanube/nexo`, `@nimbus-ds/components`.
- **Túnel local:** Cloudflare Tunnel (`https://letters-roots-eds-quit.trycloudflare.com`).

## Reglas de Desarrollo

- Toda tabla debe incluir `store_id` para aislar los datos por tienda.
- Usar `DECIMAL` (Numeric) para montos y precios, nunca `FLOAT`.
- En llamadas a la API de Tiendanube incluir siempre `Authentication: bearer {access_token}` y `User-Agent: TiendanubeGrowthApp (tu-email@ejemplo.com)`.
- Webhooks: validar firma HMAC-SHA256 (`X-Linkedstore-HMAC-SHA256`) y responder `200 OK` rápido antes de procesar datos pesados.
