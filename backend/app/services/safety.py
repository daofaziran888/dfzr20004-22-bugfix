"""禁限航时间窗与航线安全原因单核心规则。

所有生效判断都以“指定过航时刻”为准，而不是禁令的发布时间或当前墙钟：
- 已确认且开始时间 <= 过航时刻 <= 结束时间：生效中，构成阻断；
- 过航时刻晚于结束时间：已到期，只能作为历史回查，不再阻断；
- 过航时刻早于开始时间：未生效，即使禁令已经发布也不阻断。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

# 禁令在研判时刻所处的生命周期状态
STATE_ACTIVE = "生效中"
STATE_EXPIRED = "已到期"
STATE_UPCOMING = "未生效"

# 研判结论
DECISION_PASS = "可通行"
DECISION_BAN = "禁航"
DECISION_LIMIT = "限航"
BLOCKED_DECISIONS = {DECISION_BAN, DECISION_LIMIT}


def parse_moment(value: Any) -> datetime:
    """把字符串/日期时间统一解析为 datetime；仅日期按当天 00:00 处理。"""
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace("/", "-")
    if not text:
        raise ValueError("研判时刻不能为空")
    return datetime.fromisoformat(text.replace("T", " "))


def _is_date_only(text: str) -> bool:
    return len(str(text).strip()) == 10


def ban_start(ban: dict[str, Any]) -> datetime:
    return parse_moment(ban.get("开始时间"))


def ban_end(ban: dict[str, Any]) -> datetime:
    """结束时间边界：只填日期时视为当天 23:59:59，整日有效。"""
    raw = str(ban.get("结束时间", "")).strip()
    end = parse_moment(raw)
    if _is_date_only(raw):
        end = end + timedelta(days=1) - timedelta(seconds=1)
    return end


def is_time_range_valid(values: dict[str, Any]) -> bool:
    """结束时间早于开始时间属于异常时间范围。"""
    try:
        return ban_end(values) >= ban_start(values)
    except (ValueError, TypeError):
        return False


def is_published_ban(ban: dict[str, Any]) -> bool:
    """只有已确认且未被标记异常的禁令才具备发布依据资格。"""
    return ban.get("status") == "已确认" and not ban.get("abnormal")


def ban_state(ban: dict[str, Any], moment: datetime) -> str:
    """计算单条禁令在指定时刻的状态。"""
    start = ban_start(ban)
    end = ban_end(ban)
    if moment < start:
        return STATE_UPCOMING
    if moment > end:
        return STATE_EXPIRED
    return STATE_ACTIVE


def classify_bans(bans: list[dict[str, Any]], moment: datetime) -> dict[str, list[dict[str, Any]]]:
    """按生命周期拆分已发布禁令；草稿/撤回/异常条目不参与生效判断。"""
    buckets: dict[str, list[dict[str, Any]]] = {
        STATE_ACTIVE: [],
        STATE_EXPIRED: [],
        STATE_UPCOMING: [],
    }
    for ban in bans:
        if not is_published_ban(ban):
            continue
        buckets[ban_state(ban, moment)].append(ban)
    return buckets


def active_bans(bans: list[dict[str, Any]], moment: datetime) -> list[dict[str, Any]]:
    return classify_bans(bans, moment)[STATE_ACTIVE]


def ban_decision(ban: dict[str, Any]) -> str:
    """根据禁令文案区分禁航与限航。"""
    text = f"{ban.get('禁航河段', '')}{ban.get('禁航原因', '')}"
    return DECISION_LIMIT if "限航" in text else DECISION_BAN


def ban_reason_text(ban: dict[str, Any], state: str) -> str:
    """生成与禁令列表结束时间一致的安全原因描述。"""
    return (
        f"禁限航（{state}）：{ban.get('禁航河段', '—')}｜原因：{ban.get('禁航原因', '—')}"
        f"｜时段：{ban.get('开始时间', '—')} 至 {ban.get('结束时间', '—')}"
    )


def basis_batch(bans: list[dict[str, Any]]) -> str:
    """依据批次：同一路线当前全部已发布禁令的 id 与生效版本指纹。

    回执的风险项与通行判断都取自同一批次；任一条令新增/改版/撤回后批次即变化，
    旧回执自动失效，必须重新研判。
    """
    published = [ban for ban in bans if is_published_ban(ban)]
    published.sort(key=lambda item: int(item.get("id", 0)))
    if not published:
        return "BATCH-EMPTY"
    ids = ",".join(str(int(ban.get("id", 0))) for ban in published)
    versions = ",".join(str(ban.get("生效版本", "—")) for ban in published)
    return f"BATCH[{ids}]|{versions}"


def build_receipt(
    route: dict[str, Any],
    bans: list[dict[str, Any]],
    moment: datetime,
    *,
    voyage: dict[str, Any] | None = None,
    water_warnings: list[str] | None = None,
    weather_warnings: list[str] | None = None,
) -> dict[str, Any]:
    """构建航线安全原因单（安全回执）。

    风险项、通行判断、依据清单全部来自同一次快照，保证同次回执内部一致。
    """
    buckets = classify_bans(bans, moment)
    active = buckets[STATE_ACTIVE]

    reasons: list[str] = list(water_warnings or [])
    reasons.extend(weather_warnings or [])
    risks: list[dict[str, Any]] = []
    decisions = {DECISION_BAN: 0, DECISION_LIMIT: 0}
    for ban in active:
        decision = ban_decision(ban)
        decisions[decision] += 1
        text = ban_reason_text(ban, STATE_ACTIVE)
        reasons.append(text)
        risks.append({
            "ban_id": ban.get("id"),
            "禁航河段": ban.get("禁航河段"),
            "禁航原因": ban.get("禁航原因"),
            "开始时间": ban.get("开始时间"),
            "结束时间": ban.get("结束时间"),
            "发布时间": ban.get("发布时间"),
            "生效版本": ban.get("生效版本"),
            "研判时刻状态": STATE_ACTIVE,
            "通行判断": decision,
            "原因": text,
        })

    if decisions[DECISION_BAN]:
        decision = DECISION_BAN
    elif decisions[DECISION_LIMIT]:
        decision = DECISION_LIMIT
    else:
        decision = DECISION_PASS

    basis = [
        {
            "ban_id": ban.get("id"),
            "状态": ban.get("status"),
            "发布时间": ban.get("发布时间"),
            "开始时间": ban.get("开始时间"),
            "结束时间": ban.get("结束时间"),
            "生效版本": ban.get("生效版本"),
            "研判时刻状态": ban_state(ban, moment),
        }
        for ban in sorted(
            (ban for ban in bans if is_published_ban(ban)),
            key=lambda item: int(item.get("id", 0)),
        )
    ]

    return {
        "found": True,
        "route_id": route.get("id"),
        "route_from": route.get("起点港", "—"),
        "route_to": route.get("终点港", "—"),
        "voyage_id": voyage.get("id") if voyage else None,
        "voyage_no": voyage.get("航次编号") if voyage else None,
        "moment": moment.isoformat(sep=" "),
        "decision": decision,
        "safe_to_navigate": decision == DECISION_PASS and not reasons,
        "risk_flag": "受禁令影响" if active else "无禁限航风险",
        "reasons": reasons,
        "risks": risks,
        "active_bans": buckets[STATE_ACTIVE],
        "expired_bans": buckets[STATE_EXPIRED],
        "upcoming_bans": buckets[STATE_UPCOMING],
        "basis_batch": basis_batch(bans),
        "basis": basis,
    }
