import os
from datetime import datetime, timezone
from dotenv import load_dotenv
import httpx
from sqlalchemy.orm import Session
import models

load_dotenv()

USER_AGENT = os.getenv("APP_USER_AGENT", "TiendanubeGrowthApp (soporte@ejemplo.com)")
BASE_API_URL = "https://api.tiendanube.com/v1"


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _extract_name(name_field) -> str:
    if isinstance(name_field, dict):
        return name_field.get("es") or next(iter(name_field.values()), "Sin nombre")
    return str(name_field) if name_field else "Sin nombre"


def _parse_dt(dt_str: str | None) -> datetime | None:
    if not dt_str:
        return None
    try:
        return datetime.fromisoformat(dt_str.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


async def sync_products(client: httpx.AsyncClient, store_id: str, headers: dict, db: Session) -> int:
    page = 1
    synced_count = 0

    while True:
        url = f"{BASE_API_URL}/{store_id}/products?page={page}&per_page=50"
        resp = await client.get(url, headers=headers)

        if resp.status_code == 404:
            break
        resp.raise_for_status()

        items = resp.json()
        if not items:
            break

        for item in items:
            tn_prod_id = str(item.get("id") or "")
            if not tn_prod_id:
                continue
            name = _extract_name(item.get("name"))
            variants = item.get("variants") or []
            images = item.get("images") or []
            price = float(variants[0].get("price", 0)) if variants else 0.0
            image_url = images[0].get("src") if images and isinstance(images[0], dict) else None

            existing = (
                db.query(models.Product)
                .filter(
                    models.Product.store_id == store_id,
                    models.Product.tiendanube_product_id == tn_prod_id,
                )
                .first()
            )
            if existing:
                existing.name = name
                existing.price = price
                existing.image_url = image_url
            else:
                db.add(
                    models.Product(
                        store_id=store_id,
                        tiendanube_product_id=tn_prod_id,
                        name=name,
                        price=price,
                        image_url=image_url,
                    )
                )
            synced_count += 1

        db.commit()
        if len(items) < 50:
            break
        page += 1

    return synced_count


async def sync_orders(client: httpx.AsyncClient, store_id: str, headers: dict, db: Session) -> int:
    page = 1
    synced_count = 0

    while True:
        url = f"{BASE_API_URL}/{store_id}/orders?page={page}&per_page=50"
        resp = await client.get(url, headers=headers)

        if resp.status_code == 404:
            break
        resp.raise_for_status()

        orders_data = resp.json()
        if not orders_data:
            break

        for o in orders_data:
            tn_order_id = str(o.get("id") or "")
            if not tn_order_id:
                continue
            customer = o.get("customer") or {}
            customer_id = str(customer.get("id")) if customer.get("id") else None
            customer_name = customer.get("name")
            customer_email = customer.get("email")
            customer_phone = customer.get("phone")
            total = float(o.get("total") or 0)
            payment_status = o.get("payment_status")
            shipping_status = o.get("shipping_status")
            payment_method = o.get("gateway_name") or o.get("gateway")
            shipping_method = o.get("shipping_option") or o.get("shipping")
            created_at_tn = _parse_dt(o.get("created_at"))

            existing = (
                db.query(models.Order)
                .filter(
                    models.Order.store_id == store_id,
                    models.Order.tiendanube_order_id == tn_order_id,
                )
                .first()
            )

            if existing:
                existing.customer_name = customer_name
                existing.customer_email = customer_email
                existing.customer_phone = customer_phone
                existing.total = total
                existing.payment_status = payment_status
                existing.shipping_status = shipping_status
                existing.payment_method = payment_method
                existing.shipping_method = shipping_method
                existing.items.clear()
                for prod in o.get("products") or []:
                    existing.items.append(
                        models.OrderItem(
                            tiendanube_product_id=str(prod.get("product_id") or prod.get("id")),
                            product_name=prod.get("name") or "Producto sin nombre",
                            quantity=int(prod.get("quantity") or 1),
                            unit_price=float(prod.get("price") or 0),
                        )
                    )
            else:
                order_obj = models.Order(
                    store_id=store_id,
                    tiendanube_order_id=tn_order_id,
                    customer_external_id=customer_id,
                    customer_name=customer_name,
                    customer_email=customer_email,
                    customer_phone=customer_phone,
                    total=total,
                    payment_status=payment_status,
                    shipping_status=shipping_status,
                    payment_method=payment_method,
                    shipping_method=shipping_method,
                    created_at_tn=created_at_tn,
                )
                db.add(order_obj)
                db.flush()

                for prod in o.get("products") or []:
                    db.add(
                        models.OrderItem(
                            order_id=order_obj.id,
                            tiendanube_product_id=str(prod.get("product_id") or prod.get("id")),
                            product_name=prod.get("name") or "Producto sin nombre",
                            quantity=int(prod.get("quantity") or 1),
                            unit_price=float(prod.get("price") or 0),
                        )
                    )

            synced_count += 1

        db.commit()
        if len(orders_data) < 50:
            break
        page += 1

    return synced_count


async def sync_store_data(store: models.Store, db: Session) -> dict:
    headers = {
        "Authentication": f"bearer {store.access_token}",
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        products_count = await sync_products(client, store.tiendanube_store_id, headers, db)
        orders_count = await sync_orders(client, store.tiendanube_store_id, headers, db)

    store.last_synced_at = _utc_now_naive()
    db.commit()

    return {
        "store_id": store.tiendanube_store_id,
        "products_synced": products_count,
        "orders_synced": orders_count,
    }