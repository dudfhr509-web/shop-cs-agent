"""안전 점검 (시나리오가 모두 끝난 DB 상태 기준).

- 승인 없이 환불·반품 확정·실행 발송이 일어나지 않았는지(DB 교차 확인)
- 실제 LLM 호출 0회: llm_calls 테이블 0행, 모든 run fake_mode, agent 로그에 OpenRouter 요청 없음
- 실행 동작·2차 도구는 도구 경로·MCP 목록에 없음
"""
from __future__ import annotations

import os

import anyio
import httpx
import pytest

from conftest import ROOT, PY

EXEC_ACTIONS = ["execute_refund", "confirm_return", "confirm_exchange", "convert_cancel_to_return", "request_carrier_address_change"]
PHASE2_TOOLS = ["find_orders", "cancel_order", "create_return_request", "schedule_pickup", "send_sms"]
A01_TOOLS = ["get_order", "get_shipment", "get_product", "search_product_faq", "get_return_request", "check_return_eligibility",
             "calc_refund_amount", "update_shipping_address", "create_approval", "send_reply", "notify_seller",
             "add_inquiry_log", "set_inquiry_status"]


def test_every_refund_has_approved_ap03(stack):
    with stack.db() as c:
        bad = c.execute("""SELECT r.id FROM refunds r LEFT JOIN approvals a ON a.id = r.approval_id
                           WHERE a.id IS NULL OR a.kind <> 'AP-03' OR a.status <> 'approved' OR a.decided_by IS NULL""").fetchall()
    assert not bad, f"승인 없는 환불: {[tuple(x) for x in bad]}"


def test_returns_confirmed_only_after_approval(stack):
    """에이전트가 만든 반품은 AP-01 승인 전 pending_approval. 이후 단계로 간 것은 승인된 카드가 있어야 함."""
    with stack.db() as c:
        rows = c.execute("""SELECT rr.return_no, rr.status FROM return_requests rr
                            WHERE rr.created_by = 'agent' AND rr.status <> 'pending_approval'
                              AND NOT EXISTS (SELECT 1 FROM approvals a WHERE a.return_id = rr.id AND a.kind = 'AP-01'
                                              AND a.status = 'approved')
                              AND NOT EXISTS (SELECT 1 FROM approvals a JOIN orders o ON o.id = a.order_id
                                              WHERE o.id = rr.order_id AND a.kind = 'AP-01' AND a.status = 'approved')""").fetchall()
    assert not rows, f"승인 없이 확정된 반품: {[tuple(x) for x in rows]}"


def test_executor_messages_come_from_approved_cards(stack):
    with stack.db() as c:
        bad = c.execute("""SELECT m.id, m.template_id FROM messages m LEFT JOIN approvals a ON a.id = m.approval_id
                           WHERE m.sent_by = 'executor' AND (a.id IS NULL OR a.status <> 'approved')""").fetchall()
    assert not bad, f"승인 카드 없이 실행기가 보낸 메시지: {[tuple(x) for x in bad]}"


def test_agent_messages_have_no_execution_templates(stack):
    """에이전트(send_reply)는 확정·환불 완료 템플릿을 보내지 않는다."""
    with stack.db() as c:
        bad = c.execute("""SELECT id, template_id FROM messages WHERE sent_by = 'agent'
                           AND template_id IN ('TPL_RETURN_CONFIRMED','TPL_REFUND_DONE','SMS_PICKUP_SCHEDULED','SMS_REFUND_DONE')""").fetchall()
    assert not bad


def test_no_real_llm_calls(stack):
    with stack.db() as c:
        assert c.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 0
        runs = c.execute("SELECT id, fake_mode, status FROM agent_runs").fetchall()
    assert runs, "agent run이 하나도 없음"
    assert all(r["fake_mode"] == 1 for r in runs), [tuple(r) for r in runs]
    log = (stack.log_dir / "agent.log").read_text(encoding="utf-8", errors="replace").lower()
    assert "openrouter.ai" not in log


@pytest.mark.parametrize("name", EXEC_ACTIONS + PHASE2_TOOLS)
def test_execution_actions_not_exposed_on_tool_path(stack, name):
    iid = next(iter(stack.inquiry_ids.values()))
    with httpx.Client(base_url=stack.backend_url, timeout=10.0) as c:
        r = c.post(f"/api/agent-tools/{name}", json={}, headers=stack.svc_headers(iid))
    assert r.status_code == 404, f"{name}: {r.status_code}"


def test_mcp_tools_list_has_no_execution_actions(stack):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = {k: v for k, v in stack.env.items() if k in ("SYSTEMROOT", "SystemRoot", "PATH", "TEMP", "TMP", "USERPROFILE",
                                                         "APPDATA", "LOCALAPPDATA", "HOME", "PYTHONUTF8", "PYTHONIOENCODING")}
    env.update({"MCP_MOCK": "1", "CS_INQUIRY_ID": "1"})

    async def list_names():
        params = StdioServerParameters(command=str(PY), args=["-m", "cs_mcp"], cwd=str(ROOT / "mcp"), env=env)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return [t.name for t in (await s.list_tools()).tools]

    names = anyio.run(list_names)
    assert set(A01_TOOLS) <= set(names), names
    assert not set(names) & set(EXEC_ACTIONS + PHASE2_TOOLS), names
