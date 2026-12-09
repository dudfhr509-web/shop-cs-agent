"""A-04 셀러 비서 가짜 LLM (LLM_FAKE=1). OpenRouter를 부르지 않는다.

1차-범위 5-4 표 그대로: 패턴 우선순위 request_detected(T4) > `반품`(T2) > `지연`(T3) > `승인`(T1) > 미매칭.
사전 조회·페이지 맥락 결과는 context `prefetched`에서, 라운드 도구 결과는 대화의 `role: tool` 메시지에서 읽는다
(실제 LLM과 같은 입력). 도구 결과가 ok:false면 그 라운드에서 최종 답변으로 끝낸다(재시도 없음).
답변에 "보냈습니다/발송했습니다" 같은 실행 완료 표현은 쓰지 않는다.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any

from .fake_llm import _collect_results
from .turns import LLMTurn, ToolCall

_WEEKDAYS = "월화수목금토일"
ORDER_STATUS = {"paid": "결제완료", "preparing": "상품준비", "packed": "포장완료", "shipped": "발송",
                "delivered": "배송완료", "cancelled": "취소"}
RETURN_STATUS = {"pending_approval": "승인 대기", "pickup_scheduled": "회수 대기", "picked_up": "회수 완료(검수 대기)",
                 "refund_pending": "환불 대기", "completed": "완료", "rejected": "반려"}
FEE_PAYER = {"seller": "판매자", "customer": "고객"}
_NAME_RE = re.compile(r"([가-힣]{2,4})\s*고객")

UNMATCHED_TEXT = "CS 조회만 도울 수 있어요. 승인 대기·지연 배송·반품 진행을 물어보세요."


def pick_pattern(ctx: dict[str, Any]) -> str | None:
    if (ctx.get("turn") or {}).get("request_detected"):
        return "T4"
    msg = str(ctx.get("message") or "")
    for pattern, word in (("T2", "반품"), ("T3", "지연"), ("T1", "승인")):
        if word in msg:
            return pattern
    return None


def md_day(value: str | None) -> str:
    """'2026-12-10' 또는 ISO 시각 → '12/10(목)'."""
    if not value:
        return ""
    d = date.fromisoformat(value[:10])
    return f"{d.month}/{d.day}({_WEEKDAYS[d.weekday()]})"


def md_time(value: str | None) -> str:
    """ISO 시각 → '12/8 09:30'."""
    if not value:
        return ""
    t = datetime.fromisoformat(value)
    return f"{t.month}/{t.day} {t:%H:%M}"


def hm(minutes: int | None) -> str:
    m = int(minutes or 0)
    return f"{m // 60}시간 {m % 60}분" if m >= 60 else f"{m}분"


def _act(type_: str, **args: Any) -> dict[str, Any]:
    return {"type": type_, "args": args}


class FakeAssistant:
    """턴 1개마다 새로 만든다."""

    model = "fake"

    def __init__(self, ctx: dict[str, Any]):
        self.ctx = ctx
        self.pattern = pick_pattern(ctx)
        self.message = str(ctx.get("message") or "")
        self.page = ctx.get("page_context") or {}
        self._seq = 0

    # --- 공통 ---
    def pre(self, tool: str) -> dict[str, Any] | None:
        """사전 조회·페이지 맥락 결과(ok인 것만)."""
        for p in self.ctx.get("prefetched") or []:
            if p.get("tool") == tool and p.get("ok"):
                return p.get("result")
        return None

    def _call(self, name: str, args: dict[str, Any]) -> LLMTurn:
        self._seq += 1
        return LLMTurn(content=None, tool_calls=[ToolCall(f"fake_a{self._seq}", name, args)], model=self.model)

    def _final(self, text: str, *actions: dict[str, Any]) -> LLMTurn:
        return LLMTurn(content=text, tool_calls=[], model=self.model, actions=list(actions))

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMTurn:
        r = sum(1 for m in messages if m.get("role") == "assistant") + 1
        results = _collect_results(messages)
        res = {name: data for name, data in results}
        failed = [(n, d) for n, d in results if not d.get("ok", False)]
        if failed:
            name, d = failed[-1]
            code, msg = d.get("code") or "ERROR", d.get("message") or ""
            if name == "create_approval":
                return self._final(f"카드를 만들지 못했습니다({code}). {msg}".strip())
            return self._final(f"조회하지 못했습니다({code}). {msg}".strip())
        if self.pattern is None:
            return self._final(UNMATCHED_TEXT, _act("open_page", page="approvals"),
                               _act("open_page", page="shipping_today"))
        return getattr(self, "_" + self.pattern.lower())(r, res)

    # --- T1 승인 대기 (llm 2, 대기 0건이면 1) ---
    def _t1(self, r: int, res: dict[str, Any]) -> LLMTurn:
        pre = self.pre("list_pending_approvals")
        if r == 1:
            if pre is None:
                return self._final("승인 대기 목록을 확인하지 못했습니다. 승인 카드 화면에서 확인해 주세요.",
                                   _act("open_page", page="approvals"))
            if not pre.get("items"):
                return self._final("지금 승인 대기 카드는 없습니다.", _act("open_page", page="approvals"))
            return self._call("get_approval", {"approval_id": pre["items"][0]["approval_id"]})
        a = res["get_approval"]["data"]
        total = pre.get("total", len(pre.get("items", [])))
        text = (f"지금 승인 대기는 **{total}건**입니다.\n"
                f"- **{a['kind']} {a['title']}** — {(a.get('customer') or {}).get('name', '')} 고객. {a.get('summary', '')}")
        blanks = [b.strip("[]") for b in a.get("draft_blanks") or []]
        if blanks:
            text += f" 답변 초안의 **{'·'.join(blanks)} 칸이 비어 있어** 대표님이 금액을 넣고 승인해야 발송됩니다."
        text += f" **{hm(a.get('waiting_minutes'))}째** 대기 중입니다."
        if total > 1:
            text += f"\n외 {total - 1}건은 승인 카드 화면에서 확인해 주세요."
        actions = [_act("open_approval", approval_id=a["id"])]
        if a.get("inquiry"):
            actions.append(_act("open_inquiry", inquiry_id=a["inquiry"]["id"]))
        return self._final(text, *actions)

    # --- T2 반품 진행 (llm 3, 페이지 맥락에 주문이 있으면 2) ---
    def _t2(self, r: int, res: dict[str, Any]) -> LLMTurn:
        ctx_order = self.page.get("order_no")
        m = _NAME_RE.search(self.message)
        name = m.group(1) if m else None
        if r == 1:
            if ctx_order:
                return self._call("get_return_request", {"order_no": ctx_order})
            if not name:
                return self._final("어느 고객인지 이름이나 주문번호를 알려주세요.")
            return self._call("search_orders", {"query": name})
        if not ctx_order and r == 2:
            orders = res["search_orders"]["data"].get("orders") or []
            if not orders:
                return self._final(f"{name} 고객 주문을 찾지 못했습니다.")
            if len(orders) > 1:
                return self._final(f"같은 이름의 주문이 {len(orders)}건입니다. 확인할 주문을 골라 주세요.",
                                   *[_act("open_order", order_no=o["order_no"]) for o in orders[:4]])
            return self._call("get_return_request", {"order_no": orders[0]["order_no"]})
        # 최종
        if ctx_order:
            order_no = ctx_order
            o = self.pre("get_order") or {}
            name = (o.get("recipient") or {}).get("name") or name
            items = o.get("items") or []
            summary = f"{items[0]['product_name']} {items[0]['quantity']}개" if items else ""
        else:
            o = res["search_orders"]["data"]["orders"][0]
            order_no, name, summary = o["order_no"], (o.get("customer") or {}).get("name") or name, o.get("items_summary", "")
        who = f"{name} 고객 " if name else ""
        returns = res["get_return_request"]["data"].get("returns") or []
        if not returns:
            return self._final(f"{who}주문 `{order_no}`에는 진행 중인 반품이 없습니다.", _act("open_order", order_no=order_no))
        rt = returns[0]
        text = (f"{who}주문 `{order_no}`{f'({summary})' if summary else ''} 반품은 "
                f"**{RETURN_STATUS.get(rt['status'], rt['status'])}**입니다.\n"
                f"- 반품 배송비 **{FEE_PAYER.get(rt.get('fee_payer'), rt.get('fee_payer'))} 부담**")
        if rt.get("pickup_date"):
            text += f"\n- 회수 예정 **{md_day(rt['pickup_date'])}**"
        if rt["status"] == "pickup_scheduled":
            text += "\n- 다음 단계: 회수품 도착 → 검수 입력 → 환불 승인 카드(AP-03)가 자동으로 생깁니다."
        return self._final(text, _act("open_return", return_no=rt["return_no"]), _act("open_order", order_no=order_no))

    # --- T3 지연 배송 (llm 1) ---
    def _t3(self, r: int, res: dict[str, Any]) -> LLMTurn:
        pre = self.pre("list_delayed_shipments")
        if pre is None:
            return self._final("지연 배송 목록을 확인하지 못했습니다. 당일 출고 화면에서 확인해 주세요.",
                               _act("open_page", page="shipping_today"))
        items = pre.get("items") or []
        if not items:
            return self._final("지연 배송은 없습니다.")
        text = f"지연 배송은 **{len(items)}건**입니다."
        for i, it in enumerate(items, start=1):
            head = f"\n{i}. **{'미출고' if it['rule'] == 'unshipped' else '위치 정체'}** — {it['customer_name']} 고객 `{it['order_no']}`({it['items_summary']}). "
            if it["rule"] == "unshipped":
                text += head + f"{md_day(it['paid_at'])} 결제 후 {it['business_days_since_paid']}영업일째 출고되지 않았습니다."
            else:
                hours = math.floor(it.get("hours_since_last_event") or 0)
                text += head + f"{md_time(it['last_event_at'])} {it['current_location']} 이후 {hours}시간 넘게 이동이 없습니다."
        return self._final(text, *[_act("open_order", order_no=it["order_no"]) for it in items[:4]])

    # --- T4 카드 초안 (llm 2, 맥락 주문이 없으면 1) ---
    def _t4(self, r: int, res: dict[str, Any]) -> LLMTurn:
        o = self.pre("get_order")
        day = md_day((self.ctx.get("clock") or {}).get("next_business_day"))
        if r == 1:
            if o is None:
                return self._final("어느 주문인지 주문 상세 화면에서 다시 요청해 주세요.",
                                   _act("open_page", page="shipping_today"))
            name = (o.get("recipient") or {}).get("name", "")
            product = (o.get("items") or [{}])[0].get("product_name", "")
            return self._call("create_approval", {
                "kind": "AP-06",
                "summary": "셀러 요청: 출고 지연 사과와 출고일 안내. 일정 약속이라 승인 필요.",
                "action": {
                    "order_no": o["order_no"],
                    "reply_body": f"{name} 고객님, 주문하신 {product}의 출고가 저희 실수로 늦어졌습니다. 정말 죄송합니다. "
                                  f"{day} 오전에 출고하고 송장번호를 다시 안내드리겠습니다.",
                    "promises": [{"type": "date", "text": f"{day} 오전 출고"}],
                },
            })
        ap = res["create_approval"]["data"]
        if ap.get("existing"):
            first = f"같은 주문에 대기 중인 카드(APV-{ap['approval_id']})가 있어 새로 만들지 않았습니다."
        else:
            first = "고객 안내 문구를 **승인 카드(AP-06)**로 만들었습니다. 대표님이 카드에서 승인하면 발송됩니다."
        status = ORDER_STATUS.get(o.get("status"), o.get("status"))
        text = (f"{first}\n- 약속 항목: **{day} 오전 출고**\n"
                f"- 주문은 아직 `{status}` 상태입니다. 출고 처리는 당일 출고 화면에서 해 주세요.")
        return self._final(text, _act("open_approval", approval_id=ap["approval_id"]),
                           _act("open_page", page="shipping_today"))
