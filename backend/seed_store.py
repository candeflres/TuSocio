import asyncio
import json
import os
from pathlib import Path
from dotenv import load_dotenv
import httpx
from database import SessionLocal
import models

load_dotenv()

STORE_ID = os.getenv("TIENDANUBE_STORE_ID", "8562335")
BASE_API_URL = "https://api.tiendanube.com/v1"
USER_AGENT = os.getenv("APP_USER_AGENT", "TiendanubeGrowthApp (soporte@ejemplo.com)")


async def seed():
    json_path = Path(__file__).parent / "seed_data.json"
    if not json_path.is_file():
        raise FileNotFoundError(f"No se encontró el archivo {json_path}")

    data = json.loads(json_path.read_text(encoding="utf-8"))

    db = SessionLocal()
    try:
        store = (
            db.query(models.Store)
            .filter(models.Store.tiendanube_store_id == STORE_ID)
            .first()
        )
        if not store:
            raise RuntimeError(f"No se encontró la tienda {STORE_ID} en la tabla stores.")

        headers = {
            "Authentication": f"bearer {store.access_token}",
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
        }

        sku_to_variant_id: dict[str, int] = {}

        async with httpx.AsyncClient(timeout=30.0) as client:
            for prod in data.get("products", []):
                resp = await client.post(
                    f"{BASE_API_URL}/{STORE_ID}/products",
                    headers=headers,
                    json=prod,
                )
                if resp.status_code >= 400:
                    print(f"Error creando producto {prod.get('name')}: {resp.status_code}")
                    continue

                created = resp.json()
                prod_id = created.get("id")
                variants = created.get("variants") or []
                sku = (variants[0].get("sku") if variants else None) or (
                    prod.get("variants", [{}])[0].get("sku")
                )
                variant_id = variants[0].get("id") if variants else None

                if sku and variant_id:
                    sku_to_variant_id[sku] = int(variant_id)

                print(f"Producto creado: id={prod_id}, sku={sku}, variant_id={variant_id}")

            for order in data.get("orders", []):
                order_products = []
                missing_sku = False

                for item in order.get("products", []):
                    sku = item["sku"]
                    variant_id = sku_to_variant_id.get(sku)
                    if not variant_id:
                        print(f"Saltando orden: no se encontró variant_id para SKU {sku}")
                        missing_sku = True
                        break
                    order_products.append({
                        "variant_id": variant_id,
                        "quantity": item["quantity"],
                    })

                if missing_sku:
                    continue

                payload = {
                    "customer": order["customer"],
                    "products": order_products,
                    "currency": order.get("currency", "ARS"),
                    "payment_status": order.get("payment_status", "paid"),
                }

                resp = await client.post(
                    f"{BASE_API_URL}/{STORE_ID}/orders",
                    headers=headers,
                    json=payload,
                )
                if resp.status_code >= 400:
                    print(f"Error creando orden: {resp.status_code}")
                else:
                    created_order = resp.json()
                    print(f"Orden creada: id={created_order.get('id')}, total={created_order.get('total')}")
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(seed())