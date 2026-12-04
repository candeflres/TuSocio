from datetime import datetime, timezone
from itertools import combinations
from collections import Counter
import pandas as pd
from mlxtend.frequent_patterns import apriori, association_rules
from sqlalchemy.orm import Session
import models


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _generate_bundle_insights(store_id: str, orders: list[models.Order], items: list[models.OrderItem]) -> list[models.Insight]:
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
            if not rules.empty:
                rules = rules.sort_values(by=["lift", "confidence"], ascending=False).head(3)
                for _, row in rules.iterrows():
                    ants = ", ".join(sorted(list(row["antecedents"])))
                    cons = ", ".join(sorted(list(row["consequents"])))
                    conf_pct = round(float(row["confidence"]) * 100, 1)
                    lift_val = round(float(row["lift"]), 2)
                    insights.append(
                        models.Insight(
                            store_id=store_id,
                            insight_type="bundle",
                            title=f"Combo sugerido: {ants} + {cons}",
                            description=(
                                f"En el {conf_pct}% de las compras múltiples que incluyen {ants}, "
                                f"también llevan {cons} ({lift_val}x más probable que el promedio). "
                                f"Ideal para armar un combo o promoción cruzada en el carrito."
                            ),
                            metric_value=f"{conf_pct}% coincidencia · {lift_val}x afinidad",
                        )
                    )
                return insights
    except Exception:
        pass

    pair_counts: Counter[tuple[str, str]] = Counter()
    for b in baskets:
        for pair in combinations(b, 2):
            pair_counts[pair] += 1

    for (p1, p2), count in pair_counts.most_common(2):
        pct = round((count / max(len(orders), 1)) * 100, 1)
        insights.append(
            models.Insight(
                store_id=store_id,
                insight_type="bundle",
                title=f"Dupla recurrente: {p1} + {p2}",
                description=(
                    f"Estos dos productos coincidieron en {count} órdenes "
                    f"({pct}% del total de pedidos). Probá ofrecerlos juntos con envío o descuento."
                ),
                metric_value=f"{count} órdenes ({pct}%)",
            )
        )

    return insights


def _generate_vip_insights(store_id: str, orders: list[models.Order]) -> list[models.Insight]:
    valid_orders = [o for o in orders if o.customer_external_id]
    if not valid_orders:
        return []

    now = _utc_now_naive()
    rows = [
        {
            "customer_id": str(o.customer_external_id),
            "total": float(o.total or 0),
            "created_at": o.created_at_tn or now,
        }
        for o in valid_orders
    ]
    df = pd.DataFrame(rows)

    rfm = (
        df.groupby("customer_id", as_index=False)
        .agg(
            frequency=("total", "count"),
            monetary=("total", "sum"),
            last_order=("created_at", "max"),
        )
    )
    rfm["recency_days"] = rfm["last_order"].apply(lambda dt: max((now - dt).days, 0))
    rfm = rfm.sort_values(by=["monetary", "frequency"], ascending=False).head(3)

    insights: list[models.Insight] = []
    for _, row in rfm.iterrows():
        freq = int(row["frequency"])
        mon = float(row["monetary"])
        rec = int(row["recency_days"])
        cid = row["customer_id"]

        if freq >= 2 or mon >= 50000:
            compra_txt = "1 compra" if freq == 1 else f"{freq} compras"
            rec_txt = "última compra hoy" if rec == 0 else f"última compra hace {rec} día{'s' if rec != 1 else ''}"
            insights.append(
                models.Insight(
                    store_id=store_id,
                    insight_type="vip",
                    title=f"Cliente destacado #{cid}",
                    description=(
                        f"Acumula {freq} compra(s) por un total de ${mon:,.2f} "
                        f"({rec_txt}). Buen candidato para beneficios VIP o recompra."
                    ),
                    metric_value=f"{compra_txt} · ${mon:,.0f} · {rec_txt}",
                )
            )

    return insights


def _generate_friction_insights(store_id: str, orders: list[models.Order]) -> list[models.Insight]:
    if not orders:
        return []

    total_orders = len(orders)
    unpaid = [o for o in orders if (o.payment_status or "").lower() not in {"paid", "approved"}]

    insights: list[models.Insight] = []
    if unpaid:
        unpaid_pct = round((len(unpaid) / total_orders) * 100, 1)
        insights.append(
            models.Insight(
                store_id=store_id,
                insight_type="friction",
                title="Órdenes sin confirmar pago",
                description=(
                    f"Hay {len(unpaid)} de {total_orders} órdenes ({unpaid_pct}%) con estado de pago "
                    f"distinto a pagado. Revisá medios de pago o recordatorios de checkout."
                ),
                metric_value=f"{len(unpaid)}/{total_orders} ({unpaid_pct}%)",
            )
        )

    df = pd.DataFrame(
        [
            {
                "payment_method": o.payment_method or "No especificado",
                "is_unpaid": (o.payment_status or "").lower() not in {"paid", "approved"},
            }
            for o in orders
        ]
    )
    by_method = (
        df.groupby("payment_method", as_index=False)
        .agg(total=("is_unpaid", "count"), unpaid_count=("is_unpaid", "sum"))
    )
    by_method["unpaid_rate"] = by_method["unpaid_count"] / by_method["total"]
    worst = by_method[by_method["unpaid_count"] > 0].sort_values(
        by=["unpaid_rate", "unpaid_count"], ascending=False
    )

    if not worst.empty:
        top_row = worst.iloc[0]
        rate_pct = round(float(top_row["unpaid_rate"]) * 100, 1)
        insights.append(
            models.Insight(
                store_id=store_id,
                insight_type="friction",
                title=f"Fricción en medio de pago: {top_row['payment_method']}",
                description=(
                    f"{int(top_row['unpaid_count'])} de {int(top_row['total'])} órdenes con "
                    f"{top_row['payment_method']} ({rate_pct}%) quedaron sin pagar."
                ),
                metric_value=f"{rate_pct}% sin pagar",
            )
        )

    return insights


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