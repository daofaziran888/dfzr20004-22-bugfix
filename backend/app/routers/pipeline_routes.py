"""跨模块编排路由：提供端到端业务视图 API。"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.schemas import ActionResult
from app.services import pipeline

router = APIRouter(prefix="/api/pipeline", tags=["跨模块编排"])


@router.get("/voyage/{voyage_id}/full-track")
def voyage_full_track(voyage_id: int):
    """航次全程跟踪：船舶→航线→航次→过闸→运单→配载→加油→泊位→卸货→货损→规费→事件。"""
    return pipeline.voyage_full_track(voyage_id)


@router.get("/vessel/{vessel_id}/panorama")
def vessel_panorama(vessel_id: int):
    """船舶运营全景：某艘船的所有关联业务。"""
    return pipeline.vessel_operation_panorama(vessel_id)


@router.get("/damage/{damage_id}/trace")
def cargo_damage_trace(damage_id: int):
    """货损追溯链：运单→航次→配载→卸货→货损。"""
    return pipeline.cargo_damage_trace(damage_id)


@router.get("/route/{route_id}/safety")
def route_safety(route_id: int, moment: str | None = Query(default=None)):
    """航线安全状态：水位监测 + 气象预警 + 禁限航（可指定过航时刻）。"""
    return pipeline.route_safety_status(route_id, moment)


@router.post("/route/{route_id}/safety-receipt")
def route_safety_receipt(
    route_id: int,
    moment: str = Query(...),
    voyage_id: int | None = Query(default=None),
):
    """按指定过航时刻出具航线安全原因单（安全回执），固化同批发布依据。"""
    return pipeline.route_safety_receipt(route_id, moment, voyage_id=voyage_id)


@router.get("/route/{route_id}/ban-history")
def ban_history(route_id: int, moment: str = Query(...)):
    """已到期禁令历史回查：到期禁令不再作为有效阻断。"""
    return pipeline.ban_history(route_id, moment)


@router.get("/voyage/{voyage_id}/departure-check")
def voyage_departure_check(voyage_id: int):
    """航次发船核验：无回执、依据过期或受禁令影响均不得发船。"""
    return pipeline.voyage_departure_check(voyage_id)


@router.post("/voyage/{voyage_id}/adjust-for-ban")
def adjust_voyage_for_ban(
    voyage_id: int,
    new_departure: str = Query(...),
    slot_name: str = Query(...),
):
    """航次因禁令改期并释放原出发时段，返回候补船去向。"""
    result = pipeline.adjust_voyage_for_ban(voyage_id, new_departure, slot_name)
    return ActionResult(
        ok=bool(result.get("found")),
        message=result.get("message", "航次已调整并释放原出发时段"),
        entry=result,
    )


@router.post("/slots/register")
def register_slot(
    slot_name: str = Query(...),
    departure_time: str = Query(...),
    applicant_ship: str = Query(...),
    voyage_id: int | None = Query(default=None),
    remark: str = Query(default=""),
):
    """登记出发时段申请：时段被占用时自动列为候补。"""
    entry = pipeline.register_slot(
        slot_name, departure_time, applicant_ship, voyage_id=voyage_id, remark=remark)
    return ActionResult(ok=True, message=f"出发时段已登记（{entry['占用状态']}）", entry=entry)


@router.get("/slots/{slot_name}/occupancy")
def slot_occupancy(slot_name: str):
    """查询出发时段占用情况与候补船能否办理。"""
    return pipeline.slot_occupancy(slot_name)


@router.get("/manifest/{manifest_id}/delivery-check")
def manifest_delivery_check(manifest_id: int):
    """运单装卸核验：运单→航次→卸货交接。"""
    return pipeline.manifest_delivery_check(manifest_id)
