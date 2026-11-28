"""跨模块业务编排：航次全程跟踪链、船舶运营全景等跨模块数据流。

每个流水线从多个模块聚合数据，提供端到端业务视图：
- 航次全程跟踪：船舶→航线→航次→过闸→运单→配载→加油→泊位→卸货→货损→规费→事件
- 船舶运营全景：某艘船的所有关联业务（船员、航次、维保、加油、规费）
- 货损追溯链：运单→航次→配载→卸货→货损
- 水位/气象联动：航线→水位→气象→航次
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services import safety
from app.services.ban_review import BanReviewService
from app.services.departure_slot import DepartureSlotService
from app.store import store


def _rows_by_field(module: str, field: str, value: Any) -> list[dict[str, Any]]:
    """通用辅助：按指定字段值筛选模块记录。"""
    return [
        row for row in store.rows(module)
        if row.get(field) == value or str(row.get(field, "")) == str(value)
    ]


def _find_one(module: str, entry_id: int) -> dict[str, Any] | None:
    return store.find(module, entry_id)


# ── 航次全程跟踪链 ───────────────────────────────────────────────────

def voyage_full_track(voyage_id: int) -> dict[str, Any]:
    """航次全程跟踪：从船舶、航线到卸货的完整链路。

    关联模块：vessel → route → voyage → lock_booking → cargo_manifest
    → load_plan → fuel_supply → port_berth → discharge → cargo_damage
    → toll_fee → incident_log → ais_track
    """
    voyage = _find_one("voyage", voyage_id)
    if not voyage:
        return {"found": False, "voyage_id": voyage_id, "chain": []}

    vessel_id = voyage.get("vessel_id")
    route_id = voyage.get("route_id")

    vessel = _find_one("vessel", vessel_id) if vessel_id else None
    route = _find_one("route", route_id) if route_id else None
    lock_bookings = _rows_by_field("lock_booking", "voyage_id", voyage_id)
    manifests = _rows_by_field("cargo_manifest", "voyage_id", voyage_id)
    load_plans = _rows_by_field("load_plan", "voyage_id", voyage_id)
    fuel_supplies = _rows_by_field("fuel_supply", "voyage_id", voyage_id)
    port_berths = _rows_by_field("port_berth", "voyage_id", voyage_id)
    discharges = _rows_by_field("discharge", "voyage_id", voyage_id)

    # 货损关联运单
    cargo_damages = []
    for m in manifests:
        cargo_damages.extend(_rows_by_field("cargo_damage", "cargo_manifest_id", m.get("id")))

    toll_fees = _rows_by_field("toll_fee", "voyage_id", voyage_id)
    incident_logs = _rows_by_field("incident_log", "voyage_id", voyage_id)
    ais_tracks = _rows_by_field("ais_track", "voyage_id", voyage_id)

    # 水位和气象关联航线
    water_gauges = _rows_by_field("water_gauge", "route_id", route_id) if route_id else []
    weather_alerts = _rows_by_field("weather_alert", "route_id", route_id) if route_id else []
    season_bans = _rows_by_field("season_ban", "route_id", route_id) if route_id else []

    chain = []
    if vessel:
        chain.append({"step": "船舶登记", "module": "vessel", "data": vessel})
    if route:
        chain.append({"step": "航线编排", "module": "route", "data": route})
    chain.append({"step": "航次计划", "module": "voyage", "data": voyage})
    for item in lock_bookings:
        chain.append({"step": "过闸排班", "module": "lock_booking", "data": item})
    for item in manifests:
        chain.append({"step": "货物运单", "module": "cargo_manifest", "data": item})
    for item in load_plans:
        chain.append({"step": "配载方案", "module": "load_plan", "data": item})
    for item in fuel_supplies:
        chain.append({"step": "燃油补给", "module": "fuel_supply", "data": item})
    for item in port_berths:
        chain.append({"step": "港口泊位", "module": "port_berth", "data": item})
    for item in discharges:
        chain.append({"step": "卸货交接", "module": "discharge", "data": item})
    for item in cargo_damages:
        chain.append({"step": "货损记录", "module": "cargo_damage", "data": item})
    for item in toll_fees:
        chain.append({"step": "规费结算", "module": "toll_fee", "data": item})
    for item in incident_logs:
        chain.append({"step": "航行事件", "module": "incident_log", "data": item})
    for item in ais_tracks:
        chain.append({"step": "航迹追踪", "module": "ais_track", "data": item})
    for item in water_gauges:
        chain.append({"step": "水位监测", "module": "water_gauge", "data": item})
    for item in weather_alerts:
        chain.append({"step": "气象预警", "module": "weather_alert", "data": item})
    for item in season_bans:
        chain.append({"step": "禁限航管理", "module": "season_ban", "data": item})

    return {
        "found": True,
        "voyage_id": voyage_id,
        "vessel_id": vessel_id,
        "route_id": route_id,
        "summary": {
            "vessel_name": vessel.get("船名", "—") if vessel else "—",
            "route_from": route.get("起点港", "—") if route else "—",
            "route_to": route.get("终点港", "—") if route else "—",
            "voyage_no": voyage.get("航次编号", "—"),
            "step_count": len(chain),
        },
        "chain": chain,
    }


# ── 船舶运营全景 ─────────────────────────────────────────────────────

def vessel_operation_panorama(vessel_id: int) -> dict[str, Any]:
    """某艘船的所有关联业务：船员、航次、维保、加油、规费。"""
    vessel = _find_one("vessel", vessel_id)
    if not vessel:
        return {"found": False, "vessel_id": vessel_id}

    crew = _rows_by_field("crew", "vessel_id", vessel_id)
    voyages = _rows_by_field("voyage", "vessel_id", vessel_id)
    maintenances = _rows_by_field("maintenance", "vessel_id", vessel_id)
    fuel_supplies = _rows_by_field("fuel_supply", "vessel_id", vessel_id)
    toll_fees = _rows_by_field("toll_fee", "vessel_id", vessel_id)
    port_berths = _rows_by_field("port_berth", "vessel_id", vessel_id)

    return {
        "found": True,
        "vessel_id": vessel_id,
        "vessel_name": vessel.get("船名", "—"),
        "vessel_type": vessel.get("船舶类型", "—"),
        "crew": [{"id": c.get("id"), "name": c.get("船员姓名"), "role": c.get("在船职务")} for c in crew],
        "voyages": [{"id": v.get("id"), "no": v.get("航次编号"), "status": v.get("status")} for v in voyages],
        "maintenance": [{"id": m.get("id"), "item": m.get("维保项目"), "due": m.get("下次到期")} for m in maintenances],
        "fuel_supplies": [{"id": f.get("id"), "grade": f.get("油品标号"), "port": f.get("补给港口")} for f in fuel_supplies],
        "toll_fees": [{"id": t.get("id"), "type": t.get("费用类型"), "amount": t.get("应缴金额")} for t in toll_fees],
        "port_berths": [{"id": p.get("id"), "berth_no": p.get("泊位编号")} for p in port_berths],
    }


# ── 货损追溯链 ───────────────────────────────────────────────────────

def cargo_damage_trace(damage_id: int) -> dict[str, Any]:
    """从货损记录出发，追溯：运单→航次→配载→卸货。"""
    damage = _find_one("cargo_damage", damage_id)
    if not damage:
        return {"found": False, "damage_id": damage_id}

    manifest_id = damage.get("cargo_manifest_id")
    voyage_id = damage.get("voyage_id")

    manifest = _find_one("cargo_manifest", manifest_id) if manifest_id else None
    voyage = _find_one("voyage", voyage_id) if voyage_id else None
    load_plans = _rows_by_field("load_plan", "voyage_id", voyage_id) if voyage_id else []
    discharges = _rows_by_field("discharge", "voyage_id", voyage_id) if voyage_id else []

    return {
        "found": True,
        "damage_id": damage_id,
        "goods_name": damage.get("货损品名", "—"),
        "damage_level": damage.get("损毁程度", "—"),
        "manifest": {"id": manifest.get("id"), "goods": manifest.get("货物品名")} if manifest else None,
        "voyage": {"id": voyage.get("id"), "no": voyage.get("航次编号")} if voyage else None,
        "load_plans": [{"id": lp.get("id"), "order": lp.get("装载顺序")} for lp in load_plans],
        "discharges": [{"id": d.get("id"), "port": d.get("卸货港口"), "weight": d.get("实卸重量")} for d in discharges],
    }


# ── 航线水位气象联动 ─────────────────────────────────────────────────

def _water_warnings(route_id: int) -> list[str]:
    return [
        f"水位超警戒: {w.get('监测站点')}"
        for w in _rows_by_field("water_gauge", "route_id", route_id)
        if w.get("当前水位") == "超警戒"
    ]


def _weather_warnings(route_id: int) -> list[str]:
    return [
        f"气象预警: {a.get('预警类型')}-{a.get('预警等级')}"
        for a in _rows_by_field("weather_alert", "route_id", route_id)
        if a.get("status") == "已确认"
    ]


def route_safety_status(route_id: int, moment_text: str | None = None) -> dict[str, Any]:
    """航线安全状态：水位监测 + 气象预警 + 禁限航（按指定过航时刻研判）。

    禁令是否阻断只看过航时刻是否落在开始/结束时间窗内：已到期的已确认禁令
    归入历史，不影响 safe_to_navigate；已发布但未到开始时间的禁令同样不阻断。
    """
    route = _find_one("route", route_id)
    if not route:
        return {"found": False, "route_id": route_id}

    try:
        moment = safety.parse_moment(moment_text) if moment_text else datetime.now()
    except ValueError as exc:
        return {"found": False, "route_id": route_id, "error": str(exc)}

    water_gauges = _rows_by_field("water_gauge", "route_id", route_id)
    weather_alerts = _rows_by_field("weather_alert", "route_id", route_id)
    season_bans = _rows_by_field("season_ban", "route_id", route_id)

    receipt = safety.build_receipt(
        route,
        season_bans,
        moment,
        water_warnings=_water_warnings(route_id),
        weather_warnings=_weather_warnings(route_id),
    )

    return {
        "found": True,
        "route_id": route_id,
        "route_from": route.get("起点港", "—"),
        "route_to": route.get("终点港", "—"),
        "moment": receipt["moment"],
        "safe_to_navigate": receipt["safe_to_navigate"],
        "decision": receipt["decision"],
        "risk_flag": receipt["risk_flag"],
        "water_gauges": water_gauges,
        "weather_alerts": weather_alerts,
        "season_bans": season_bans,
        "active_bans": receipt["active_bans"],
        "expired_bans": receipt["expired_bans"],
        "upcoming_bans": receipt["upcoming_bans"],
        "basis_batch": receipt["basis_batch"],
        "warnings": receipt["reasons"],
    }


# ── 航线安全原因单（禁令研判回执） ───────────────────────────────────

def _next_serial(module: str, prefix: str) -> str:
    rows = store.rows(module)
    return f"{prefix}{max((int(r.get('id', 0)) for r in rows), default=0) + 1:04d}"


def route_safety_receipt(
    route_id: int,
    moment_text: str,
    *,
    voyage_id: int | None = None,
) -> dict[str, Any]:
    """按指定过航时刻出具并固化航线安全原因单（安全回执）。

    风险项与通行判断取自同批发布依据快照，作为后续发船核验的唯一有效凭证。
    """
    route = _find_one("route", route_id)
    if not route:
        return {"found": False, "route_id": route_id, "error": "航线不存在或已归档"}
    voyage = _find_one("voyage", voyage_id) if voyage_id else None
    if voyage_id and not voyage:
        return {"found": False, "voyage_id": voyage_id, "error": "航次不存在或已归档"}

    try:
        moment = safety.parse_moment(moment_text)
    except ValueError as exc:
        return {"found": False, "error": str(exc)}

    season_bans = _rows_by_field("season_ban", "route_id", route_id)
    receipt = safety.build_receipt(
        route,
        season_bans,
        moment,
        voyage=voyage,
        water_warnings=_water_warnings(route_id),
        weather_warnings=_weather_warnings(route_id),
    )

    review = BanReviewService().create_entry({
        "研判编号": _next_serial("ban_review", "REV-"),
        "研判时刻": receipt["moment"],
        "通行判断": receipt["decision"],
        "风险标记": receipt["risk_flag"],
        "依据批次": receipt["basis_batch"],
        "route_id": route_id,
        "voyage_id": voyage_id,
        "负责人": voyage.get("负责人") if voyage else route.get("负责人", "—"),
    })[0]
    review["status"] = "已确认"
    review["pending"] = False
    # 同批发布依据快照：风险与通行判断必须对应同一批禁令
    review["snapshot"] = receipt

    receipt["review_id"] = review["id"]
    receipt["研判编号"] = review["研判编号"]
    return receipt


def ban_history(route_id: int, moment_text: str) -> dict[str, Any]:
    """查指定时刻之前已到期的禁令历史，已到期禁令不再作为有效阻断返回。"""
    route = _find_one("route", route_id)
    if not route:
        return {"found": False, "route_id": route_id}
    try:
        moment = safety.parse_moment(moment_text)
    except ValueError as exc:
        return {"found": False, "error": str(exc)}

    bans = _rows_by_field("season_ban", "route_id", route_id)
    buckets = safety.classify_bans(bans, moment)
    return {
        "found": True,
        "route_id": route_id,
        "moment": moment.isoformat(sep=" "),
        "expired_bans": buckets[safety.STATE_EXPIRED],
        "active_bans": buckets[safety.STATE_ACTIVE],
        "upcoming_bans": buckets[safety.STATE_UPCOMING],
        "all_published_bans": [b for b in bans if safety.is_published_ban(b)],
    }


# ── 航次发船核验 ─────────────────────────────────────────────────────

def voyage_departure_check(voyage_id: int) -> dict[str, Any]:
    """航次发船前核验：安全原因单是否存在、是否同批依据、是否受禁令影响。"""
    from app.services.voyage import VoyageService

    voyage = _find_one("voyage", voyage_id)
    if not voyage:
        return {"found": False, "voyage_id": voyage_id, "allowed": False,
                "message": f"航次 {voyage_id} 不存在或已归档"}

    review = VoyageService().latest_review(voyage_id)
    route_bans = _rows_by_field("season_ban", "route_id", voyage.get("route_id"))
    current_batch = safety.basis_batch(route_bans)

    problems: list[str] = []
    if review is None:
        problems.append("未出具航线安全原因单")
    elif review.get("status") != "已确认":
        problems.append("安全原因单尚未复核确认")
    else:
        if review.get("依据批次") != current_batch:
            problems.append("禁令发布依据已更新，旧安全原因单失效，需重新研判")
        if review.get("通行判断") in safety.BLOCKED_DECISIONS:
            problems.append(f"已复核为受禁令影响（{review.get('通行判断')}），不得发船")

    return {
        "found": True,
        "voyage_id": voyage_id,
        "voyage_no": voyage.get("航次编号"),
        "allowed": not problems,
        "message": "允许发船" if not problems else "；".join(problems),
        "latest_review": review,
        "current_basis_batch": current_batch,
        "batch_fresh": bool(review) and review.get("依据批次") == current_batch,
    }


# ── 航次调整与出发时段占用 ───────────────────────────────────────────

def slots_of(slot_name: str | None = None) -> list[dict[str, Any]]:
    rows = store.rows("departure_slot")
    if slot_name:
        rows = [r for r in rows if r.get("时段名称") == slot_name]
    return rows


def slot_occupancy(slot_name: str) -> dict[str, Any]:
    """交代指定出发时段是否仍被占用、候补船能否办理。"""
    rows = slots_of(slot_name)
    if not rows:
        return {"found": False, "slot_name": slot_name,
                "message": f"出发时段 {slot_name} 不存在"}
    occupied = [r for r in rows if r.get("占用状态") in ("占用", "已安排")]
    waiting = [r for r in rows if r.get("占用状态") == "候补"]
    return {
        "found": True,
        "slot_name": slot_name,
        "occupied": bool(occupied),
        "occupants": occupied,
        "waiting_count": len(waiting),
        "waiting": waiting,
        "standby_can_apply": not occupied,
        "message": "时段仍被占用，候补船暂不能办理" if occupied else "时段已空闲，候补船可办理转正",
    }


def register_slot(
    slot_name: str,
    departure_time: str,
    applicant_ship: str,
    *,
    voyage_id: int | None = None,
    remark: str = "",
) -> dict[str, Any]:
    """登记出发时段：已有占用则自动列为候补，否则直接占用。"""
    occupancy = slot_occupancy(slot_name)
    state = "候补" if occupancy.get("occupied") else "占用"
    entry = DepartureSlotService().create_entry({
        "时段名称": slot_name,
        "出发时间": departure_time,
        "占用状态": state,
        "申请船名": applicant_ship,
        "voyage_id": voyage_id,
        "备注说明": remark or ("两船争用同一时段，自动候补" if state == "候补" else ""),
    })[0]
    entry["status"] = state
    entry["pending"] = state == "候补"
    return entry


def adjust_voyage_for_ban(voyage_id: int, new_departure: str, slot_name: str) -> dict[str, Any]:
    """受禁令影响的原航次调整计划：改期并释放原出发时段，交代候补船去向。"""
    voyage = _find_one("voyage", voyage_id)
    if not voyage:
        return {"found": False, "voyage_id": voyage_id, "message": "航次不存在或已归档"}

    old_departure = voyage.get("计划开航")
    voyage["计划开航"] = new_departure
    voyage["调整说明"] = (
        f"因禁限航影响调整：计划开航 {old_departure} → {new_departure}，原时段 {slot_name} 释放"
    )

    released: list[dict[str, Any]] = []
    waiting: list[dict[str, Any]] = []
    for row in slots_of(slot_name):
        if row.get("voyage_id") == voyage_id and row.get("占用状态") == "占用":
            row["占用状态"] = "已释放"
            row["status"] = "已释放"
            row["pending"] = False
            row["备注说明"] = (row.get("备注说明") or "") + "；原航次因禁令改期，时段释放"
            released.append(row)
        elif row.get("占用状态") == "候补":
            waiting.append(row)

    return {
        "found": True,
        "voyage_id": voyage_id,
        "voyage_no": voyage.get("航次编号"),
        "old_departure": old_departure,
        "new_departure": new_departure,
        "released_slots": released,
        "slot_name": slot_name,
        "waiting": waiting,
        "occupancy": slot_occupancy(slot_name),
    }


def promote_standby(slot_id: int) -> tuple[dict[str, Any] | None, str]:
    """候补转正：仅在时段已无占用时允许，避免两艘船同时占用同一出发时段。"""
    slot = _find_one("departure_slot", slot_id)
    if slot is None:
        return None, f"出发时段 {slot_id} 不存在或已归档"
    if slot.get("占用状态") != "候补":
        return None, f"当前状态为{slot.get('占用状态')}，仅候补记录可办理转正"

    occupancy = slot_occupancy(slot["时段名称"])
    if occupancy.get("occupied"):
        return None, f"时段 {slot['时段名称']} 仍被占用，候补船暂不能办理"

    slot["占用状态"] = "已安排"
    slot["status"] = "已安排"
    slot["pending"] = False
    slot["备注说明"] = (slot.get("备注说明") or "") + "；原航次释放时段，候补转正"
    return slot, f"候补船 {slot.get('申请船名')} 已安排进入时段 {slot['时段名称']}"


# ── 运单卸货交接核验 ─────────────────────────────────────────────────

def manifest_delivery_check(manifest_id: int) -> dict[str, Any]:
    """运单装卸核验：运单→航次→卸货交接。"""
    manifest = _find_one("cargo_manifest", manifest_id)
    if not manifest:
        return {"found": False, "manifest_id": manifest_id}

    voyage_id = manifest.get("voyage_id")
    voyage = _find_one("voyage", voyage_id) if voyage_id else None
    discharges = _rows_by_field("discharge", "cargo_manifest_id", manifest_id)
    load_plans = _rows_by_field("load_plan", "cargo_manifest_id", manifest_id)

    total_discharged = sum(
        float(d.get("实卸重量", 0)) if isinstance(d.get("实卸重量"), (int, float)) else 0
        for d in discharges
    )
    shipped = float(manifest.get("托运重量", 0)) if isinstance(manifest.get("托运重量"), (int, float)) else 0

    return {
        "found": True,
        "manifest_id": manifest_id,
        "goods": manifest.get("货物品名", "—"),
        "shipped_weight": shipped,
        "total_discharged": total_discharged,
        "weight_match": abs(total_discharged - shipped) < 0.01 if shipped > 0 else True,
        "voyage": {"id": voyage.get("id"), "no": voyage.get("航次编号")} if voyage else None,
        "load_plans": load_plans,
        "discharges": discharges,
    }