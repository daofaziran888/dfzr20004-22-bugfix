"""禁限航生效判断、航线安全原因单、发船闸口与出发时段调度的端到端测试。

覆盖需求：
1. 已到期的已确认禁令按历史回查，不再显示为有效阻断；
2. 过航时刻晚于到期且早于下一条禁令开始时，下一条虽已发布也不阻断；
3. 同次回执的风险与通行判断对应同批发布依据，批次变化后旧回执不得发船；
4. 结束早于开始的禁令发布被拒绝，详情仍可回查原时间范围；
5. 新禁令发布时间晚于研判、开始时间提前到过航之前时的冲突处理；
6. 两艘船争用一个出发时段：原航次调整结果与候补船去向。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services import pipeline, safety
from app.store import store

client = TestClient(app)


def _create(module: str, fields: dict) -> int:
    resp = client.post(f"/api/{module}", json={"values": fields})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"], data.get("message")
    return data["entry"]["id"]


def _action(module: str, entry_id: int, action: str) -> dict:
    resp = client.post(f"/api/{module}/{entry_id}/actions", json={"action": action})
    assert resp.status_code == 200
    return resp.json()


def _new_route() -> int:
    return _create("route", {
        "起点港": "测试上游港", "终点港": "测试下游港", "航程公里": "420公里",
    })


def _publish_ban(route_id: int, start: str, end: str, reason: str = "航道施工",
                 reach: str = "测试受限航段") -> dict:
    ban_id = _create("season_ban", {
        "禁航河段": reach, "禁航原因": reason,
        "开始时间": start, "结束时间": end, "route_id": route_id,
    })
    result = _action("season_ban", ban_id, "发布禁令")
    return result


# ── 场景 1：3 月 2 日禁令到期前后与后续禁令刚生效三个时刻 ─────────────

def test_three_moments_around_expiry_and_next_ban():
    route_id = _new_route()
    ban1 = _publish_ban(route_id, "2026-03-01", "2026-03-02", reason="枯水限航", reach="浅滩航段")
    ban2 = _publish_ban(route_id, "2026-03-05", "2026-03-07", reason="沉船打捞", reach="大桥航段")

    # 时刻一：3 月 1 日，旧禁令生效中 → 限航（文案含“限航”）
    r1 = client.get(f"/api/pipeline/route/{route_id}/safety", params={"moment": "2026-03-01T10:00"}).json()
    assert r1["decision"] == safety.DECISION_LIMIT
    assert len(r1["active_bans"]) == 1
    assert r1["active_bans"][0]["id"] == ban1["entry"]["id"]
    assert r1["safe_to_navigate"] is False
    assert any("浅滩航段" in w and "2026-03-01" in w and "2026-03-02" in w for w in r1["warnings"])

    # 时刻二：3 月 3 日，旧禁令已到期、下一条尚未开始 → 可通行
    r2 = client.get(f"/api/pipeline/route/{route_id}/safety", params={"moment": "2026-03-03T10:00"}).json()
    assert r2["decision"] == safety.DECISION_PASS
    assert r2["safe_to_navigate"] is True
    assert r2["active_bans"] == []
    # 已到期禁令仍可查历史
    assert [b["id"] for b in r2["expired_bans"]] == [ban1["entry"]["id"]]
    # 下一条已发布但未生效，不能显示禁航
    assert [b["id"] for b in r2["upcoming_bans"]] == [ban2["entry"]["id"]]
    assert all("禁限航" not in w for w in r2["warnings"])

    # 历史接口：到期禁令可回查，但不作为有效阻断
    history = client.get(f"/api/pipeline/route/{route_id}/ban-history",
                         params={"moment": "2026-03-03T10:00"}).json()
    assert history["found"]
    assert [b["id"] for b in history["expired_bans"]] == [ban1["entry"]["id"]]
    assert history["active_bans"] == []

    # 时刻三：3 月 5 日 09:00，后续禁令刚生效 → 禁航，旧禁令仍在历史里
    r3 = client.get(f"/api/pipeline/route/{route_id}/safety", params={"moment": "2026-03-05T09:00"}).json()
    assert r3["decision"] == safety.DECISION_BAN
    assert [b["id"] for b in r3["active_bans"]] == [ban2["entry"]["id"]]
    assert [b["id"] for b in r3["expired_bans"]] == [ban1["entry"]["id"]]


def test_expired_seed_ban_not_treated_as_active():
    """种子数据里 7-9 月的已确认汛期禁令，在 11 月研判时只能算历史。"""
    status = pipeline.route_safety_status(1, "2026-11-28T10:00")
    assert status["found"]
    assert status["active_bans"] == []
    assert len(status["expired_bans"]) == 1
    assert status["expired_bans"][0]["id"] == 1
    # 通行结果里不得再出现该禁令的原因
    assert all("禁限航" not in w for w in status["warnings"])


# ── 场景 2：结束时间早于开始时间的倒置发布必须被拒绝 ─────────────────

def test_inverted_time_range_publish_rejected_but_detail_kept():
    route_id = _new_route()
    ban_id = _create("season_ban", {
        "禁航河段": "倒置航段", "禁航原因": "误填时间",
        "开始时间": "2026-03-10", "结束时间": "2026-03-08", "route_id": route_id,
    })

    result = _action("season_ban", ban_id, "发布禁令")
    assert result["ok"] is False
    assert "结束时间早于开始时间" in result["message"]

    detail = client.get(f"/api/season_ban/{ban_id}").json()
    # 未生效：仍是草稿，但原时间范围完整保留可回查，并标记异常
    assert detail["status"] == "草稿"
    assert detail["abnormal"] is True
    assert detail["开始时间"] == "2026-03-10"
    assert detail["结束时间"] == "2026-03-08"
    # 被拒绝的发布不得盖发布时间
    assert not detail.get("发布时间")

    # 异常禁令不具备发布依据资格，任何时刻都不阻断
    status = pipeline.route_safety_status(route_id, "2026-03-09T12:00")
    assert status["decision"] == safety.DECISION_PASS
    assert status["active_bans"] == []
    assert status["basis_batch"] == "BATCH-EMPTY"


# ── 场景 3：安全原因单、批次失效与发船闸口 ───────────────────────────

def _new_voyage(route_id: int, departure: str) -> int:
    vessel_id = _create("vessel", {
        "船名": f"闸口测试船{route_id}", "船舶类型": "散货船", "载重吨位": "2000吨",
    })
    return _create("voyage", {
        "航次编号": f"GATE-{route_id}", "计划开航": departure, "预计到达": "2026-03-12",
        "vessel_id": vessel_id, "route_id": route_id,
    })


def test_receipt_batch_freshness_and_departure_gate():
    route_id = _new_route()
    voyage_id = _new_voyage(route_id, "2026-03-04T08:00")

    # 无回执直接发船 → 拒绝
    no_review = client.get(f"/api/pipeline/voyage/{voyage_id}/departure-check").json()
    assert no_review["allowed"] is False
    assert "安全原因单" in no_review["message"]
    assert _action("voyage", voyage_id, "发船")["ok"] is False

    # 按指定过航时刻研判，当时无生效禁令 → 可通行，回执固化批次
    receipt = client.post(
        f"/api/pipeline/route/{route_id}/safety-receipt",
        params={"moment": "2026-03-03T08:00", "voyage_id": voyage_id},
    ).json()
    assert receipt["decision"] == safety.DECISION_PASS
    assert receipt["risk_flag"] == "无禁限航风险"
    assert receipt["risks"] == []
    review_id = receipt["review_id"]
    first_batch = receipt["basis_batch"]

    # 同次回执内部一致：风险项与依据清单来自同一批
    review = client.get(f"/api/ban_review/{review_id}").json()
    assert review["依据批次"] == first_batch
    assert review["snapshot"]["decision"] == receipt["decision"]
    assert review["snapshot"]["basis_batch"] == first_batch

    # 调度员随后发布新禁令：发布时间晚于研判，开始时间提前到该船通过之前
    new_ban = _publish_ban(
        route_id, "2026-03-03T20:00", "2026-03-06T20:00",
        reason="应急管制", reach="提前生效航段",
    )
    assert new_ban["entry"]["发布时间"] > "2026-03-03T08:00"

    # 批次已变化：旧回执失效，禁止凭旧回执发船
    check = client.get(f"/api/pipeline/voyage/{voyage_id}/departure-check").json()
    assert check["allowed"] is False
    assert check["batch_fresh"] is False
    assert "重新研判" in check["message"]
    blocked = _action("voyage", voyage_id, "发船")
    assert blocked["ok"] is False
    assert "旧安全原因单失效" in blocked["message"]

    # 重新按过航时刻研判 → 命中提前生效的新禁令，复核为受禁令影响
    receipt2 = client.post(
        f"/api/pipeline/route/{route_id}/safety-receipt",
        params={"moment": "2026-03-04T08:00", "voyage_id": voyage_id},
    ).json()
    assert receipt2["decision"] == safety.DECISION_BAN
    assert receipt2["risk_flag"] == "受禁令影响"
    assert len(receipt2["risks"]) == 1
    assert receipt2["risks"][0]["ban_id"] == new_ban["entry"]["id"]
    assert receipt2["basis_batch"] != first_batch

    # 已复核受禁令影响，仍不能凭（新的）回执发船
    check2 = client.get(f"/api/pipeline/voyage/{voyage_id}/departure-check").json()
    assert check2["allowed"] is False
    assert "受禁令影响" in check2["message"]
    blocked2 = _action("voyage", voyage_id, "发船")
    assert blocked2["ok"] is False
    assert "受禁令影响" in blocked2["message"]


def test_departure_allowed_only_with_fresh_clear_receipt():
    """改期到禁令结束后重新研判为可通行，才能发船。"""
    route_id = _new_route()
    voyage_id = _new_voyage(route_id, "2026-03-04T08:00")
    _publish_ban(route_id, "2026-03-03T20:00", "2026-03-06T20:00", reason="应急管制")

    # 改期到 3 月 8 日（禁令已结束）
    adjusted = client.post(
        f"/api/pipeline/voyage/{voyage_id}/adjust-for-ban",
        params={"new_departure": "2026-03-08T08:00", "slot_name": "SLOT-G"},
    ).json()
    assert adjusted["ok"]

    receipt = client.post(
        f"/api/pipeline/route/{route_id}/safety-receipt",
        params={"moment": "2026-03-08T08:00", "voyage_id": voyage_id},
    ).json()
    assert receipt["decision"] == safety.DECISION_PASS
    assert receipt["expired_bans"]  # 禁令已到期，仅在历史中

    check = client.get(f"/api/pipeline/voyage/{voyage_id}/departure-check").json()
    assert check["allowed"] is True
    departed = _action("voyage", voyage_id, "发船")
    assert departed["ok"] is True
    assert departed["entry"]["发船状态"] == "已发船"


# ── 场景 4：两艘船争用一个出发时段，原航次调整与候补去向 ─────────────

def test_slot_contention_adjustment_and_standby_promotion():
    route_id = _new_route()
    voyage_id = _new_voyage(route_id, "2026-03-04T08:00")

    # 原航次占用时段；候补船不走受限航段，申请同一出发时段
    primary = client.post("/api/pipeline/slots/register", params={
        "slot_name": "SLOT-X", "departure_time": "2026-03-04T08:00",
        "applicant_ship": "原航次船舶", "voyage_id": voyage_id,
    }).json()
    assert primary["entry"]["占用状态"] == "占用"

    standby = client.post("/api/pipeline/slots/register", params={
        "slot_name": "SLOT-X", "departure_time": "2026-03-04T08:00",
        "applicant_ship": "候补船舶",
    }).json()
    assert standby["entry"]["占用状态"] == "候补"
    standby_id = standby["entry"]["id"]

    occupancy = client.get("/api/pipeline/slots/SLOT-X/occupancy").json()
    assert occupancy["occupied"] is True
    assert occupancy["standby_can_apply"] is False
    assert occupancy["waiting_count"] == 1

    # 时段未释放时候补转正被拒绝
    rejected = _action("departure_slot", standby_id, "候补转正")
    assert rejected["ok"] is False
    assert "仍被占用" in rejected["message"]

    # 原航次受禁令影响调整，释放时段
    adjust = client.post(
        f"/api/pipeline/voyage/{voyage_id}/adjust-for-ban",
        params={"new_departure": "2026-03-09T08:00", "slot_name": "SLOT-X"},
    ).json()
    assert adjust["ok"]
    assert adjust["entry"]["voyage_no"] == f"GATE-{route_id}"
    assert adjust["entry"]["new_departure"] == "2026-03-09T08:00"
    assert adjust["entry"]["released_slots"][0]["占用状态"] == "已释放"
    # 候补船去向在调整结果中交代
    assert [w["id"] for w in adjust["entry"]["waiting"]] == [standby_id]

    after = client.get("/api/pipeline/slots/SLOT-X/occupancy").json()
    assert after["occupied"] is False
    assert after["standby_can_apply"] is True

    # 候补船办理转正成功
    promoted = _action("departure_slot", standby_id, "候补转正")
    assert promoted["ok"] is True
    assert promoted["entry"]["占用状态"] == "已安排"
    final = client.get("/api/pipeline/slots/SLOT-X/occupancy").json()
    assert final["occupied"] is True
    assert final["occupants"][0]["申请船名"] == "候补船舶"


# ── 场景 5：已确认禁令在列表中的结束时间与安全原因单一致 ─────────────

def test_reason_text_end_time_matches_ban_list():
    route_id = _new_route()
    published = _publish_ban(route_id, "2026-04-01T00:00", "2026-04-02T12:00", reason="船闸检修")
    ban_id = published["entry"]["id"]

    status = pipeline.route_safety_status(route_id, "2026-04-01T09:00")
    reason = status["warnings"][0]
    ban = store.find("season_ban", ban_id)
    assert ban["开始时间"] in reason and ban["结束时间"] in reason
    assert status["active_bans"][0]["结束时间"] == ban["结束时间"]

    # 带时分秒的结束时间边界：12:00 仍生效，12:00:01 已到期
    assert pipeline.route_safety_status(route_id, "2026-04-02T12:00")["active_bans"]
    assert pipeline.route_safety_status(route_id, "2026-04-02T12:00:01")["active_bans"] == []
