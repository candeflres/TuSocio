import asyncio
import os
from dotenv import load_dotenv
import httpx
from database import SessionLocal
import models

load_dotenv()

STORE_ID = os.getenv("TIENDANUBE_STORE_ID", "8562335")
WEBHOOK_URL = os.getenv("TIENDANUBE_WEBHOOK_URL", "")
USER_AGENT = os.getenv("APP_USER_AGENT", "TiendanubeGrowthApp (soporte@ejemplo.com)")
BASE_API_URL = "https://api.tiendanube.com/v1"


async def main():
    if not WEBHOOK_URL:
        raise ValueError("Falta la variable TIENDANUBE_WEBHOOK_URL en el archivo .env")

    db = SessionLocal()
    try:
        store = (
            db.query(models.Store)
            .filter(models.Store.tiendanube_store_id == STORE_ID)
            .first()
        )
        if not store:
            print("Tienda no encontrada en stores")
            return

        headers = {
            "Authentication": f"bearer {store.access_token}",
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            for event in ["order/created", "order/updated"]:
                resp = await client.post(
                    f"{BASE_API_URL}/{STORE_ID}/webhooks",
                    headers=headers,
                    json={"url": WEBHOOK_URL, "event": event},
                )
                print(event, "->", resp.status_code)
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())