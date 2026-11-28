"""禁限航管理领域服务：关联航段，负责发布校验与按时刻的生效判断。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services import safety
from app.services.base import BaseModuleService
from app.store import store


class SeasonBanService(BaseModuleService):
    MODULE = "season_ban"
    ENTITY = "禁限航令"
    OPERATION_TERM = "发布禁令"
    LIST_FIELDS = ["禁航河段", "禁航原因", "开始时间", "结束时间", "发布时间", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["禁航河段", "禁航原因", "开始时间", "结束时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发布禁令": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["route_id"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        # 发布禁令时结束时间早于开始时间属于异常，拒绝使其生效；
        # 记录保留草稿状态与原始时间范围，详情仍可回查。
        if action == "发布禁令" and not safety.is_time_range_valid(entry):
            entry["abnormal"] = True
            return (
                None,
                "发布禁令被拒绝：结束时间早于开始时间，时间范围异常，原时间范围仍可在详情中回查",
            )

        target = self.ACTION_RULES[action]
        if action == "发布禁令":
            entry["发布时间"] = datetime.now().isoformat(sep=" ", timespec="seconds")
        entry["status"] = target
        entry["pending"] = target != self.STATUS_ORDER[-1]
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    # ── 按指定过航时刻查询 ───────────────────────────────────────────

    def bans_of_route(self, route_id: int) -> list[dict[str, Any]]:
        return [row for row in store.rows(self.MODULE) if row.get("route_id") == route_id]

    def history_bans(self, route_id: int, moment: datetime) -> list[dict[str, Any]]:
        """已到期禁令：仍可查历史，但不再构成有效阻断。"""
        return safety.classify_bans(self.bans_of_route(route_id), moment)[safety.STATE_EXPIRED]

    def active_bans(self, route_id: int, moment: datetime) -> list[dict[str, Any]]:
        """过航时刻实际生效的禁令。"""
        return safety.active_bans(self.bans_of_route(route_id), moment)
