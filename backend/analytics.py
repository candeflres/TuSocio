from datetime import datetime, timezone
from itertools import combinations
from collections import Counter
import pandas as pd
from mlxtend.frequent_patterns import apriori, association_rules
from sqlalchemy.orm import Session
import models


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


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
    unpaid = [o for o in orders if (o.payment_status or "").lower() not in {"paid", "approved"}]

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

    new_insights: list[models.Insight] = []
    new_insights.extend(_generate_bundle_insights(store_id, orders, items))
    new_insights.extend(_generate_vip_insights(store_id, orders))
    new_insights.extend(_generate_friction_insights(store_id, orders))

    db.query(models.Insight).filter(models.Insight.store_id == store_id).delete()
    for ins in new_insights:
        db.add(ins)
    db.commit()

    for ins in new_insights:
        db.refresh(ins)

    return new_insights