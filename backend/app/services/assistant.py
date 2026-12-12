"""A-04 셀러 비서 턴(api-spec 4-2, 5-2). 단계 이벤트·답변 검사·버튼 필터는 backend만 한다(D-036)."""
import re

from .. import clock, config, db

PAGES = ["inquiries", "inquiry_detail", "approvals", "approval_detail", "order_detail", "returns", "products",
         "notifications", "shipping_today"]
PAGE_LABELS = {"inquiries": "문의함", "inquiry_detail": "문의 상세", "approvals": "승인 카드 화면",
               "approval_detail": "승인 카드 상세", "order_detail": "주문 상세", "returns": "반품·검수 화면",
               "products": "상품 화면", "notifications": "알림", "shipping_today": "당일 출고 화면"}
TOOL_LABELS = {
    "get_order": "주문 조회", "get_shipment": "배송 조회", "get_product": "상품 조회", "search_product_faq": "FAQ 검색",
    "get_return_request": "반품 진행 상황 조회", "check_return_eligibility": "반품 가능 여부 계산",
    "calc_refund_amount": "환불 예상액 계산", "create_approval": "승인 카드 초안 만들기",
    "search_orders": "주문 검색", "list_pending_approvals": "승인 대기 카드 목록 조회",
    "get_approval": "승인 카드 상세 조회", "list_delayed_shipments": "지연 배송 목록 조회",
}
REQUEST_WORDS = ["처리해", "만들어", "올려", "환불해", "교환해", "답해", "답 해", "답 보내", "보내줘", "보내 줘", "안내해",
                 "발송해", "승인 카드"]
KEYWORD_PREFETCH = [(("승인 대기", "승인 카드", "대기 카드"), "list_pending_approvals"), (("지연",), "list_delayed_shipments")]
DONE_WORDS = ["보냈습니다", "보내드렸", "발송했습니다", "발송해 드렸", "환불했습니다", "환불해 드렸", "처리했습니다",
              "처리해 드렸", "취소했습니다", "변경했습니다", "접수했습니다"]
ORDER_STATUS_KO = {"paid": "결제완료", "preparing": "상품준비", "packed": "포장완료", "shipped": "발송",
                   "delivered": "배송완료", "cancelled": "취소"}


# ---------------------------------------------------------------- 예산·모드
def _int_env(name, default):
    try:
        return int(config.env(name, str(default)))
    except ValueError:
        return default


def budget(conn, user_id: int, role: str) -> dict:
    today = clock.real_now().date().isoformat()  # LLM 사용량은 실제 날짜
    used = db.one(conn, "SELECT COUNT(*) n FROM llm_calls WHERE agent = 'A-04' AND provider = 'openrouter' AND kst_date = ?", (today,))["n"]
    out = {"assistant_used": used, "assistant_limit": _int_env("ASSISTANT_DAILY_LIMIT", 12), "my_used": None,
           "my_limit": None, "fake_mode": config.env("LLM_FAKE") == "1"}
    if role == "staff":
        out["my_used"] = db.one(conn, "SELECT COUNT(*) n FROM llm_calls WHERE agent = 'A-04' AND provider = 'openrouter' AND kst_date = ? AND user_id = ?",
                                (today, user_id))["n"]
        out["my_limit"] = _int_env("ASSISTANT_STAFF_DAILY_LIMIT", 6)
    return out


def decide_mode(conn, b: dict) -> str:
    today = clock.real_now().date().isoformat()
    exhausted = b["assistant_limit"] - b["assistant_used"] <= 0
    if b["my_limit"] is not None and b["my_limit"] - b["my_used"] <= 0:
        exhausted = True
    if exhausted or db.get_setting(conn, "assistant_paused_date") == today:
        return "rule"
    return "fake" if b["fake_mode"] else "llm"


def request_detected(message: str) -> bool:
    return any(w in message for w in REQUEST_WORDS)


# ---------------------------------------------------------------- 이벤트
def add_event(conn, turn_id: int, type_: str, data: dict, now: str) -> int:
    seq = db.one(conn, "SELECT COALESCE(MAX(seq), 0) + 1 n FROM assistant_events WHERE turn_id = ?", (turn_id,))["n"]
    conn.execute("INSERT INTO assistant_events(turn_id, seq, type, data_json, created_at) VALUES (?,?,?,?,?)",
                 (turn_id, seq, type_, db.jdumps(data), now))
    return seq


def step_label(tool: str, args: dict, kind: str, context_target: str | None = None) -> str:
    if kind == "context" and context_target:
        return f"현재 페이지 확인 — {context_target}"
    label = TOOL_LABELS.get(tool, tool)
    if tool == "create_approval":
        label += f"({args.get('kind', 'AP')})"
    if tool == "search_orders" and args.get("query"):
        label += f'(“{args["query"]}”)'
    return label


def result_summary(tool: str, r: dict) -> str:
    try:
        if tool == "get_order":
            s = r.get("shipment")
            return f"{ORDER_STATUS_KO.get(r['status'], r['status'])} · " + (f"송장 {s['tracking_no']}" if s else "송장 없음")
        if tool == "get_approval":
            return f"APV-{r['id']} {'대기' if r['status'] == 'pending' else r['status']}"
        if tool == "create_approval":
            return f"APV-{r['approval_id']} {'대기' if r['status'] == 'pending' else r['status']}" + (" (기존 카드)" if r.get("existing") else "")
        if tool == "list_pending_approvals":
            return f"{r['total']}건"
        if tool == "list_delayed_shipments":
            return f"미출고 {r['counts']['unshipped']}건 · 정체 {r['counts']['stuck']}건"
        if tool == "search_orders":
            return f"{r['total']}건"
        if tool == "get_return_request":
            return f"{len(r['returns'])}건"
        if tool == "get_product":
            return f"{len(r['products'])}개"
    except (KeyError, TypeError):
        pass
    return "완료"


def begin_step(conn, turn, kind: str, tool: str, args: dict, now: str, context_target=None) -> dict:
    n = turn["tool_call_count"] + 1
    conn.execute("UPDATE assistant_turns SET tool_call_count = ? WHERE id = ?", (n, turn["id"]))
    step = {"n": n, "total": n, "kind": kind, "tool": tool, "label": step_label(tool, args, kind, context_target)}
    add_event(conn, turn["id"], "step", {**step, "status": "running"}, now)
    return step


def end_step(conn, turn_id: int, step: dict, result, err, now: str, approval_event=None):
    if approval_event:
        add_event(conn, turn_id, "approval_created",
                  {"approval_id": approval_event["approval_id"], "kind": approval_event["kind"],
                   "title": approval_event["title"], "existing": approval_event["existing"]}, now)
    total = db.one(conn, "SELECT tool_call_count FROM assistant_turns WHERE id = ?", (turn_id,))["tool_call_count"]
    data = {**step, "total": total}
    if err:
        data.update(status="error", error_code=err.code)
    else:
        data.update(status="done", result_summary=result_summary(step["tool"], result))
    add_event(conn, turn_id, "step", data, now)


# ---------------------------------------------------------------- 페이지 맥락·사전 조회
def clean_page_context(conn, pc: dict | None) -> dict | None:
    """없는 ID는 버린다(에러 아님)."""
    if not pc:
        return None
    out = {"page": pc.get("page"), "order_no": None, "inquiry_id": None, "approval_id": None, "return_no": None,
           "product_id": None}
    checks = {"order_no": "SELECT 1 FROM orders WHERE order_no = ?", "inquiry_id": "SELECT 1 FROM inquiries WHERE id = ?",
              "approval_id": "SELECT 1 FROM approvals WHERE id = ?", "return_no": "SELECT 1 FROM return_requests WHERE return_no = ?",
              "product_id": "SELECT 1 FROM products WHERE id = ?"}
    for k, sql in checks.items():
        v = pc.get(k)
        if v not in (None, "") and db.one(conn, sql, (v,)):
            out[k] = v
    return out


def prefetch_plan(pc: dict | None, message: str) -> list[tuple[str, dict, str | None]]:
    plan = []
    if pc:
        page = pc.get("page")
        if page == "order_detail" and pc.get("order_no"):
            plan.append(("get_order", {"order_no": pc["order_no"]}, f"주문 {pc['order_no']}"))
        elif page == "approval_detail" and pc.get("approval_id"):
            plan.append(("get_approval", {"approval_id": pc["approval_id"]}, f"승인 카드 APV-{pc['approval_id']}"))
        elif page == "returns" and pc.get("return_no"):
            plan.append(("get_return_request", {"return_no": pc["return_no"]}, f"반품 {pc['return_no']}"))
        elif page == "products" and pc.get("product_id"):
            plan.append(("get_product", {"product_id": pc["product_id"]}, f"상품 #{pc['product_id']}"))
    for words, tool in KEYWORD_PREFETCH:
        if any(w in message for w in words):
            plan.append((tool, {}, None))
            break
    return plan


# ---------------------------------------------------------------- 답변 검사·버튼 필터
LIST_PREFIX_RE = re.compile(r"^(\s*(?:- |\d+\. ))")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+")


def check_answer(text: str, card_kind: str | None) -> tuple[str, int]:
    fixed = (f"승인 카드({card_kind})를 만들었습니다. 대표 승인 후 실행됩니다." if card_kind
             else "이 처리는 아직 실행되지 않았습니다. 승인 카드 화면에서 확인해 주세요.")
    t = text or ""
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)                 # 이미지
    t = re.sub(r"\[([^\]]+)\]\((?:https?://)?[^)]*\)", r"\1", t)  # 링크 → 글자만
    t = re.sub(r"<[^>]+>", "", t)                               # HTML
    t = re.sub(r"https?://\S+", "", t)                          # URL
    t = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", t)                 # 제목
    replaced = 0
    lines = []
    for line in t.split("\n"):
        m = LIST_PREFIX_RE.match(line)
        prefix = m.group(1) if m else ""
        body = line[len(prefix):]
        parts = []
        for sent in SENTENCE_SPLIT_RE.split(body):
            if any(w in sent for w in DONE_WORDS):
                replaced += 1
                if fixed not in parts:
                    parts.append(fixed)
            else:
                parts.append(sent)
        lines.append(prefix + " ".join(p for p in parts if p != ""))
    out = "\n".join(lines).strip()
    return out[:1500], replaced


ORD_RE = re.compile(r"ORD-\d{8}-\d{4}")
RT_RE = re.compile(r"RT-\d{4}-\d{4}")


def _collect(obj, ids, tool=None):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, bool):
                continue
            if k == "approval_id" and isinstance(v, int):
                ids["approval"].add(v)
            elif k == "inquiry_id" and isinstance(v, int):
                ids["inquiry"].add(v)
            elif k == "product_id" and isinstance(v, int):
                ids["product"].add(v)
            _collect(v, ids)
        if tool == "get_approval":
            if isinstance(obj.get("id"), int):
                ids["approval"].add(obj["id"])
            if isinstance(obj.get("inquiry"), dict) and isinstance(obj["inquiry"].get("id"), int):
                ids["inquiry"].add(obj["inquiry"]["id"])
    elif isinstance(obj, list):
        for v in obj:
            _collect(v, ids)
    elif isinstance(obj, str):
        ids["order"].update(ORD_RE.findall(obj))
        ids["return"].update(RT_RE.findall(obj))


def turn_ids(conn, turn) -> dict:
    ids = {"approval": set(), "inquiry": set(), "order": set(), "return": set(), "product": set()}
    for t in db.all_(conn, "SELECT tool_name, result_json FROM tool_calls WHERE turn_id = ? AND ok = 1", (turn["id"],)):
        _collect(db.jloads(t["result_json"], {}), ids, t["tool_name"])
    pc = db.jloads(turn["page_context_json"], None) or {}
    for key, k in (("order_no", "order"), ("return_no", "return"), ("approval_id", "approval"), ("inquiry_id", "inquiry"),
                   ("product_id", "product")):
        if pc.get(key) is not None:
            ids[k].add(pc[key])
    if turn["approval_id"]:
        ids["approval"].add(turn["approval_id"])
    return ids


ACTION_SPEC = {"open_approval": ("approval_id", "approval", int), "open_order": ("order_no", "order", str),
               "open_inquiry": ("inquiry_id", "inquiry", int), "open_return": ("return_no", "return", str),
               "open_product": ("product_id", "product", int)}


def action_label(t: str, v) -> str:
    return {"open_approval": f"승인 카드 열기 (APV-{v})", "open_order": f"주문 {v}", "open_inquiry": f"문의 #{v}",
            "open_return": f"반품 {v}", "open_product": "상품 보기", "open_page": PAGE_LABELS.get(v, v)}[t]


def filter_actions(conn, turn, actions) -> list[dict]:
    ids = turn_ids(conn, turn)
    out, seen = [], set()
    for a in actions or []:
        if not isinstance(a, dict) or not isinstance(a.get("args"), dict):
            continue
        t, args = a.get("type"), a["args"]
        if t == "open_page":
            v = args.get("page")
            if v not in PAGES:
                continue
            item = {"type": t, "args": {"page": v}, "label": action_label(t, v)}
        elif t in ACTION_SPEC:
            key, kind, typ = ACTION_SPEC[t]
            v = args.get(key)
            if not isinstance(v, typ) or isinstance(v, bool) or v not in ids[kind]:
                continue
            item = {"type": t, "args": {key: v}, "label": action_label(t, v)}
        else:
            continue  # ask 등 2차·모르는 형식은 버림
        sig = (item["type"], tuple(item["args"].items()))
        if sig in seen:
            continue
        seen.add(sig)
        out.append(item)
        if len(out) == 4:
            break
    return out


# ---------------------------------------------------------------- 턴 마무리
def finish(conn, turn_id: int, *, status: str, answer: str | None, raw_answer: str | None, actions: list, llm_calls: int,
           models_used: list | None, error: dict | None, now: str, error_before_answer: bool = False):
    turn = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (turn_id,))
    replaced = 0
    if answer is not None:
        card_kind = None
        if turn["approval_id"]:
            card_kind = db.one(conn, "SELECT kind FROM approvals WHERE id = ?", (turn["approval_id"],))["kind"]
        answer, replaced = check_answer(answer, card_kind)
    conn.execute(
        "UPDATE assistant_turns SET status = ?, answer = ?, raw_answer = ?, actions_json = ?, llm_calls = ?, models_used = ?, "
        "error_code = ?, error_message = ?, finished_at = ? WHERE id = ?",
        (status, answer, raw_answer, db.jdumps(actions), llm_calls, ",".join(models_used or []) or None,
         error["code"] if error else None, error["message"] if error else None, now, turn_id))
    if error and error_before_answer:
        add_event(conn, turn_id, "error", error, now)
    if answer is not None:
        add_event(conn, turn_id, "answer", {"text": answer, "risk_badge": False, "replaced_sentences": replaced}, now)
        add_event(conn, turn_id, "actions", {"items": actions}, now)
    if error and not error_before_answer:
        add_event(conn, turn_id, "error", error, now)
    turn = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (turn_id,))
    add_event(conn, turn_id, "turn_done", {"status": status, "llm_calls": llm_calls, "tool_calls": turn["tool_call_count"],
                                           "budget": budget(conn, turn["user_id"], turn["role"])}, now)


def rule_answer(conn, turn, now: str):
    b = budget(conn, turn["user_id"], turn["role"])
    used, limit = b["assistant_used"], b["assistant_limit"]
    if b["my_limit"] is not None and b["my_limit"] - b["my_used"] <= 0:
        used, limit = b["my_used"], b["my_limit"]
    text = f"오늘 비서 호출을 모두 썼습니다({used}/{limit}). 승인 카드·당일 출고 화면을 직접 확인해 주세요."
    actions = [{"type": "open_page", "args": {"page": p}, "label": PAGE_LABELS[p]} for p in ("approvals", "shipping_today")]
    finish(conn, turn["id"], status="succeeded", answer=text, raw_answer=None, actions=actions, llm_calls=0,
           models_used=None, error=None, now=now)


def max_calls_summary(conn, turn) -> tuple[str, list]:
    ids = turn_ids(conn, turn)
    text = f"조회한 내용: 주문 {len(ids['order'])}건, 반품 {len(ids['return'])}건. 질문을 좁혀 주세요."
    acts = ([{"type": "open_order", "args": {"order_no": v}} for v in sorted(ids["order"])]
            + [{"type": "open_return", "args": {"return_no": v}} for v in sorted(ids["return"])]
            + [{"type": "open_approval", "args": {"approval_id": v}} for v in sorted(ids["approval"])])
    return text, filter_actions(conn, turn, acts)


def context(conn, turn) -> dict:
    u = db.one(conn, "SELECT id, name FROM users WHERE id = ?", (turn["user_id"],))
    pre = []
    for i, t in enumerate(db.all_(conn, "SELECT * FROM tool_calls WHERE turn_id = ? AND source = 'prefetch' ORDER BY id",
                                  (turn["id"],)), start=1):
        res = db.jloads(t["result_json"], {})
        if not t["ok"]:
            e = res.get("error", {}) if isinstance(res, dict) else {}
            res = {"code": e.get("code", t["error_code"]), "message": e.get("message", "")}
        pre.append({"n": i, "kind": "context", "tool": t["tool_name"], "args": db.jloads(t["args_json"], {}),
                    "ok": bool(t["ok"]), "result": res})
    hist = db.all_(conn, "SELECT message, answer FROM assistant_turns WHERE conversation_id = ? AND id < ? AND status = 'succeeded' "
                         "ORDER BY id DESC LIMIT 3", (turn["conversation_id"], turn["id"]))
    now_dt = clock.now_kst(conn)
    ck = clock.clock_brief(now_dt)
    ck["next_business_day"] = clock.next_business_day(now_dt.date()).isoformat()
    return {
        "turn": {"id": turn["id"], "conversation_id": turn["conversation_id"], "mode": turn["mode"],
                 "request_detected": bool(turn["request_detected"]), "created_at": turn["created_at"]},
        "user": {"id": u["id"], "name": u["name"], "role": turn["role"]},
        "message": turn["message"],
        "page_context": db.jloads(turn["page_context_json"], None),
        "prefetched": pre,
        "history": [{"message": h["message"], "answer": h["answer"]} for h in reversed(hist)],
        "clock": ck,
        "budget": budget(conn, turn["user_id"], turn["role"]),
        "max_llm_calls": _int_env("ASSISTANT_MAX_LLM_CALLS", 3),
    }


def has_budget(b: dict) -> bool:
    if b["assistant_limit"] - b["assistant_used"] <= 0:
        return False
    return b["my_limit"] is None or b["my_limit"] - b["my_used"] > 0


def run_prefetch(conn, turn_id: int, page_context: dict | None, message: str):
    """사전 조회(kind=context). backend가 도구 함수를 직접 부르고 tool_calls(source=prefetch)에 남긴다."""
    from ..routers.agent_tools import Ctx, execute

    for tool, args, target in prefetch_plan(page_context, message):
        turn = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (turn_id,))
        now_dt = clock.now_kst(conn)
        now = clock.iso(now_dt)
        step = begin_step(conn, turn, "context", tool, args, now, context_target=target)
        turn = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (turn_id,))
        result, err = execute(conn, Ctx(conn, None, None, now_dt, turn=turn), tool, args, source="prefetch")
        end_step(conn, turn_id, step, result, err, now)
