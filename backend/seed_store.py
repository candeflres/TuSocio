import asyncio
import random
from datetime import datetime, timedelta, timezone
import httpx

from database import SessionLocal
import models
import sync

EXTRA_PRODUCTS = [
    {
        "name": {"es": "Mate Imperial de Calabaza y Alpaca"},
        "variants": [{"price": "38500.00", "stock": 25}],
        "images": [{"src": "https://images.unsplash.com/photo-1595981267035-7b04ca84a82d?w=400"}],
    },
    {
        "name": {"es": "Bombilla Pico de Loro Acero Inoxidable"},
        "variants": [{"price": "9800.00", "stock": 60}],
        "images": [{"src": "https://images.unsplash.com/photo-1514432324607-a09d9b4aefdd?w=400"}],
    },
    {
        "name": {"es": "Termo Media Manija Acero 1 Litro"},
        "variants": [{"price": "54000.00", "stock": 18}],
        "images": [{"src": "https://images.unsplash.com/photo-1602143407151-7111542de6e8?w=400"}],
    },
    {
        "name": {"es": "Yerbera y Azucarera Cuero Ecológico"},
        "variants": [{"price": "22900.00", "stock": 30}],
        "images": [{"src": "https://images.unsplash.com/photo-1584917865442-de89df76afd3?w=400"}],
    },
    {
        "name": {"es": "Bolso Matero Rígido Impermeable"},
        "variants": [{"price": "46500.00", "stock": 15}],
        "images": [{"src": "https://images.unsplash.com/photo-1553062407-98eeb64c6a62?w=400"}],
    },
    {
        "name": {"es": "Set de Posavasos de Madera Grabados x4"},
        "variants": [{"price": "12500.00", "stock": 40}],
        "images": [{"src": "https://images.unsplash.com/photo-1610701596007-11502861dcfa?w=400"}],
    },
    {
        "name": {"es": "Termo Bala Clásico 750ml (Edición Limitada)"},
        "variants": [{"price": "41000.00", "stock": 12}],
        "images": [{"src": "https://images.unsplash.com/photo-1523362628745-0c100150b504?w=400"}],
    },
]

NEW_CUSTOMERS = [
    {"name": "Lucía Fernández", "email": "lucia.fernandez.demo@example.com", "phone": "+54 9 11 4521-8890"},
    {"name": "Martín Gómez", "email": "martin.gomez.demo@example.com", "phone": "+54 9 223 512-3344"},
    {"name": "Sofía Pereyra", "email": "sofia.pereyra.demo@example.com", "phone": "+54 9 351 678-9012"},
    {"name": "Valentín Rojas", "email": "valentin.rojas.demo@example.com", "phone": "+54 9 11 3890-1122"},
    {"name": "Camila Sosa", "email": "camila.sosa.demo@example.com", "phone": "+54 9 221 445-6677"},
    {"name": "Julián Álvarez", "email": "julian.alvarez.demo@example.com", "phone": "+54 9 341 590-2233"},
    {"name": "Florencia Díaz", "email": "flor.diaz.demo@example.com", "phone": "+54 9 11 6234-7788"},
    {"name": "Nicolás Torres", "email": "nico.torres.demo@example.com", "phone": "+54 9 223 498-1100"},
    {"name": "Agustina Romero", "email": "agus.romero.demo@example.com", "phone": "+54 9 11 5543-9901"},
    {"name": "Tomás Benítez", "email": "tomas.benitez.demo@example.com", "phone": "+54 9 261 432-5566"},
]


async def run_seed(store_id: str, total_orders: int = 50, create_products: bool = False):
    db = SessionLocal()
    try:
        store = (
            db.query(models.Store)
            .filter(models.Store.tiendanube_store_id == store_id)
            .first()
        )
        if not store:
            print(f"No se encontró la tienda {store_id} en la base de datos.")
            return

        headers = {
            "Authentication": f"bearer {store.access_token}",
            "User-Agent": "TuSocioGrowthApp (contacto@tusocio.app)",
            "Content-Type": "application/json",
        }
        base_url = f"https://api.tiendanube.com/v1/{store_id}"

        async with httpx.AsyncClient(timeout=30.0) as client:
            if create_products:
                print("Creando 7 productos nuevos...")
                for prod in EXTRA_PRODUCTS:
                    resp = await client.post(f"{base_url}/products", headers=headers, json=prod)
                    if resp.status_code in (200, 201):
                        created = resp.json()
                        print(f"  + Creado: {(created.get('name') or {}).get('es')} (ID {created.get('id')})")
                    else:
                        print(f"  ! Error creando producto: {resp.status_code} - {resp.text}")
                    await asyncio.sleep(0.25)

            prod_resp = await client.get(f"{base_url}/products?per_page=100", headers=headers)
            prod_resp.raise_for_status()
            all_products = prod_resp.json()

            catalog = []
            for p in all_products:
                variants = p.get("variants") or []
                if variants:
                    catalog.append({
                        "product_id": p["id"],
                        "variant_id": variants[0]["id"],
                        "name": (p.get("name") or {}).get("es", "Producto"),
                    })

            created_orders = []
            if total_orders > 0:
                if len(catalog) < 2:
                    print("Se necesitan al menos 2 productos en la tienda para generar órdenes.")
                    return

                star_a = catalog[0]
                star_b = catalog[1]
                dormant_products = catalog[-2:] if len(catalog) >= 4 else []
                active_pool = [c for c in catalog if c not in dormant_products]

                print(f"\nCreando {total_orders} órdenes nuevas con {len(NEW_CUSTOMERS)} clientes...")
                for i in range(total_orders):
                    if random.random() < 0.45:
                        cust = random.choice(NEW_CUSTOMERS[:3])
                    else:
                        cust = random.choice(NEW_CUSTOMERS[3:])

                    order_products = []
                    if random.random() < 0.40:
                        order_products.append({"variant_id": star_a["variant_id"], "quantity": random.choice([1, 2])})
                        order_products.append({"variant_id": star_b["variant_id"], "quantity": 1})
                    else:
                        chosen = random.sample(active_pool, k=min(random.randint(1, 3), len(active_pool)))
                        for item in chosen:
                            order_products.append({"variant_id": item["variant_id"], "quantity": random.choice([1, 1, 2])})

                    is_paid = random.random() < 0.80
                    payment_status = "paid" if is_paid else "pending"

                    payload = {
                        "customer": {
                            "name": cust["name"],
                            "email": cust["email"],
                            "phone": cust["phone"],
                        },
                        "products": order_products,
                        "payment_status": payment_status,
                        "gateway_name": random.choice(["Transferencia Bancaria", "Mercado Pago", "Tarjeta de Crédito"]),
                        "shipping_option": random.choice(["Envío Nube - Correo Argentino", "Retiro en local"]),
                        "send_confirmation_email": False,
                    }

                    o_resp = await client.post(f"{base_url}/orders", headers=headers, json=payload)
                    if o_resp.status_code in (200, 201):
                        oid = str(o_resp.json().get("id"))
                        created_orders.append((oid, cust["email"]))
                        if (i + 1) % 10 == 0:
                            print(f"  ... {i + 1}/{total_orders} órdenes creadas")
                    else:
                        print(f"  ! Error en orden {i + 1}: {o_resp.status_code} - {o_resp.text}")

                    await asyncio.sleep(0.55)

        print("\nSincronizando datos con Supabase...")
        await sync.sync_store_data(store, db)

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        inactive_emails = {c["email"] for c in NEW_CUSTOMERS[-3:]}

        for oid, email in created_orders:
            row = (
                db.query(models.Order)
                .filter(models.Order.store_id == store_id, models.Order.tiendanube_order_id == oid)
                .first()
            )
            if not row:
                continue
            days_ago = random.randint(50, 80) if email in inactive_emails else random.randint(0, 25)
            row.created_at_tn = now - timedelta(days=days_ago, hours=random.randint(1, 20))

        db.commit()
        print("\nListo: sincronización y fechas actualizadas.")
    finally:
        db.close()


if __name__ == "__main__":
    STORE_ID = "8562335"
    # Si ya creaste las 50 órdenes y solo querés sincronizar, usá total_orders=0
    asyncio.run(run_seed(STORE_ID, total_orders=0, create_products=False))