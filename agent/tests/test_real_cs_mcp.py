"""LLM_FAKE=1 + 실제 cs_mcp(`python -m cs_mcp`, cwd mcp/, MCP_MOCK=1)로 SC-01~05 (1차-범위 5-3).

스텁이 아니라 mcp-dev의 서버를 McpServerSpec() 기본값 그대로 띄운다. 목 데이터는 시드 값과 같다(D-024).
"""
from __future__ import annotations

import asyncio

import pytest

from conftest import EXPECTED_LLM_CALLS, EXPECTED_ORDER, SCENARIOS, FakeBackend, make_context
from cs_agent.loop import run_inquiry
from cs_agent.mcp_session import McpServerSpec, McpSession

TOOLS_1ST = {"get_order", "get_shipment", "get_product", "search_product_faq", "get_return_request",
             "check_return_eligibility", "calc_refund_amount", "update_shipping_address", "create_approval",
             "send_reply", "notify_seller", "add_inquiry_log", "set_inquiry_status"}


def real_spec() -> McpServerSpec:
    return McpServerSpec(extra_env={"MCP_MOCK": "1"})


def _run_sc(settings, sc: str, run_id: int = 50):
    d = SCENARIOS[sc]
    inquiry_id = 200 + int(sc[-1])
    backend = FakeBackend({inquiry_id: make_context(inquiry_id, d["body"], d["customer"], d["order_no"])})
    out = asyncio.run(run_inquiry(run_id, inquiry_id, settings=settings, backend=backend, mcp_spec=real_spec()))
    return out, backend


def _args(out, name):
    return next(c for c in out.tool_calls if c.name == name).arguments


def _result(out, name):
    return next(c for c in out.tool_calls if c.name == name).result


def test_tools_list_is_first_phase_13():
    async def go():
        async with McpSession(real_spec(), 1, 1) as s:
            return s.tool_names, s.openai_tools
    names, tools = asyncio.run(go())
    assert set(names) == TOOLS_1ST and len(names) == 13
    for t in tools:  # 2.x input_schema → OpenAI parameters로 넘어감
        assert t["function"]["parameters"]["type"] == "object"


@pytest.mark.parametrize("sc", list(SCENARIOS))
def test_scenario_with_real_cs_mcp(sc, settings):
    out, backend = _run_sc(settings, sc)
    assert out.scenario == sc
    assert [(c.round, c.name) for c in out.tool_calls] == EXPECTED_ORDER[sc]
    bad = [(c.name, c.result) for c in out.tool_calls if not c.result.get("ok")]
    assert bad == []
    final = backend.patches[-1][1]
    assert final["status"] == "succeeded" and final["fake_mode"] is True
    assert final["llm_calls"] == EXPECTED_LLM_CALLS[sc]
    assert backend.llm_reservations == []


def test_sc01_values(settings):
    out, _ = _run_sc(settings, "SC-01")
    body = _args(out, "send_reply")["body"]
    assert "한빛택배 옥천HUB" in body and "12/12" in body and "HB-6120-4471-0087" in body
    assert _result(out, "get_shipment")["data"]["shipment"]["estimated_delivery_date"] == "2026-12-12"


def test_sc02_values(settings):
    out, _ = _run_sc(settings, "SC-02")
    el = _result(out, "check_return_eligibility")["data"]
    assert (el["days_since_delivery"], el["within_7_days"], el["default_fee_payer"], el["auto_confirmable"]) == \
        (2, True, "seller", False)
    ap = _args(out, "create_approval")
    assert ap["action"]["items"] == [{"order_item_id": 2, "quantity": 1}]  # 시드 order_items.id (SD-21 도마)
    assert ap["action"]["fee_payer"] == "seller"


def test_sc03_values(settings):
    out, _ = _run_sc(settings, "SC-03")
    calc = _result(out, "calc_refund_amount")["data"]
    assert calc["refund_amount"] == 10000
    assert [ln["amount"] for ln in calc["breakdown"]["lines"]] == [19000, -6000, -3000]
    assert "10,000" not in _args(out, "send_reply")["body"]
    assert _args(out, "notify_seller")["body"].endswith("예상 환불 10,000원")


def test_sc04_values(settings):
    out, _ = _run_sc(settings, "SC-04")
    upd = _result(out, "update_shipping_address")["data"]
    assert upd["completion_notice"] == "after_relabel" and upd["relabel_required"] is True
    body = _args(out, "send_reply")["body"]
    assert "접수했습니다" in body and "변경했습니다" not in body


def test_sc05_values(settings):
    out, _ = _run_sc(settings, "SC-05")
    p = _result(out, "get_product")["data"]["products"][0]
    assert p["product_id"] == 6
    assert [(o["name"], o["stock"]) for o in p["options"]] == [("화이트 L", 0), ("그레이 L", 14)]
    assert _result(out, "search_product_faq")["data"]["results"][0]["faq_id"] == 1
    assert _args(out, "create_approval")["kind"] == "AP-06"


def test_inquiry_id_passed_to_child(settings):
    out, _ = _run_sc(settings, "SC-01")
    st = _result(out, "set_inquiry_status")["data"]
    assert st["inquiry_id"] == 201  # CS_INQUIRY_ID가 자식 프로세스로 전달됨
