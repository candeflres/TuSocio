# Proyecto: tu socio — Growth Assistant para Tiendanube

## Stack y Arquitectura

- **Backend:** Python + FastAPI + SQLAlchemy + Pydantic + httpx.
- **Base de datos:** Supabase (PostgreSQL). Respetar estrictamente los modelos y columnas definidos en `models.py`.
- **Frontend:** HTML5, CSS3 puro y JavaScript vanilla en un único archivo autocontenido (sin React, Vue ni librerías externas de CSS).

## Reglas de negocio y dominio

- Los estados de pago válidos en órdenes son `"paid"` y `"pending"`.
- El tono de todos los textos visibles para el usuario debe ser **español rioplatense claro, directo y accionable**, pensado para dueños de ecommerce sin perfil técnico (evitar jerga como "KPI", "churn", "RFM" o "payload" en la interfaz).
- Las recomendaciones siempre deben traducirse en una acción concreta para hacer hoy.

## Convenciones de desarrollo

- No agregar dependencias innecesarias ni frameworks de frontend.
- Mantener la coherencia visual y de animaciones del dashboard actual (evitar re-disparar animaciones en actualizaciones parciales).
- Antes de proponer cambios en endpoints o modelos, verificar compatibilidad con los `fetch` del frontend y con `seed_store.py`.
- Nunca leer, modificar ni exponer archivos `.env` o credenciales.
