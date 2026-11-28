"""航次计划领域服务：关联船舶、航线，是跨模块数据流的核心枢纽。"""
from __future__ import annotations

from typing import Any

from app.services import safety
from app.services.base import BaseModuleService
from app.store import store


class VoyageService(BaseModuleService):
    MODULE = "voyage"
    ENTITY = "航次"
    OPERATION_TERM = "排定航次"
    LIST_FIELDS = ["航次编号", "计划开航", "预计到达", "承运货类", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["航次编号", "计划开航", "预计到达"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"排定航次": "已确认", "提交确认": "待确认", "撤回记录": "已撤回", "发船": "已确认"}
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["vessel_id", "route_id"]

    def get_reviews(self, voyage_id: int) -> list[dict[str, Any]]:
        """该航次的全部安全原因单（研判回执）。"""
        return [r for r in store.rows("ban_review") if r.get("voyage_id") == voyage_id]

    def latest_review(self, voyage_id: int) -> dict[str, Any] | None:
        reviews = self.get_reviews(voyage_id)
        return max(reviews, key=lambda row: int(row.get("id", 0)), default=None)

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "发船":
            return self._departure_gate(entry_id)
        return super().run_action(entry_id, action)

    def _departure_gate(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        """发船闸口：已复核受禁令影响或依据过期的航次不得凭旧回执发船。"""
        voyage = store.find(self.MODULE, entry_id)
        if voyage is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        review = self.latest_review(entry_id)
        if review is None:
            return None, "未出具航线安全原因单，禁止发船：请先按指定过航时刻完成禁令研判"
        if review.get("status") != "已确认":
            return None, f"安全原因单（{review.get('研判编号', review.get('id'))}）尚未复核确认，禁止发船"

        route_id = voyage.get("route_id")
        route_bans = [
            row for row in store.rows("season_ban") if row.get("route_id") == route_id
        ]
        current_batch = safety.basis_batch(route_bans)
        if review.get("依据批次") != current_batch:
            return (
                None,
                "禁令发布依据已更新（新禁令发布/改版/撤回），旧安全原因单失效，禁止凭旧回执发船，请重新研判",
            )
        if review.get("通行判断") in safety.BLOCKED_DECISIONS:
            return (
                None,
                f"已复核为受禁令影响（{review.get('通行判断')}：{review.get('风险标记', '')}），禁止凭旧回执发船",
            )

        voyage["发船状态"] = "已发船"
        voyage["发船依据"] = review.get("研判编号") or review.get("id")
        return voyage, f"航次已凭安全原因单 {voyage['发船依据']} 发船"

    def get_lock_bookings(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的过闸排班。"""
        return [r for r in store.rows("lock_booking") if r.get("voyage_id") == voyage_id]

    def get_cargo_manifests(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的货物运单。"""
        return [r for r in store.rows("cargo_manifest") if r.get("voyage_id") == voyage_id]

    def get_load_plans(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的配载方案。"""
        return [r for r in store.rows("load_plan") if r.get("voyage_id") == voyage_id]

    def get_fuel_supplies(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的燃油补给。"""
        return [r for r in store.rows("fuel_supply") if r.get("voyage_id") == voyage_id]

    def get_port_berths(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的港口泊位。"""
        return [r for r in store.rows("port_berth") if r.get("voyage_id") == voyage_id]

    def get_discharges(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的卸货记录。"""
        return [r for r in store.rows("discharge") if r.get("voyage_id") == voyage_id]

    def get_incident_logs(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的航行事件。"""
        return [r for r in store.rows("incident_log") if r.get("voyage_id") == voyage_id]

    def get_ais_tracks(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的航迹。"""
        return [r for r in store.rows("ais_track") if r.get("voyage_id") == voyage_id]

    def get_toll_fees(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的规费。"""
        return [r for r in store.rows("toll_fee") if r.get("voyage_id") == voyage_id]

    def get_cargo_damages(self, voyage_id: int) -> list[dict[str, Any]]:
        """获取该航次的货损记录。"""
        return [r for r in store.rows("cargo_damage") if r.get("voyage_id") == voyage_id]
