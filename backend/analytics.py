from datetime import datetime, timezone
from itertools import combinations
from collections import Counter
import pandas as pd
from mlxtend.frequent_patterns import apriori, association_rules
from sqlalchemy.orm import Session
import models
from datetime import datetime, timedelta, timezone

def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Estados de pago: "approved" se toma como pagado igual que "paid".
PAID_STATUSES = {"paid", "approved"}
PENDING_STATUSES = {"pending"}


def _payment_status(order: models.Order) -> str:
    return (order.payment_status or "").strip().lower()


def is_paid(order: models.Order) -> bool:
    return _payment_status(order) in PAID_STATUSES


def is_pending(order: models.Order) -> bool:
    return _payment_status(order) in PENDING_STATUSES


def _generate_bundle_insights(
    store_id: str, orders: list[models.Order], items: list[models.OrderItem]
) -> list[models.Insight]:
    if not items:
        return []

    order_baskets: dict[int, set[str]] = {}
    for item in items:
        order_baskets.setdefault(item.order_id, set()).add(item.product_name)

    baskets = [sorted(list(prods)) for prods in order_baskets.values() if len(prods) >= 2]
    if not baskets:
        return []

    all_products = sorted({p for b in baskets for p in b})
    encoded_rows = [{prod: (prod in b) for prod in all_products} for b in baskets]
    df_basket = pd.DataFrame(encoded_rows).astype(bool)

    insights: list[models.Insight] = []

    try:
        freq_items = apriori(df_basket, min_support=0.25, use_colnames=True)
        if not freq_items.empty:
            rules = association_rules(freq_items, metric="lift", min_threshold=1.0)
            simple_rules = rules[
                (rules["antecedents"].apply(len) == 1)
                & (rules["consequents"].apply(len) == 1)
            ]
            target_rules = simple_rules if not simple_rules.empty else rules
            target_rules = target_rules.sort_values(
                by=["confidence", "lift"], ascending=False
            ).head(3)

            seen_pairs: set[frozenset[str]] = set()
            for _, row in target_rules.iterrows():
                ants = ", ".join(sorted(list(row["antecedents"])))
                cons = ", ".join(sorted(list(row["consequents"])))
                pair_key = frozenset([ants, cons])
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                conf_pct = round(float(row["confidence"]) * 100)
                insights.append(
                    models.Insight(
                        store_id=store_id,
                        insight_type="bundle",
                        title=f"Armá un combo: {ants} + {cons}",
                        description=(
                            f"En el {conf_pct}% de las compras con varios productos que llevan {ants}, "
                            f"también eligen {cons}. Qué podés hacer hoy: ofrecelos juntos como pack "
                            f"o sugerí {cons} por mensaje cuando te consulten por {ants}."
                        ),
                        metric_value=f"Se llevan juntos en el {conf_pct}% de estos pedidos",
                    )
                )
            if insights:
                return insights
    except Exception:
        pass

    pair_counts: Counter[tuple[str, str]] = Counter()
    for b in baskets:
        for pair in combinations(b, 2):
            pair_counts[pair] += 1

    for (p1, p2), count in pair_counts.most_common(2):
        insights.append(
            models.Insight(
                store_id=store_id,
                insight_type="bundle",
                title=f"Armá un combo: {p1} + {p2}",
                description=(
                    f"Estos dos productos ya salieron juntos en {count} pedido(s). "
                    f"Qué podés hacer hoy: armá un pack promocional simple para tus redes "
                    f"o recomendalos juntos para aumentar el ticket de cada compra."
                ),
                metric_value=f"Comprados juntos {count} vez/veces",
            )
        )

    return insights


def _generate_vip_insights(store_id: str, orders: list[models.Order]) -> list[models.Insight]:
    valid_orders = [
        o for o in orders if o.customer_external_id or o.customer_email or o.customer_name
    ]
    if not valid_orders:
        return []

    rows = [
        {
            "customer_key": str(o.customer_external_id or o.customer_email or o.customer_name),
            "total": float(o.total or 0),
        }
        for o in valid_orders
    ]
    df = pd.DataFrame(rows)
    grouped = (
        df.groupby("customer_key", as_index=False)
        .agg(compras=("total", "count"), gastado=("total", "sum"))
        .sort_values(by=["gastado", "compras"], ascending=False)
    )

    recurrentes = grouped[grouped["compras"] >= 2]
    total_clientes = len(grouped)
    top_n = min(5, total_clientes)
    top_clientes = grouped.head(top_n)
    gasto_top = float(top_clientes["gastado"].sum())
    gasto_total = float(grouped["gastado"].sum())
    share_pct = round((gasto_top / gasto_total) * 100) if gasto_total > 0 else 0

    return [
        models.Insight(
            store_id=store_id,
            insight_type="vip",
            title=f"Tus {top_n} mejores clientes concentran el {share_pct}% de tus ventas",
            description=(
                f"Tenés {total_clientes} cliente(s) registrados y {len(recurrentes)} ya volvieron a comprarte. "
                f"Qué podés hacer hoy: descargá el CSV de clientes más abajo y escribíles con un beneficio "
                f"especial o aviso de novedades para que vuelvan a comprar."
            ),
            metric_value=f"Top {top_n} clientes · ${gasto_top:,.0f} acumulados",
        )
    ]


def _generate_friction_insights(store_id: str, orders: list[models.Order]) -> list[models.Insight]:
    if not orders:
        return []

    total_orders = len(orders)
    unpaid = [o for o in orders if is_pending(o)]

    insights: list[models.Insight] = []
    if unpaid:
        unpaid_pct = round((len(unpaid) / total_orders) * 100)
        insights.append(
            models.Insight(
                store_id=store_id,
                insight_type="friction",
                title=f"Tenés {len(unpaid)} pedido(s) esperando confirmación de pago",
                description=(
                    f"Representan el {unpaid_pct}% de tus pedidos y todavía figuran sin pagar. "
                    f"Qué podés hacer hoy: mandá un mensaje amable por WhatsApp o correo para saber "
                    f"si tuvieron algún problema al pagar y ayudarlos a cerrar el pedido."
                ),
                metric_value=f"{len(unpaid)} de {total_orders} pedidos sin pagar",
            )
        )

    return insights


def get_top_customers_summary(store_id: str, db: Session) -> list[dict]:
    orders = db.query(models.Order).filter(models.Order.store_id == store_id).all()
    if not orders:
        return []

    customers: dict[str, dict] = {}
    for o in orders:
        key = str(o.customer_external_id or o.customer_email or o.customer_name or o.id)
        entry = customers.setdefault(
            key,
            {
                "customer_id": key,
                "name": o.customer_name or "Cliente sin nombre",
                "email": o.customer_email or "",
                "phone": o.customer_phone or "",
                "orders_count": 0,
                "total_spent": 0.0,
                "last_order_at": o.created_at_tn,
            },
        )
        if o.customer_name:
            entry["name"] = o.customer_name
        if o.customer_email:
            entry["email"] = o.customer_email
        if o.customer_phone:
            entry["phone"] = o.customer_phone

        entry["orders_count"] += 1
        entry["total_spent"] += float(o.total or 0)
        if o.created_at_tn and (
            not entry["last_order_at"] or o.created_at_tn > entry["last_order_at"]
        ):
            entry["last_order_at"] = o.created_at_tn

    return sorted(
        customers.values(),
        key=lambda c: (c["total_spent"], c["orders_count"]),
        reverse=True,
    )


def generate_store_insights(store_id: str, db: Session) -> list[models.Insight]:
    orders = db.query(models.Order).filter(models.Order.store_id == store_id).all()
    order_ids = [o.id for o in orders]
    items = (
        db.query(models.OrderItem)
        .filter(models.OrderItem.order_id.in_(order_ids))
        .all()
        if order_ids
        else []
    )

    products = db.query(models.Product).filter(models.Product.store_id == store_id).all()

    new_insights: list[models.Insight] = []
    new_insights.extend(_generate_product_insights(store_id, products, orders, items))
    new_insights.extend(_generate_bundle_insights(store_id, orders, items))
    new_insights.extend(_generate_vip_insights(store_id, orders))
    new_insights.extend(_generate_inactive_customer_insights(store_id, db, days=45))
    new_insights.extend(_generate_friction_insights(store_id, orders))

    db.query(models.Insight).filter(models.Insight.store_id == store_id).delete()
    for ins in new_insights:
        db.add(ins)
    db.commit()

    for ins in new_insights:
        db.refresh(ins)

    return new_insights

def _generate_product_insights(
    store_id: str,
    products: list[models.Product],
    orders: list[models.Order],
    items: list[models.OrderItem],
) -> list[models.Insight]:
    """Detecta producto estrella y productos sin movimiento reciente."""
    insights: list[models.Insight] = []
    if not products and not items:
        return insights

    now = _utc_now_naive()
    cutoff_30d = now - timedelta(days=30)
    order_dates = {o.id: o.created_at_tn for o in orders}

    sold_total: Counter[str] = Counter()
    sold_recent: Counter[str] = Counter()
    revenue_by_prod: Counter[str] = Counter()
    name_by_prod: dict[str, str] = {}

    for it in items:
        pid = str(it.tiendanube_product_id)
        qty = int(it.quantity or 1)
        rev = float(it.unit_price or 0) * qty
        sold_total[pid] += qty
        revenue_by_prod[pid] += rev
        name_by_prod[pid] = it.product_name

        odt = order_dates.get(it.order_id)
        if odt and odt >= cutoff_30d:
            sold_recent[pid] += qty

    if sold_total:
        top_pid, top_qty = sold_total.most_common(1)[0]
        top_name = name_by_prod.get(top_pid, "Producto destacado")
        top_rev = revenue_by_prod[top_pid]
        insights.append(
            models.Insight(
                store_id=store_id,
                insight_type="product_star",
                title=f"Tu producto estrella: {top_name}",
                description=(
                    f"Vendiste {top_qty} unidad(es) y sumó ${top_rev:,.0f}. "
                    f"1) Ponelo arriba de todo en tu tienda y en tu primera historia para atraer tráfico. "
                    f"2) Armá un combo con un producto sin rotación para mover stock sin bajarle el precio."
                ),
                metric_value=f"{top_qty} vendidos · ${top_rev:,.0f}",
            )
        )

    dormidos = [
        p for p in products if sold_recent[str(p.tiendanube_product_id)] == 0
    ]
    if dormidos:
        ejemplos = ", ".join(p.name for p in dormidos[:2])
        extra = f" y {len(dormidos) - 2} más" if len(dormidos) > 2 else ""
        insights.append(
            models.Insight(
                store_id=store_id,
                insight_type="product_dormant",
                title=f"Tenés {len(dormidos)} producto(s) sin ventas en los últimos 30 días",
                description=(
                    f"Por ejemplo: {ejemplos}{extra}. Qué podés hacer hoy: armá una promo relámpago "
                    f"o sumalos en combo junto a tu producto estrella para mover ese stock."
                ),
                metric_value=f"{len(dormidos)} productos para reactivar",
            )
        )

    return insights


def _generate_inactive_customer_insights(
    store_id: str, db: Session, days: int = 45
) -> list[models.Insight]:
    """Avisa cuando hay compradores anteriores que hace tiempo no vuelven."""
    inactive = get_inactive_customers(store_id, db, days=days)
    if not inactive:
        return []

    return [
        models.Insight(
            store_id=store_id,
            insight_type="recompra",
            title=f"{len(inactive)} cliente(s) llevan más de {days} días sin volver",
            description=(
                f"Son personas que ya compraron en tu tienda y conocen tu marca. "
                f"Qué podés hacer hoy: bajá el CSV de recompra más abajo y mandales un cupón "
                f"o novedad por WhatsApp para invitarlos a volver."
            ),
            metric_value=f"{len(inactive)} clientes listos para contactar",
        )
    ]

def get_products_performance(store_id: str, db: Session) -> dict:
    """Devuelve productos estrella y productos dormidos con su imagen."""
    products = db.query(models.Product).filter(models.Product.store_id == store_id).all()
    orders = db.query(models.Order).filter(models.Order.store_id == store_id).all()
    order_ids = [o.id for o in orders]
    items = (
        db.query(models.OrderItem)
        .filter(models.OrderItem.order_id.in_(order_ids))
        .all()
        if order_ids
        else []
    )

    now = _utc_now_naive()
    cutoff_30d = now - timedelta(days=30)
    order_dates = {o.id: o.created_at_tn for o in orders}

    prod_catalog = {str(p.tiendanube_product_id): p for p in products}
    stats: dict[str, dict] = {}

    for p in products:
        pid = str(p.tiendanube_product_id)
        stats[pid] = {
            "product_id": pid,
            "name": p.name,
            "price": float(p.price or 0),
            "image_url": p.image_url or "",
            "units_sold": 0,
            "units_last_30d": 0,
            "revenue": 0.0,
        }

    for it in items:
        pid = str(it.tiendanube_product_id)
        if pid not in stats:
            cat = prod_catalog.get(pid)
            stats[pid] = {
                "product_id": pid,
                "name": it.product_name,
                "price": float(it.unit_price or 0),
                "image_url": (cat.image_url if cat else "") or "",
                "units_sold": 0,
                "units_last_30d": 0,
                "revenue": 0.0,
            }
        qty = int(it.quantity or 1)
        stats[pid]["units_sold"] += qty
        stats[pid]["revenue"] += float(it.unit_price or 0) * qty

        odt = order_dates.get(it.order_id)
        if odt and odt >= cutoff_30d:
            stats[pid]["units_last_30d"] += qty

    all_stats = list(stats.values())
    stars = sorted(
        [s for s in all_stats if s["units_sold"] > 0],
        key=lambda x: (x["units_sold"], x["revenue"]),
        reverse=True,
    )[:4]

    dormant = sorted(
        [s for s in all_stats if s["units_last_30d"] == 0],
        key=lambda x: x["units_sold"],
    )[:6]

    return {"stars": stars, "dormant": dormant}


# Las fechas se guardan en UTC; el mes se corta con la hora de Argentina.
AR_OFFSET = timedelta(hours=-3)


def get_month_summary(store_id: str, db: Session) -> dict:
    """Ventas pagas del mes, los mismos días del mes pasado, lo más vendido
    y las ventas de cada uno de los últimos 30 días."""
    now = _utc_now_naive()
    ar_now = now + AR_OFFSET
    ar_month = ar_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    ar_previous = (ar_month - timedelta(days=1)).replace(day=1)

    month_start = ar_month - AR_OFFSET
    previous_start = ar_previous - AR_OFFSET
    previous_end = min(previous_start + (now - month_start), month_start)
    first_day = ar_now.date() - timedelta(days=29)
    chart_start = datetime.combine(first_day, datetime.min.time()) - AR_OFFSET

    orders = (
        db.query(models.Order)
        .filter(
            models.Order.store_id == store_id,
            models.Order.created_at_tn >= min(previous_start, chart_start),
        )
        .all()
    )
    paid = [o for o in orders if is_paid(o)]
    current = [o for o in paid if o.created_at_tn >= month_start]
    previous = [o for o in paid if previous_start <= o.created_at_tn < previous_end]

    daily = {first_day + timedelta(days=i): 0.0 for i in range(30)}
    for o in paid:
        day = (o.created_at_tn + AR_OFFSET).date()
        if day in daily:
            daily[day] += float(o.total or 0)

    order_ids = [o.id for o in current]
    items = (
        db.query(models.OrderItem)
        .filter(models.OrderItem.order_id.in_(order_ids))
        .all()
        if order_ids
        else []
    )
    units: Counter[str] = Counter()
    names: dict[str, str] = {}
    for it in items:
        pid = str(it.tiendanube_product_id)
        units[pid] += int(it.quantity or 1)
        names[pid] = it.product_name

    return {
        "month": ar_month.month,
        "previous_month": ar_previous.month,
        "month_sales": sum(float(o.total or 0) for o in current),
        "previous_month_sales": sum(float(o.total or 0) for o in previous),
        "top_products": [
            {"name": names[pid], "units_sold": qty}
            for pid, qty in units.most_common(3)
        ],
        "daily_sales": [
            {"date": day.isoformat(), "total": total} for day, total in daily.items()
        ],
    }


def get_inactive_customers(store_id: str, db: Session, days: int = 45) -> list[dict]:
    """Filtra compradores cuya última compra fue hace más de `days` días."""
    now = _utc_now_naive()
    all_customers = get_top_customers_summary(store_id, db)
    inactive: list[dict] = []

    for c in all_customers:
        last_dt = c.get("last_order_at")
        if not last_dt:
            continue
        days_since = max((now - last_dt).days, 0)
        if days_since >= days:
            inactive.append({**c, "days_since_last_order": days_since})

    return sorted(inactive, key=lambda x: x["days_since_last_order"], reverse=True)