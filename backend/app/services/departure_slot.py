"""出发时段领域服务：航次占用与候补船调度。

同一出发时段被原航次占用时，候补船只能登记为候补；原航次因禁令调整释放时段后，
候补申请可在时段仍空闲时转为占用。状态只允许通过服务动作流转。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.store import store


class DepartureSlotService(BaseModuleService):
    MODULE = "departure_slot"
    ENTITY = "出发时段"
    OPERATION_TERM = "占用时段"
    LIST_FIELDS = ["时段名称", "出发时间", "占用状态", "申请船名", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["时段名称", "出发时间", "占用状态", "申请船名"]
    STATUS_ORDER = ["占用", "候补", "已释放", "已安排", "已撤回"]
    ACTION_RULES = {
        "占用时段": "占用",
        "登记候补": "候补",
        "释放时段": "已释放",
        "候补转正": "已安排",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["voyage_id"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        if action == "候补转正":
            from app.services import pipeline  # 延迟导入避免与编排层循环依赖
            return pipeline.promote_standby(entry_id)
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        entry["占用状态"] = target
        entry["status"] = target
        entry["pending"] = target == "候补"
        return entry, f"{self.ENTITY}已{action}"
