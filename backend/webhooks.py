import hashlib
import hmac
import os
from dotenv import load_dotenv
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session
from database import get_db
import models
import sync

load_dotenv()

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])

CLIENT_SECRET = os.getenv("TIENDANUBE_CLIENT_SECRET", "")
USER_AGENT = os.getenv("APP_USER_AGENT", "TiendanubeGrowthApp (soporte@ejemplo.com)")
BASE_API_URL = "https://api.tiendanube.com/v1"


def _verify_hmac(raw_body: bytes, signature: str | None) -> bool:
    if not CLIENT_SECRET or not signature:
        return False
    computed = hmac.new(
        CLIENT_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(computed, signature.strip())


async def _upsert_single_order(store: models.Store, order_id: str, db: Session) -> None:
    headers = {
        "Authentication": f"bearer {store.access_token}",
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(f"{BASE_API_URL}/{store.tiendanube_store_id}/orders/{order_id}", headers=headers)
        resp.raise_for_status()
        o = resp.json()

    tn_order_id = str(o.get("id") or "")
    if not tn_order_id:
        return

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
    created_at_tn = sync._parse_dt(o.get("created_at"))

    existing = (
        db.query(models.Order)
        .filter(
            models.Order.store_id == store.tiendanube_store_id,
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
            store_id=store.tiendanube_store_id,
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

    db.commit()


@router.post("/tiendanube")
async def receive_tiendanube_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_linkedstore_hmac_sha256: str | None = Header(default=None),
):
    raw_body = await request.body()

    if not _verify_hmac(raw_body, x_linkedstore_hmac_sha256):
        raise HTTPException(status_code=401, detail="Firma HMAC inválida")

    payload = await request.json()
    store_id = str(payload.get("store_id") or "")
    event = payload.get("event") or ""
    order_id = str(payload.get("id") or "")

    store = (
        db.query(models.Store)
        .filter(models.Store.tiendanube_store_id == store_id)
        .first()
    )
    if not store:
        return {"status": "ignored", "reason": "store_not_found"}

    if event.startswith("order/") and order_id:
        await _upsert_single_order(store, order_id, db)

    return {"status": "ok", "event": event, "order_id": order_id}