"""Deterministic, read-only owner finance snapshot and recommendation compiler."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers

ZERO = Decimal("0")
PROVIDERS = ("deepseek", "openai", "anthropic", "gemini")


def _decimal(value) -> Decimal:
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else ZERO
    except (InvalidOperation, TypeError, ValueError):
        return ZERO


def _time(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _read(settings: Settings, table: str, select: str, *, limit: int = 1000, extra: dict | None = None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Finance data source is not configured.")
    params = {"select": select, "limit": str(limit)}
    if extra:
        params.update(extra)
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}",
            headers=service_role_headers(settings.supabase_service_role_key),
            params=params,
            timeout=8.0,
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("invalid_finance_rows")
        return rows
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=503, detail="A canonical finance source is unavailable.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="A canonical finance source could not be read.") from exc


def collect_owner_finance_snapshot(settings: Settings, *, now: datetime | None = None) -> dict:
    """Aggregate only approved financial columns; never return customer-level records."""
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    day_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = current.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    week_start = current - timedelta(days=7)

    spend = _read(
        settings, "studio_spend_reservations",
        "provider,amount_usd,actual_cost_usd,status,created_at",
        extra={"order": "created_at.desc"},
    )
    budgets = _read(
        settings, "studio_provider_budgets",
        "provider,daily_limit_usd,monthly_limit_usd,enabled,updated_at",
        extra={"order": "provider.asc"},
    )
    controls = _read(
        settings, "studio_financial_controls",
        "paid_generation_enabled,provider_enabled,updated_at",
        limit=1,
        extra={"id": "eq.true"},
    )
    credit_ledger = _read(
        settings, "credit_ledger",
        "entry_type,amount_credits,created_at",
        extra={"order": "created_at.desc"},
    )
    lots = _read(
        settings, "credit_lots",
        "lot_type,remaining_credits,reserved_credits,expires_at,created_at",
        extra={
            "or": f"(expires_at.is.null,expires_at.gt.{current.isoformat()})",
            "remaining_credits": "gt.0",
            "order": "created_at.asc",
        },
    )
    usage = _read(
        settings, "ai_usage",
        "provider,total_tokens,created_at",
        extra={"created_at": f"gte.{week_start.isoformat()}", "order": "created_at.desc"},
    )

    source_rows = (
        ("provider_spend_reservations", spend),
        ("provider_budgets", budgets),
        ("financial_controls", controls),
        ("credit_lots", lots),
        ("credit_ledger", credit_ledger),
        ("ai_usage", usage),
    )
    missing = [name for name, rows in source_rows if rows is None]
    if controls is not None and not controls:
        missing.append("financial_controls_row")
    truncated_sources = [name for name, rows in source_rows if rows is not None and len(rows) >= 1000]
    if missing:
        return {
            "status": "not_ready",
            "read_only": True,
            "as_of": current.isoformat(),
            "period": {"from": week_start.isoformat(), "to": current.isoformat()},
            "currency": "USD",
            "completeness": "unavailable",
            "freshness": "unknown",
            "value_kind": "measured",
            "confidence": 0.0,
            "missing_sources": missing,
            "provider_balances": {"status": "unverified", "items": []},
            "revenue": {"status": "not_connected"},
            "subscriptions": {"status": "not_connected"},
            "recommendations": [{
                "severity": "blocker",
                "title": "Финансовая схема ещё не готова",
                "detail": "Не все канонические источники учёта доступны. Бухгалтер не будет подменять отсутствующие данные нулями или оценками.",
            }],
        }

    budgets_by_provider = {str(row.get("provider")): row for row in budgets}
    provider_names = sorted(set(PROVIDERS) | {
        str(row.get("provider")) for row in spend + budgets if row.get("provider")
    })[:20]
    if not budgets_by_provider:
        recommendations_seed = [{
            "severity": "warning",
            "title": "Лимиты провайдеров не настроены",
            "detail": "В канонической таблице нет бюджетов провайдеров. Не считать это нулевым расходом или разрешением на генерацию.",
        }]
    else:
        recommendations_seed = []
    if truncated_sources:
        recommendations_seed.append({
            "severity": "warning",
            "title": "Достигнут предел выборки журнала",
            "detail": "Источники " + ", ".join(truncated_sources) + " вернули максимальные 1000 строк. Итоги по ним частичные; требуется серверная агрегирующая функция с пагинацией.",
        })
    provider_items = []
    total_today = ZERO
    total_month = ZERO
    total_open = ZERO
    total_stale_holds = 0
    total_tokens = 0
    stale_cutoff = current - timedelta(minutes=15)
    recommendations = list(recommendations_seed)

    for provider in provider_names:
        daily = monthly = weekly = held = ZERO
        uncertain_count = 0
        stale_count = 0
        stale_uncertain_count = 0
        for row in spend:
            if row.get("provider") != provider:
                continue
            status = row.get("status")
            created = _time(row.get("created_at"))
            if status in {"reserved", "uncertain"}:
                held += _decimal(row.get("amount_usd"))
                if status == "uncertain":
                    uncertain_count += 1
                if created and created <= stale_cutoff:
                    stale_count += 1
                    if status == "uncertain":
                        stale_uncertain_count += 1
                continue
            if status != "settled":
                continue
            actual = row.get("actual_cost_usd")
            if actual is None:
                continue
            amount = _decimal(actual)
            if created and created >= week_start:
                weekly += amount
            if created and created >= day_start:
                daily += amount
            if created and created >= month_start:
                monthly += amount

        budget = budgets_by_provider.get(provider)
        daily_limit = _decimal(budget.get("daily_limit_usd")) if budget else ZERO
        monthly_limit = _decimal(budget.get("monthly_limit_usd")) if budget else ZERO
        daily_ratio = (daily / daily_limit) if daily_limit > 0 else None
        monthly_ratio = (monthly / monthly_limit) if monthly_limit > 0 else None
        avg_daily = weekly / Decimal("7")
        runway = ((daily_limit - daily) / avg_daily) if avg_daily > 0 and daily_limit > daily else ZERO if avg_daily > 0 else None

        total_today += daily
        total_month += monthly
        total_open += held
        total_stale_holds += stale_count
        item = {
            "provider": provider,
            "enabled": bool(budget and budget.get("enabled") is True),
            "actual_spend_today_usd": str(daily.quantize(Decimal("0.000001"))),
            "actual_spend_month_usd": str(monthly.quantize(Decimal("0.000001"))),
            "open_reservations_usd": str(held.quantize(Decimal("0.000001"))),
            "daily_budget_usd": str(daily_limit) if budget else None,
            "monthly_budget_usd": str(monthly_limit) if budget else None,
            "daily_budget_utilization": float(daily_ratio) if daily_ratio is not None else None,
            "monthly_budget_utilization": float(monthly_ratio) if monthly_ratio is not None else None,
            "average_daily_spend_7d_usd": str(avg_daily.quantize(Decimal("0.000001"))),
            "estimated_days_to_daily_budget": float(runway) if runway is not None else None,
            "uncertain_reservations": uncertain_count,
            "stale_reservations_over_15m": stale_count,
            "stale_uncertain_reservations": stale_uncertain_count,
            "provider_balance": "unverified",
        }
        provider_items.append(item)
        if not budget:
            recommendations.append({
                "severity": "warning",
                "title": f"{provider}: бюджет не задан",
                "detail": "Расходы учитываются, но лимит не настроен. Не считать отсутствие лимита разрешением на увеличение расходов.",
            })
        for ratio, label in ((daily_ratio, "дневного"), (monthly_ratio, "месячного")):
            if ratio is not None and ratio >= Decimal("0.80"):
                if ratio >= Decimal("1.00"):
                    severity = "critical"
                    state = "бюджет превышен"
                elif ratio >= Decimal("0.90"):
                    severity = "critical"
                    state = "критический порог"
                else:
                    severity = "warning"
                    state = "порог внимания"
                recommendations.append({
                    "severity": severity,
                    "title": f"{provider}: {state} — {int(ratio * 100)}% {label} бюджета",
                    "detail": "Проверьте нагрузку и лимит. При достижении 100% предложить остановку/ограничение только через отдельное подтверждение владельца; бухгалтер сам настройки не меняет.",
                })
        if stale_count:
            recommendations.append({
                "severity": "critical" if stale_uncertain_count else "warning",
                "title": f"{provider}: резервы старше 15 минут",
                "detail": f"Найдено {stale_count} устаревших открытых резервов; из них неопределённых: {stale_uncertain_count}. Проверьте статус у провайдера и завершите сверку вручную.",
            })
        if uncertain_count:
            recommendations.append({
                "severity": "warning",
                "title": f"{provider}: неопределённые списания",
                "detail": f"Есть {uncertain_count} операций с неопределённым итогом. Нужна ручная сверка.",
            })

    for row in usage:
        try:
            total_tokens += max(0, int(row.get("total_tokens") or 0))
        except (TypeError, ValueError):
            pass

    credit_flows_7d: dict[str, int] = {}
    credit_flows_month: dict[str, int] = {}
    for row in credit_ledger:
        entry_type = str(row.get("entry_type") or "unknown")[:40]
        created = _time(row.get("created_at"))
        amount = abs(int(_decimal(row.get("amount_credits"))))
        if created and created >= week_start:
            credit_flows_7d[entry_type] = credit_flows_7d.get(entry_type, 0) + amount
        if created and created >= month_start:
            credit_flows_month[entry_type] = credit_flows_month.get(entry_type, 0) + amount

    remaining = sum(max(0, int(_decimal(row.get("remaining_credits")))) for row in lots)
    reserved = sum(max(0, int(_decimal(row.get("reserved_credits")))) for row in lots)
    available = max(0, remaining - reserved)

    controls_row = controls[0] if controls else {}
    provider_switches = controls_row.get("provider_enabled") if isinstance(controls_row.get("provider_enabled"), dict) else {}
    if controls_row.get("paid_generation_enabled") is True:
        recommendations.append({
            "severity": "critical",
            "title": "Платная генерация включена",
            "detail": "Проверьте глобальный переключатель и все provider switches. Бухгалтер не меняет настройки автоматически.",
        })
    if any(value is True for value in provider_switches.values()) and controls_row.get("paid_generation_enabled") is not True:
        recommendations.append({
            "severity": "warning",
            "title": "Провайдерские переключатели расходятся с общим запретом",
            "detail": "Проверьте согласованность глобального и provider-level состояния перед запуском генераций.",
        })

    recommendations.append({
        "severity": "info",
        "title": "Остатки у AI-провайдеров не подтверждены автоматически",
        "detail": "Журнал расходов не является балансом аккаунта провайдера. Нужен официальный API или ручная запись владельца с датой проверки.",
    })
    recommendations.append({
        "severity": "info",
        "title": "Доходы и подписки пока не подключены к каноническому реестру",
        "detail": "Бухгалтер показывает расходы и кредитные обязательства отдельно. Выручка, комиссии и налоги не выводятся из этих данных.",
    })

    return {
        "status": "available",
        "read_only": True,
        "as_of": current.isoformat(),
        "period": {"from": week_start.isoformat(), "to": current.isoformat()},
        "currency": "USD",
        "completeness": "partial",
        "freshness": "fetched_now",
        "value_kind": "measured",
        "confidence": 0.75 if truncated_sources else 0.9,
        "truncated_sources": truncated_sources,
        "totals": {
            "actual_spend_today_usd": str(total_today.quantize(Decimal("0.000001"))),
            "actual_spend_month_usd": str(total_month.quantize(Decimal("0.000001"))),
            "open_provider_reservations_usd": str(total_open.quantize(Decimal("0.000001"))),
            "stale_provider_reservations_over_15m": total_stale_holds,
            "credit_liability_credits": remaining,
            "reserved_credits": reserved,
            "available_credits": available,
            "ai_tokens_7d": total_tokens,
        },
        "credit_flows_7d": credit_flows_7d,
        "credit_flows_month": credit_flows_month,
        "providers": provider_items,
        "provider_balances": {"status": "unverified", "items": []},
        "revenue": {"status": "not_connected"},
        "subscriptions": {"status": "not_connected"},
        "financial_controls": {
            "paid_generation_enabled": controls_row.get("paid_generation_enabled"),
            "provider_enabled": provider_switches,
            "updated_at": controls_row.get("updated_at"),
        },
        "recommendations": recommendations,
        "limitations": [
            "Таблицы ограничены последними 1000 строками; при достижении лимита отчёт должен быть помечен как частичный.",
            "Платёжная выручка, возвраты платёжного шлюза, налоги, тарифы и реальные остатки провайдеров пока не представлены в этих источниках.",
            "Кредитная задолженность — обязательства в кредитах, не денежный баланс и не выручка.",
            "Потоки кредитов отражают внутренние кредиты студии; возвраты кредитов не являются возвратами денежных платежей.",
            "Возвраты денежных платежей, комиссии и налоги не подключены к платёжному провайдеру и не могут быть рассчитаны по внутреннему credit ledger.",
        ],
    }
