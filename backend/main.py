import os
from pathlib import Path
from dotenv import load_dotenv
import csv
import io
from fastapi.responses import FileResponse, StreamingResponse
import httpx
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

load_dotenv()

from database import engine, Base, get_db
import models
import analytics
import sync
import webhooks

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Tiendanube Growth Assistant API")
app.include_router(webhooks.router)

CLIENT_ID = os.getenv("TIENDANUBE_CLIENT_ID")
CLIENT_SECRET = os.getenv("TIENDANUBE_CLIENT_SECRET")
USER_AGENT = os.getenv("APP_USER_AGENT", "TiendanubeGrowthApp (soporte@ejemplo.com)")
API_KEY = os.getenv("INTERNAL_API_KEY")
FRONTEND_PATH = Path(__file__).resolve().parent.parent / "frontend" / "index.html"
LANDING_PATH = FRONTEND_PATH.parent / "landing.html"


def _require_internal_auth(x_api_key: str | None = None) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="No autorizado")


@app.get("/")
def root():
    return {"status": "ok", "app": "Tiendanube Growth Assistant"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/auth/callback")
async def auth_callback(code: str, db: Session = Depends(get_db)):
    if not CLIENT_ID or not CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="Faltan credenciales de Tiendanube en .env")

    token_url = "https://www.tiendanube.com/apps/authorize/token"
    payload = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": code,
    }
    headers = {"User-Agent": USER_AGENT}

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(token_url, json=payload, headers=headers)

    if response.status_code != 200:
        raise HTTPException(
            status_code=400,
            detail="Error obteniendo token de Tiendanube",
        )

    data = response.json()
    access_token = data.get("access_token")
    store_id = str(data.get("user_id") or "")

    if not access_token or not store_id:
        raise HTTPException(status_code=400, detail="Respuesta inválida de Tiendanube")

    store = db.query(models.Store).filter(models.Store.tiendanube_store_id == store_id).first()
    if store:
        store.access_token = access_token
    else:
        store = models.Store(
            tiendanube_store_id=store_id,
            access_token=access_token,
        )
        db.add(store)

    db.commit()
    db.refresh(store)

    return {
        "message": "Aplicación instalada y vinculada correctamente",
        "store_id": store.tiendanube_store_id,
    }


@app.post("/sync/{store_id}")
async def run_sync(store_id: str, db: Session = Depends(get_db)):
    store = db.query(models.Store).filter(models.Store.tiendanube_store_id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada en la base de datos")

    try:
        result = await sync.sync_store_data(store, db)
        return {"status": "ok", **result}
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=e.response.status_code,
            detail="Error de API Tiendanube",
        )


@app.post("/insights/{store_id}/generate")
def generate_insights(store_id: str, db: Session = Depends(get_db)):
    store = db.query(models.Store).filter(models.Store.tiendanube_store_id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada en la base de datos")

    generated = analytics.generate_store_insights(store_id, db)
    return {
        "status": "ok",
        "store_id": store_id,
        "insights_generated": len(generated),
        "insights": [
            {
                "id": i.id,
                "insight_type": i.insight_type,
                "title": i.title,
                "description": i.description,
                "metric_value": i.metric_value,
            }
            for i in generated
        ],
    }


@app.get("/insights/{store_id}")
def list_insights(store_id: str, db: Session = Depends(get_db)):
    rows = (
        db.query(models.Insight)
        .filter(models.Insight.store_id == store_id)
        .order_by(models.Insight.id.desc())
        .all()
    )
    return {
        "store_id": store_id,
        "count": len(rows),
        "insights": [
            {
                "id": r.id,
                "insight_type": r.insight_type,
                "title": r.title,
                "description": r.description,
                "metric_value": r.metric_value,
                "created_at": r.created_at,
            }
            for r in rows
        ],
    }


@app.get("/app", include_in_schema=False)
def serve_frontend():
    if not FRONTEND_PATH.is_file():
        raise HTTPException(status_code=404, detail="Frontend no encontrado")
    return FileResponse(FRONTEND_PATH)


@app.get("/inicio", include_in_schema=False)
def serve_landing():
    if not LANDING_PATH.is_file():
        raise HTTPException(status_code=404, detail="Landing no encontrada")
    return FileResponse(LANDING_PATH)

@app.get("/customers/{store_id}/top")
def get_top_customers(store_id: str, db: Session = Depends(get_db)):
    customers = analytics.get_top_customers_summary(store_id, db)
    return {
        "store_id": store_id,
        "count": len(customers),
        "customers": customers,
    }


@app.get("/customers/{store_id}/export.csv")
def export_customers_csv(store_id: str, db: Session = Depends(get_db)):
    customers = analytics.get_top_customers_summary(store_id, db)

    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(["Nombre", "Telefono", "Email", "Cantidad_Compras", "Total_Gastado"])

    for c in customers:
        writer.writerow([
            c["name"],
            c["phone"],
            c["email"],
            c["orders_count"],
            f"{c['total_spent']:.2f}",
        ])

    buffer.seek(0)
    filename = f"mejores_clientes_{store_id}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

@app.get("/products/{store_id}/performance")
def get_products_performance(store_id: str, db: Session = Depends(get_db)):
    data = analytics.get_products_performance(store_id, db)
    return {"store_id": store_id, **data}


@app.get("/summary/{store_id}")
def get_month_summary(store_id: str, db: Session = Depends(get_db)):
    return {"store_id": store_id, **analytics.get_month_summary(store_id, db)}


@app.get("/customers/{store_id}/inactive")
def get_inactive_customers(store_id: str, days: int = 45, db: Session = Depends(get_db)):
    customers = analytics.get_inactive_customers(store_id, db, days=days)
    return {
        "store_id": store_id,
        "days": days,
        "count": len(customers),
        "customers": customers,
    }


@app.get("/customers/{store_id}/inactive/export.csv")
def export_inactive_customers_csv(store_id: str, days: int = 45, db: Session = Depends(get_db)):
    customers = analytics.get_inactive_customers(store_id, db, days=days)

    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(["Nombre", "Telefono", "Email", "Dias_Sin_Comprar", "Cantidad_Compras", "Total_Gastado"])

    for c in customers:
        writer.writerow([
            c["name"],
            c["phone"],
            c["email"],
            c["days_since_last_order"],
            c["orders_count"],
            f"{c['total_spent']:.2f}",
        ])

    buffer.seek(0)
    filename = f"clientes_recompra_{store_id}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )