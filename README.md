# tu socio — Growth Assistant para Tiendanube

**tu socio** es un asistente visual y accionable pensado para comerciantes de Tiendanube que quieren tomar decisiones rápidas sin perderse en tablas complejas ni métricas difíciles de leer.

---

## Resumen

El proyecto conecta los datos de una tienda de Tiendanube con una base de datos relacional y un panel web simple. A partir de las ventas, productos y clientes sincronizados, genera recomendaciones prácticas del día (como combos sugeridos, fidelización, recuperación de clientes inactivos o pedidos por destrabar), muestra productos estrella y dormidos, y permite descargar listas en CSV para actuar rápido.

---

## ¿Por qué existe este proyecto?

Muchos emprendedores y pequeños comercios online tienen información valiosa en su tienda, pero no tienen tiempo ni herramientas simples para convertir esos datos en una acción concreta:

* **Falta de claridad accionable:** ver números sueltos no dice qué hacer hoy; el asistente traduce los datos en sugerencias directas.
* **Fricción en tareas cotidianas:** exportar contactos clave o detectar qué productos no rotan o qué pedidos requieren seguimiento suele quedar postergado.
* **Interfaz liviana y directa:** prioriza acciones claras, estados de carga visibles y filtros rápidos en lugar de abrumar con paneles densos.

---

## Objetivo

Brindar a los dueños de tiendas de Tiendanube un tablero claro, ágil y centrado en el crecimiento que permita:

1. Sincronizar productos, pedidos y clientes de la tienda.
2. Detectar oportunidades de venta, combos, clientes VIP, compradores a recuperar y fricciones operativas.
3. Exportar segmentos de clientes en CSV para campañas manuales o seguimiento directo.
4. Visualizar de un vistazo qué productos impulsan la tienda y cuáles llevan tiempo sin movimiento.

---

## Tecnologías

* **Backend:** Python, FastAPI, SQLAlchemy, Pydantic y `httpx` para el consumo de la API de Tiendanube.
* **Base de datos:** Supabase (PostgreSQL) / modelos relacionales gestionados con SQLAlchemy.
* **Frontend:** HTML5, CSS3 puro (animaciones CSS y diseño responsive) y JavaScript vanilla (Web Audio API para feedback auditivo al completar actualizaciones).
* **Utilidades y pruebas:** script de seeding (`seed_store.py`) para simular escenarios realistas de catálogo, clientes y órdenes.

---

## Limitaciones actuales

Como es una versión en evolución (MVP / desarrollo), tiene estas limitaciones importantes a tener en cuenta:

* **Acciones mayormente asistidas/manuales:** el asistente sugiere acciones y exporta CSVs, pero no envía mensajes automáticos ni ejecuta cambios directos en la tienda por sí solo.
* **Dependencia de sincronización:** los análisis reflejan los datos sincronizados hasta el último clic en actualizar ventas o regenerar consejos.
* **Reglas de negocio iniciales:** los criterios de productos dormidos, inactividad de clientes o combos están basados en reglas iniciales pensadas para validar el flujo y pueden requerir ajuste fino según el rubro o volumen de cada tienda.
* **Uso y pruebas en entorno local/desarrollo:** está enfocado en iterar rápido sobre el flujo de datos y la experiencia del usuario antes de escalar a un entorno multi-tienda productivo completo.

---

## Próximas actualizaciones

En las próximas iteraciones se busca incorporar:

* **Agregar recomendaciones:** sumar nuevos tipos de sugerencias prácticas para impulsar ventas, rotación y retención.
* **Agregar recomendaciones con IA:** generar consejos más contextuales y adaptados al comportamiento de cada tienda mediante inteligencia artificial.
* **Conectar en vivo los datos:** evolucionar hacia una conexión y actualización de datos en tiempo real / en vivo para reducir la dependencia de disparadores manuales.
