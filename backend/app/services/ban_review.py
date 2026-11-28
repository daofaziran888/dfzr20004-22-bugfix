"""禁令研判领域服务：航线安全原因单（安全回执）的登记与流转。

回执在研判时固化同批发布依据（basis_batch），风险项与通行判断同源；
后续禁令发生新增/改版/撤回导致批次变化时，旧回执不得再用于发船。
"""
from __future__ import annotations

from app.services.base import BaseModuleService


class BanReviewService(BaseModuleService):
    MODULE = "ban_review"
    ENTITY = "禁令研判单"
    OPERATION_TERM = "出具研判"
    LIST_FIELDS = ["研判编号", "研判时刻", "通行判断", "风险标记", "依据批次", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["研判编号", "研判时刻", "通行判断"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"出具研判": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["route_id", "voyage_id"]
