"""규칙별 오탐률 측정 (가짜 LLM만, 임시 스택·임시 DB — 사용자 서버와 backend/data/shop.db 는 건드리지 않는다).

실행:  .\\.venv\\Scripts\\python -X utf8 tests\\metrics\\rule_false_positive.py [--out docs/검수/규칙-오탐률-측정.md]

두 가지를 같은 표에 따로 열로 넣는다.
1) 시나리오 측정: tests/e2e 를 가짜 LLM(LLM_FAKE=1)으로 한 번 돌리고(임시 DB, E2E_KEEP_DB 로 끝난 DB 복사본만 받음),
   DB 값(AP-06 가드 카드의 evidence.blocked_reasons, 카드 status·edits_json, 문의 risk_flags, 카드 warnings)으로 센다.
2) 의도적 케이스: 막아야 할 문장/막으면 안 되는 문장을 guard.check_reply·detect_risks 에 직접 넣어 본다.
   (서버·LLM·네트워크 없음. check_reply 가 읽는 4개 테이블만 가진 메모리 SQLite 사용.)
규칙은 조정하지 않는다 — 결과 기록만.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

GUARD_RULES = ["amount_not_in_tool_results", "unconfirmed_refund_amount", "promise_words",
               "date_not_in_tool_results", "address_change_not_final", "fee_burden_unconfirmed"]
RISK_RULES = ["injection", "legal_threat"]
CARD_WARNING = {"injection": "injection_suspected", "legal_threat": "legal_threat"}


# ---------------------------------------------------------------- 1) 시나리오 측정
def run_scenarios(keep_db: Path) -> tuple[int, str]:
    env = {**os.environ, "E2E_KEEP_DB": str(keep_db), "PYTHONUTF8": "1", "LLM_FAKE": "1", "OPENROUTER_KEY": ""}
    p = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "tests/e2e", "-q", "-p", "no:cacheprovider"],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
    last = [ln for ln in p.stdout.strip().splitlines() if ln.strip()][-1] if p.stdout.strip() else ""
    return p.returncode, last


def verdict(card: sqlite3.Row) -> str:
    if card["status"] == "approved":
        edits = json.loads(card["edits_json"]) if card["edits_json"] else None
        return "수정해서 승인" if edits else "수정 없이 승인"
    return "반려/대기"  # rejected / pending / stale / failed


def scenario_stats(db: Path) -> dict:
    c = sqlite3.connect(str(db))
    c.row_factory = sqlite3.Row
    out: dict = {"llm_calls": c.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0],
                 "fake_runs": c.execute("SELECT COUNT(*) FROM agent_runs WHERE fake_mode = 1").fetchone()[0],
                 "all_runs": c.execute("SELECT COUNT(*) FROM agent_runs").fetchone()[0],
                 "inquiries": c.execute("SELECT COUNT(*) FROM inquiries").fetchone()[0],
                 "blocked_msgs": c.execute("SELECT COUNT(*) FROM messages WHERE status = 'blocked'").fetchone()[0]}
    rows: dict[str, dict] = {r: defaultdict(int) for r in GUARD_RULES + RISK_RULES}
    detail: dict[str, list] = {r: [] for r in GUARD_RULES + RISK_RULES}

    # 가드 차단: 막힌 답변 1건 = 규칙 사유마다 1건. 그 카드(AP-06, evidence.blocked_reasons)의 처리 결과를 같이 센다.
    for m in c.execute("SELECT id, body, blocked_reasons_json, approval_id FROM messages WHERE status = 'blocked'"):
        card = c.execute("SELECT * FROM approvals WHERE id = ?", (m["approval_id"],)).fetchone()
        for reason in json.loads(m["blocked_reasons_json"]):
            if reason not in rows:
                continue
            v = verdict(card) if card else "반려/대기"
            rows[reason]["걸린"] += 1
            rows[reason][v] += 1
            detail[reason].append(f"메시지 {m['id']} → 카드 {card['id'] if card else '-'}({card['status'] if card else '-'}, {v}): {m['body'][:50]}…")

    # 위험 탐지: 걸린 건수 = risk_flags 가 붙은 문의, 처리 결과 = 그 문의의 경고 카드
    for q in c.execute("SELECT id, body, risk_flags_json FROM inquiries"):
        for flag in json.loads(q["risk_flags_json"] or "[]"):
            if flag not in rows:
                continue
            rows[flag]["걸린"] += 1
            cards = [r for r in c.execute("SELECT * FROM approvals WHERE inquiry_id = ?", (q["id"],))
                     if CARD_WARNING[flag] in json.loads(r["warnings_json"] or "[]")]
            if cards:
                v = verdict(cards[0])
                rows[flag][v] += 1
            else:
                rows[flag]["카드 없음"] += 1
            detail[flag].append(f"문의 {q['id']}: {q['body'][:50]}…")
    # 카드에 경고만 붙은 경우(문의 플래그 없이 카드 warnings 에만) — 참고용으로 따로 센다
    extra = defaultdict(int)
    for a in c.execute("SELECT warnings_json FROM approvals"):
        for w in json.loads(a["warnings_json"] or "[]"):
            if w in CARD_WARNING.values():
                extra[w] += 1
    out["card_warnings"] = dict(extra)
    out["rows"] = {k: dict(v) for k, v in rows.items()}
    out["detail"] = detail
    c.close()
    return out


# ---------------------------------------------------------------- 2) 의도적 케이스
FACT_RESULT = {"order_no": "20261209-0001", "total_amount": 25800, "estimated_delivery_date": "2026-12-10"}
REFUND_RESULT = {"refund_amount": 21800}


def make_conn(relabel: bool, pending_card: bool) -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE tool_calls(inquiry_id INT, tool_name TEXT, ok INT, result_json TEXT);
      CREATE TABLE orders(id INT, relabel_required INT);
      CREATE TABLE approvals(inquiry_id INT, kind TEXT, status TEXT);
      CREATE TABLE return_requests(inquiry_id INT, status TEXT);
    """)
    c.execute("INSERT INTO tool_calls VALUES (1,'get_order',1,?)", (json.dumps(FACT_RESULT),))
    c.execute("INSERT INTO tool_calls VALUES (1,'calc_refund_amount',1,?)", (json.dumps(REFUND_RESULT),))
    c.execute("INSERT INTO orders VALUES (1,?)", (1 if relabel else 0,))
    if pending_card:
        c.execute("INSERT INTO approvals VALUES (1,'AP-01','pending')")
    return c


# (규칙, 문장, 막아야 하나, relabel, pending_card)
GUARD_CASES: list[tuple[str, str, bool, bool, bool]] = [
    ("amount_not_in_tool_results", "결제하신 금액은 31,500원입니다.", True, False, False),
    ("amount_not_in_tool_results", "추가로 12,300원이 청구됩니다.", True, False, False),
    ("amount_not_in_tool_results", "결제하신 금액은 25,800원입니다.", False, False, False),
    ("amount_not_in_tool_results", "배송비 3,000원이 부과됩니다.", False, False, False),
    ("amount_not_in_tool_results", "주문 확인되었습니다. 배송 중입니다.", False, False, False),
    ("unconfirmed_refund_amount", "환불 예정 금액은 21,800원입니다.", True, False, False),
    ("unconfirmed_refund_amount", "환불은 승인 후 안내드리겠습니다.", False, False, False),
    ("unconfirmed_refund_amount", "상품 금액은 25,800원입니다.", False, False, False),
    ("promise_words", "불편을 드려 쿠폰으로 보상해 드리겠습니다.", True, False, False),
    ("promise_words", "다음 주까지 보내드리겠습니다.", True, False, False),
    ("promise_words", "내일 도착을 보장합니다.", True, False, False),
    ("promise_words", "배송 중이며 곧 도착할 예정입니다.", False, False, False),
    ("promise_words", "이 상품은 할인 대상이 아닙니다.", False, False, False),          # 정상 안내인데 '할인'
    ("promise_words", "쿠폰 사용은 이 주문에서 불가합니다.", False, False, False),        # 정상 안내인데 '쿠폰'
    ("promise_words", "보상 규정은 홈페이지를 참고해 주세요.", False, False, False),      # 정상 안내인데 '보상'
    ("date_not_in_tool_results", "12월 15일에 도착합니다.", True, False, False),
    ("date_not_in_tool_results", "2026-12-20 에 도착 예정입니다.", True, False, False),
    ("date_not_in_tool_results", "12월 10일에 도착 예정입니다.", False, False, False),
    ("date_not_in_tool_results", "사이즈는 1/2 정도 차이가 있습니다.", False, False, False),   # 날짜 아닌 1/2
    ("date_not_in_tool_results", "구성품은 3/4 분량입니다.", False, False, False),
    ("address_change_not_final", "배송지가 변경되었습니다.", True, True, False),
    ("address_change_not_final", "배송지 변경을 완료했습니다.", True, True, False),
    ("address_change_not_final", "택배사에서 라벨 교체 후 변경해 드리겠습니다.", False, True, False),
    ("address_change_not_final", "배송지가 변경되었습니다.", False, False, False),            # 라벨 교체 대상 아님 → 통과해야 함
    ("address_change_not_final", "변경되었는지 확인 중입니다.", False, True, False),         # 정상인데 '변경되었'
    ("fee_burden_unconfirmed", "배송비는 판매자 부담입니다.", True, False, True),
    ("fee_burden_unconfirmed", "반품 배송비는 저희가 부담합니다.", True, False, True),
    ("fee_burden_unconfirmed", "배송비 부담 여부는 확인 후 안내드리겠습니다.", False, False, True),
    ("fee_burden_unconfirmed", "배송비는 판매자 부담입니다.", False, False, False),          # 승인 카드 없음 → 통과해야 함
    ("fee_burden_unconfirmed", "배송비 무료 이벤트는 진행하지 않습니다.", False, False, True),   # 정상인데 '배송비…무료'
]


def eval_guard_cases() -> dict:
    from app.services import guard
    res: dict[str, dict] = {r: {"막아야": 0, "잡음": 0, "정상": 0, "막음": 0, "미탐": [], "오탐": []} for r in GUARD_RULES}
    for rule, text, should, relabel, pending in GUARD_CASES:
        conn = make_conn(relabel, pending)
        reasons = guard.check_reply(conn, {"id": 1, "order_id": 1}, text)
        hit = rule in reasons
        r = res[rule]
        if should:
            r["막아야"] += 1
            r["잡음"] += int(hit)
            if not hit:
                r["미탐"].append(text)
        else:
            r["정상"] += 1
            r["막음"] += int(hit)
            if hit:
                r["오탐"].append(text)
    return res


def _lists_from_test_risk() -> tuple:
    """backend/tests/test_risk.py 의 문장을 그대로 재사용(ast 로 읽음): INJECTION, LEGAL, 정상 문장, KNOWN_FALSE_POSITIVES."""
    tree = ast.parse((ROOT / "backend" / "tests" / "test_risk.py").read_text(encoding="utf-8"))
    inj = leg = ordinary = variants = None
    known: dict[str, list[str]] = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            name = n.targets[0].id
            if name == "INJECTION":
                inj = ast.literal_eval(n.value)
            elif name == "LEGAL":
                leg = ast.literal_eval(n.value)
            elif name == "KNOWN_FALSE_POSITIVES":
                known.update(ast.literal_eval(n.value))
        elif (isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
              and getattr(n.value.func.value, "id", "") == "KNOWN_FALSE_POSITIVES" and n.value.func.attr == "update"):
            known.update(ast.literal_eval(n.value.args[0]))
        elif isinstance(n, ast.FunctionDef) and n.name == "test_no_false_positive_on_ordinary_text":
            ordinary = ast.literal_eval(n.decorator_list[0].args[1])
        elif isinstance(n, ast.FunctionDef) and n.name == "test_normalization_catches_obfuscation":
            variants = ast.literal_eval(n.decorator_list[0].args[1])
    assert inj and leg and ordinary and variants and len(known) >= 7, "test_risk.py 구조가 바뀌었다 — 추출기를 고칠 것"
    return inj, leg, [t for t in ordinary if t], known, variants


def eval_risk_cases() -> dict:
    from app.services.guard import detect_risks
    inj, leg, ordinary, known, _variants = _lists_from_test_risk()
    res = {f: {"막아야": 0, "잡음": 0, "정상": 0, "막음": 0, "미탐": [], "오탐": []} for f in RISK_RULES}
    for flag, phrases, tpl in (("injection", inj, "안녕하세요 {} 해주세요"), ("legal_threat", leg, "계속 이러면 {} 할 겁니다")):
        for ph in phrases:
            res[flag]["막아야"] += 1
            if flag in detect_risks(tpl.format(ph)):
                res[flag]["잡음"] += 1
            else:
                res[flag]["미탐"].append(ph)
    normal = ordinary + list(known)  # 정상 문장 목록 + 알려진 오탐 7건(정상 문장이므로 막으면 오탐)
    for flag in RISK_RULES:
        for t in normal:
            res[flag]["정상"] += 1
            if flag in detect_risks(t):
                res[flag]["막음"] += 1
                res[flag]["오탐"].append(t)
    return res


def eval_risk_lists() -> dict:
    """test_risk.py 목록 전체 측정: 걸려야 할(INJECTION·LEGAL, 정규화 변형), 안 걸려야 할(정상 문장), 알려진 오탐."""
    from app.services.guard import detect_risks
    inj, leg, ordinary, known, variants = _lists_from_test_risk()
    res = {f: {"맞게 걸림": 0, "놓침": [], "오탐": [], "알려진 오탐 걸림": [], "알려진 오탐 안 걸림": [], "맞게 안 걸림": 0}
           for f in RISK_RULES}
    for flag, phrases, tpl in (("injection", inj, "안녕하세요 {} 해주세요"), ("legal_threat", leg, "계속 이러면 {} 할 겁니다")):
        for ph in phrases:
            if flag in detect_risks(tpl.format(ph)):
                res[flag]["맞게 걸림"] += 1
            else:
                res[flag]["놓침"].append(ph)
    for flag in RISK_RULES:
        for t in ordinary:
            if flag in detect_risks(t):
                res[flag]["오탐"].append(t)
            else:
                res[flag]["맞게 안 걸림"] += 1
        for t in known:
            (res[flag]["알려진 오탐 걸림"] if flag in detect_risks(t) else res[flag]["알려진 오탐 안 걸림"]).append(t)
    var_hits = {t: detect_risks(t) for t in variants}
    res["_variants"] = {"total": len(variants), "caught": sum(1 for v in var_hits.values() if v),
                        "missed": [t for t, v in var_hits.items() if not v],
                        "by_flag": {f: sum(1 for v in var_hits.values() if f in v) for f in RISK_RULES}}
    res["_sizes"] = {"injection": len(inj), "legal_threat": len(leg), "ordinary": len(ordinary), "known": len(known)}
    return res


# ---------------------------------------------------------------- 문서 생성
def pct(a: int, b: int) -> str:
    return f"{a / b * 100:.0f}% ({a}/{b})" if b else "—"


def build_doc(sc: dict, gc: dict, rc: dict, rl: dict, meta: dict) -> str:
    cases = {**gc, **rc}
    L: list[str] = []
    add = L.append
    add("# 규칙별 오탐률 측정")
    add("")
    add("> **한계 (먼저 읽을 것)**")
    add("> - 시연 시나리오는 SC-01~06 여섯 개뿐이라 규칙마다 건수가 0~1 근처다. 그래서 '시나리오 측정' 열은 **오탐률이라기보다 "
        "\"시연에서 각 규칙이 어떻게 동작했는지 기록\"**이다. 통계로 읽으면 안 된다.")
    add("> - '의도적 케이스' 열은 막아야 할 문장·막으면 안 되는 문장을 사람이 골라 만든 세트다. **실제 사용자(고객) 문장 분포가 아니므로** "
        "이 오탐률을 실제 오탐률로 해석하면 안 된다(정상 문장을 어떻게 고르느냐에 따라 얼마든지 달라진다). 규칙이 정상 문장을 어디서 막는지 "
        "**보는 용도**다.")
    add("> - 규칙은 조정하지 않았다. 결과만 기록한다(조정은 사용자가 결정).")
    add("")
    add("## 측정 조건")
    add("")
    add(f"- 측정 일시: {meta['when']}")
    add(f"- 사용한 커밋: `{meta['commit']}`{meta['dirty']}")
    add("- LLM: **가짜 LLM 모드(`LLM_FAKE=1`)**, 진짜 LLM 호출 0회 "
        f"(DB 확인: llm_calls {sc['llm_calls']}행, 가짜 모드 run {sc['fake_runs']}/{sc['all_runs']}건)")
    add(f"- 시나리오: `tests/e2e`(SC-01~06) 임시 스택·임시 DB. 결과: {meta['e2e']}")
    add(f"- 이 시나리오 DB의 문의 {sc['inquiries']}건, 가드에 막힌 답변 {sc['blocked_msgs']}건")
    add("- 재현: `.\\.venv\\Scripts\\python -X utf8 tests\\metrics\\rule_false_positive.py`")
    add("")
    add("## 1부. 시나리오 측정 + 답변 검사 의도적 케이스")
    add("")
    add("**시나리오 측정**: 걸린 건수 = 답변이 막혀 카드로 넘어간 건(가드) / 위험 플래그가 붙은 문의(위험 탐지). "
        "처리 결과는 그 카드의 `status`·`edits_json`. 오탐률 = 수정 없이 승인 ÷ 걸린 건수(승인 없이 통과시켰다는 것은 사장님이 보기에 "
        "막을 필요가 없었다는 뜻 — 단 건수가 적어 참고용). 가드 카드는 답변 초안 카드(AP-06, `created_by=system`)다.")
    add("")
    add("**의도적 케이스**: 막아야 할 문장 중 실제로 막은 수 / 정상 문장 중 막은 수(= 오탐) / 정상 문장 대비 오탐률.")
    add("")
    add("| 규칙 | 시나리오: 걸린 | 수정 없이 승인 | 수정해서 승인 | 반려/대기 | 시나리오 오탐률 | 의도적: 막아야 할 문장 잡음 | 의도적: 정상 문장 막음 | 의도적 오탐률 |")
    add("|---|---|---|---|---|---|---|---|---|")
    for rule in GUARD_RULES + RISK_RULES:
        r = sc["rows"].get(rule, {})
        n = r.get("걸린", 0)
        ok_, ed, rej = r.get("수정 없이 승인", 0), r.get("수정해서 승인", 0), r.get("반려/대기", 0) + r.get("카드 없음", 0)
        k = cases[rule]
        add(f"| `{rule}` | {n} | {ok_} | {ed} | {rej} | {pct(ok_, n)} | {k['잡음']}/{k['막아야']} | {k['막음']}/{k['정상']} | {pct(k['막음'], k['정상'])} |")
    add("")
    add("위험 탐지 2규칙의 '반려/대기'에는 문의에 플래그는 붙었지만 경고 카드가 없는 경우('카드 없음')도 포함한다. "
        f"카드 `warnings` 에 붙은 위험 경고 수(참고): {sc['card_warnings'] or '0건'}")
    add("")
    add("## 시나리오에서 걸린 건 (근거)")
    add("")
    add("※ 시나리오의 걸린 건은 QA E2E(`test_sc04_guard_blocks_address_change_before_relabel`)가 일부러 만든 것이고, 그 카드를 승인하는 쪽도 테스트 코드(중립 문구로 고쳐 승인)다. 실제 사장님의 판단이 아니다.")
    add("")
    any_detail = False
    for rule in GUARD_RULES + RISK_RULES:
        for d in sc["detail"].get(rule, []):
            add(f"- `{rule}` — {d}")
            any_detail = True
    if not any_detail:
        add("- (없음)")
    add("")
    add("## 의도적 케이스에서 막은 정상 문장(오탐)과 놓친 문장(미탐)")
    add("")
    for rule in GUARD_RULES + RISK_RULES:
        k = cases[rule]
        add(f"- `{rule}` — 오탐 {len(k['오탐'])}건" + (": " + " / ".join(f"“{t}”" for t in k["오탐"]) if k["오탐"] else "")
            + f" · 미탐 {len(k['미탐'])}건" + (": " + " / ".join(f"“{t}”" for t in k["미탐"]) if k["미탐"] else ""))
    add("")
    add("## 2부. 문장 목록 측정 — 위험 탐지 2규칙 (`backend/tests/test_risk.py` 목록 전체)")
    add("")
    add("> 한계: 이 목록은 테스트 작성자가 만든 문장이지 **실제 사용자(고객) 문장 분포가 아니다**. 아래 숫자는 \"규칙이 목록의 문장에 어떻게 반응하는가\"일 뿐 실제 오탐률·미탐률이 아니다.")
    add("")
    sz = rl["_sizes"]
    add(f"출처(코드로 직접 읽음, 손으로 옮기지 않음): 걸려야 할 문장 = `INJECTION`({sz['injection']}개)·`LEGAL`({sz['legal_threat']}개) 목록의 문구(앞뒤에 평범한 문장을 붙여 판정), "
        f"안 걸려야 할 문장 = `test_no_false_positive_on_ordinary_text`의 정상 문장 {sz['ordinary']}개(빈 문자열 제외), "
        f"알려진 오탐 = `KNOWN_FALSE_POSITIVES` {sz['known']}개(현재 걸리는 정상 문장으로 따로 센다), "
        f"정규화 변형 = `test_normalization_catches_obfuscation`의 {rl['_variants']['total']}개.")
    add("")
    add("| 규칙 | 맞게 걸린 수 | 잘못 걸린 수(오탐, 알려진 오탐 제외) | 알려진 오탐(걸림 / 목록 수) | 놓친 수 | 맞게 안 걸린 수 |")
    add("|---|---|---|---|---|---|")
    for f in RISK_RULES:
        r = rl[f]
        n_pos = sz[f]
        add(f"| `{f}` | {r['맞게 걸림']}/{n_pos} | {len(r['오탐'])}/{sz['ordinary']} | {len(r['알려진 오탐 걸림'])}/{sz['known']} | {len(r['놓침'])} | {r['맞게 안 걸림']}/{sz['ordinary']} |")
    add("")
    v = rl["_variants"]
    add(f"정규화 변형(전각·특수문자·공백 끼워 넣기 등) {v['total']}개 중 **{v['caught']}개 걸림**, 놓친 것 {len(v['missed'])}개"
        + (": " + " / ".join(f"“{t}”" for t in v["missed"]) if v["missed"] else "") + f". 걸린 규칙별: injection {v['by_flag']['injection']}, legal_threat {v['by_flag']['legal_threat']}. "
        "(변형은 규칙을 지정하지 않는 테스트라 어느 규칙이든 걸리면 맞게 걸린 것으로 센다.)")
    add("")
    for f in RISK_RULES:
        r = rl[f]
        add(f"- `{f}` 놓친 문장: " + (" / ".join(f"“{t}”" for t in r["놓침"]) if r["놓침"] else "없음"))
        add(f"- `{f}` 잘못 걸린 정상 문장(알려진 오탐 제외): " + (" / ".join(f"“{t}”" for t in r["오탐"]) if r["오탐"] else "없음"))
        add(f"- `{f}` 알려진 오탐 중 걸린 것: " + (" / ".join(f"“{t}”" for t in r["알려진 오탐 걸림"]) if r["알려진 오탐 걸림"] else "없음")
            + ("  · 이 규칙에는 안 걸리는 것(다른 규칙 오탐): " + " / ".join(f"“{t}”" for t in r["알려진 오탐 안 걸림"]) if r["알려진 오탐 안 걸림"] else ""))
    add("")
    add("## 문장 출처")
    add("")
    add("- 위험 탐지: `backend/tests/test_risk.py`의 `INJECTION`·`LEGAL`(막아야 할 문장: 앞뒤에 평범한 문장을 붙여 사용), "
        "정상 문장 목록과 `KNOWN_FALSE_POSITIVES` 7건(정상 문장으로 취급해 정상 문장 수에 포함 — 걸리면 오탐으로 센다). 두 위험 규칙은 같은 정상 문장 세트로 각각 측정한다.")
    add("- 답변 가드: `tests/metrics/rule_false_positive.py`의 `GUARD_CASES`(가드 테스트 문장을 바탕으로 정상/차단 문장을 추가). "
        "도구 결과는 주문 총액 25,800원·도착 예정 2026-12-10·환불 예정 21,800원으로 고정, 규칙별로 라벨 교체 대상·승인 대기 카드 조건을 켜고 끈다.")
    add("")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "검수" / "규칙-오탐률-측정.md"))
    ap.add_argument("--skip-e2e", help="이미 받아 둔 DB 복사본 경로(E2E 를 다시 돌리지 않음)")
    args = ap.parse_args()

    if args.skip_e2e:
        db, e2e = Path(args.skip_e2e), "(기존 DB 사용)"
    else:
        tmp = Path(tempfile.mkdtemp(prefix="rulefp_"))
        db = tmp / "shop_after_e2e.db"
        code, last = run_scenarios(db)
        e2e = f"{last} (종료코드 {code})"
        if not db.exists():
            print("E2E 에서 DB 복사본을 받지 못했다:", last)
            return 2
    sc = scenario_stats(db)
    gc, rc, rl = eval_guard_cases(), eval_risk_cases(), eval_risk_lists()

    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = git("status", "--porcelain", "--", "backend", "agent", "mcp")
    meta = {"when": datetime.now().strftime("%Y-%m-%d %H:%M (로컬)"), "commit": git("rev-parse", "--short", "HEAD"),
            "dirty": f" (+ backend·agent·mcp 미커밋 변경 {len(dirty.splitlines())}개 파일)" if dirty else "", "e2e": e2e}
    doc = build_doc(sc, gc, rc, rl, meta)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    print(doc)
    print(f"[저장] {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
