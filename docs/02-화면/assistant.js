/* 셀러 비서(A-04) 채팅 패널 — 화면 시안용 목 대화 (가짜 LLM 모드 흉내)
   - 대표·직원이 말로 시키는 에이전트. 조회는 바로 답하고, 상태를 바꾸는 요청(환불·교환·약속)은 승인 카드만 만든다.
   - 도구 이름: docs/01-설계/에이전트-구성.md A-04 절 기준 (TOOLS 표 한 곳에서 관리)
   - 대화는 localStorage(shopcs 상태의 chat)에 저장되어 화면을 옮겨도 이어진다. */
(function () {
  var M = window.Mock, A = M.API, I = M.icon;
  var el = document.getElementById('assistant');
  if (!el || !M) return;

  // A-04가 쓰는 도구 (에이전트-구성.md 7-5, MCP 프로필 assistant). 이름 → 화면 라벨
  var TOOLS = {
    page_context: '현재 페이지 확인',
    search_orders: '주문 검색', list_pending_approvals: '승인 대기 목록 조회', get_approval: '승인 카드 조회',
    list_delayed_shipments: '지연 배송 목록 조회', get_today_summary: '오늘 현황 요약', get_order: '주문 조회',
    get_shipment: '배송 조회', get_return_request: '반품 조회', check_return_eligibility: '반품 가능 여부 계산',
    get_inquiry: '문의 조회', create_approval: '승인 카드 생성'
  };
  // 시나리오.md SC-06 T1~T4 (대표가 패널에 입력하는 4줄). 예시 클릭 = 같은 문장을 보내 재생
  var EXAMPLES = [
    { text: '오늘 승인 대기 요약해줘', tag: 'T1' },
    { text: '이수아 고객 도마 반품 어디까지 됐어?', tag: 'T2' },
    { text: '지연 배송 있는지 봐줘', tag: 'T3' },
    { text: '이 고객한테 출고 늦어서 죄송하다고, 내일 오전에 출고한다고 답 보내줘', tag: 'T4 · 카드', ap: true, hint: '지연 주문 상세에서' }
  ];
  var LIMIT = 12; // ASSISTANT_DAILY_LIMIT

  var running = false, ctxOff = false;
  function chat() { return M.st().chat || { msgs: [] }; }
  function saveChat(c) { M.setSt({ chat: c }); }
  function used() { return chat().msgs.reduce(function (n, m) { return n + (m.llm || 0); }, 0); }
  function ctx() { return M.getContext() || {}; }
  function esc(s) { return M.esc(s); }
  function wait(m) { var h = Math.floor(m / 60), mm = m % 60; return h ? h + '시간 ' + mm + '분' : mm + '분'; }
  function nowLabel() { return M.fmt(M.nowIso()); }
  function lab(map, v) { return ((M.L[map] || {})[v] || [v])[0]; }
  // 페이지 맥락(LLM 호출 아님, backend가 미리 조회해 붙임 — 에이전트-구성 7-3)
  function ctxStep(cx) {
    if (!cx) return [];
    if (cx.order_no) { var o = A.getOrder(cx.order_no); if (o) return [{ tool: 'get_order', kind: 'context', label: '현재 페이지 확인 — 주문 ' + o.order_no, res: o.customer.name + ', ' + o.items.map(function (i) { return i.product_name + ' ×' + i.quantity; }).join(', ') + ', ' + M.won(o.total_amount) + ', 상태 ' + lab('order', o.status) + (o.shipped_at ? '' : ', 송장 없음') + ((o.inquiries || []).length ? '' : ', 연결된 문의 없음'), ms: 8 }]; }
    if (cx.approval_id) { var a = A.getApproval(cx.approval_id); if (a) return [{ tool: 'get_approval', kind: 'context', label: '현재 페이지 확인 — APV-' + a.id, res: a.kind + ' · ' + lab('approval', a.status), ms: 7 }]; }
    return [];
  }

  // ---------- 의도별 처리 (가짜 LLM 모드 7-10: 키워드로 턴을 골라 정해진 도구 순서·답변·버튼) ----------
  function hApprovals() { // T1: 사전 조회 list_pending_approvals → get_approval(가장 오래된 카드) · LLM 2
    var items = A.listApprovals('pending').items.slice().sort(function (a, b) { return b.waiting_minutes - a.waiting_minutes; });
    var top = items[0];
    var steps = [{ tool: 'list_pending_approvals', kind: 'context', label: '승인 대기 카드 목록 조회', res: items.length + '건' + (top ? ': ' + items.map(function (a) { return a.kind + ' ' + a.customer.name + ' 대기 ' + wait(a.waiting_minutes); }).join(' / ') : ''), ms: 18 }];
    if (!items.length) return { llm: 1, steps: steps, text: '지금 승인 대기 카드는 <b>없어요</b>.', actions: [{ label: '승인 대기 화면', href: 'approvals.html' }] };
    var full = A.getApproval(top.id);
    var hole = /\[[^\]]*입력\]/.test(full.draft_reply);
    steps.push({ tool: 'get_approval', label: '승인 카드 상세 조회', res: 'APV-' + top.id + ' ' + full.title + (hole ? ' · 초안의 [ ] 칸 비어 있음' : '') + ' · 약속 ' + ((full.action.promises || []).map(function (x) { return x.type; }).join(',') || '-'), ms: 11 });
    var text = '지금 승인 대기는 <b>' + items.length + '건</b>이에요.<ul>' + items.map(function (a, i) {
      var extra = '';
      if (i === 0 && a.id === 7) extra = ' — 아카시아 원목 도마 L <b>20개</b> 단체 주문, 고객은 15% 할인 희망. 답변 초안의 <b>단가·합계 칸이 비어 있어</b> 금액을 넣고 승인해야 발송돼요.';
      else if (i === 0 && hole) extra = ' — 답변 초안에 비어 있는 칸이 있어요.';
      return '<li><b>' + a.kind + ' ' + esc(a.title) + '</b> · ' + esc(a.customer.name) + (a.created_by === 'assistant' ? ' <span class="badge b-purple">비서 요청</span>' : '') + extra + ' · <span style="color:' + (a.waiting_minutes >= 240 ? 'var(--red)' : 'inherit') + '"><b>' + wait(a.waiting_minutes) + '</b>째 대기</span></li>';
    }).join('') + '</ul>' + (A.me().role === 'owner' ? '' : '승인은 대표(owner)만 할 수 있어요.');
    var acts = [{ label: '승인 카드 열기 (APV-' + top.id + ')', href: 'approvals.html?id=' + top.id, main: true }];
    if (top.inquiry_id) acts.push({ label: '문의 #' + top.inquiry_id + ' 보기', href: 'inquiries.html?id=' + top.inquiry_id });
    return { llm: 2, steps: steps, text: text, actions: acts };
  }

  function hReturn(cx) { // T2: search_orders → get_return_request · LLM 3(턴 상한)
    var no = 'ORD-20261204-0031';
    var o = A.getOrder(no);
    var r = (o.returns || [])[0];
    var ap = A.listApprovals().items.filter(function (a) { return a.order_no === no && a.kind === 'AP-01'; })[0];
    var steps = cx && cx.order_no === no ? ctxStep(cx) : [{ tool: 'search_orders', label: '주문 검색(고객명 "이수아")', res: '1건: ' + no + ' 아카시아 원목 도마 L, ' + lab('order', o.status) + ' ' + M.fmt(o.delivered_at).slice(0, 5) + ', 반품 진행 중', ms: 21 }];
    steps.push({ tool: 'get_return_request', label: '반품 진행 상황 조회', res: r.return_no + ' · ' + M.REASON[r.reason] + ' · ' + lab('ret', r.status) + (r.fee_payer ? ' · 배송비 ' + M.PAYER[r.fee_payer] + ' 부담' : '') + (r.pickup_date ? ' · 회수 예정 ' + M.fmtDate(r.pickup_date) : ''), ms: 13 });
    var text;
    if (r.status === 'pending_approval') {
      text = '이수아 고객 주문 <b>' + no + '</b>(아카시아 원목 도마 L) 반품은 <b>대표 승인 대기</b>예요.<ul><li>불량 주장(사진 첨부) · 수령 후 2일</li><li>AP-01 카드가 <b>' + wait(ap.waiting_minutes) + '</b>째 대기 중 (기본 부담: 판매자)</li><li>고객에게는 접수 안내만 보냈어요.</li></ul>';
    } else if (r.status === 'rejected') {
      text = '이수아 고객 반품은 대표님이 <b>반려</b>했어요. 문의 #2는 사람 처리로 넘어갔어요.';
    } else {
      text = '이수아 고객 주문 <b>' + no + '</b>(아카시아 원목 도마 L) 반품은 <b>' + lab('ret', r.status) + '</b>예요.<ul>' +
        (ap && ap.decided_at ? '<li>' + M.fmt(ap.decided_at).slice(-5) + ' 대표님 승인으로 <b>' + M.REASON[r.reason] + ' 반품 확정, 반품 배송비 ' + (M.PAYER[r.fee_payer] || '-') + ' 부담</b></li>' : '') +
        (r.pickup_date ? '<li>한빛택배 방문 회수 예정 <b>' + M.fmtDate(r.pickup_date) + '</b></li>' : '') +
        '<li>다음 단계: 회수품 도착 → 검수 입력 → 환불 승인 카드(AP-03)가 자동으로 생겨요.</li></ul>';
    }
    var acts = [];
    if (r.status === 'pending_approval') acts.push({ label: '승인 카드 열기 (APV-' + ap.id + ')', href: 'approvals.html?id=' + ap.id, main: true });
    acts.push({ label: '반품 건 보기 (' + r.return_no + ')', href: 'returns.html', main: !acts.length });
    acts.push({ label: '주문 상세 (' + no + ')', href: 'order-detail.html?no=' + no });
    return { llm: 3, steps: steps, text: text, actions: acts };
  }

  function hDelay() { // T3: 사전 조회 list_delayed_shipments · LLM 1
    var steps = [{ tool: 'list_delayed_shipments', kind: 'context', label: '지연 배송 목록 조회', res: '2건: ① ORD-20261204-0052 문하준 미출고 3영업일째(규칙 ① 2영업일 초과) ② ORD-20261207-0071 배지안 대전HUB 12/08 09:30 이후 30시간 40분 정체(규칙 ② 24시간)', ms: 19 }];
    var text = '지연 배송은 <b>2건</b>이에요.<ol style="margin:6px 0 2px;padding-left:18px">' +
      '<li><b>미출고</b> — 문하준 고객 <b>ORD-20261204-0052</b>(아카시아 원목 도마 L). 12/04(금) 결제 후 3영업일째 출고되지 않았어요. 출고 목록에서 빠졌을 수 있어요.</li>' +
      '<li><b>위치 정체</b> — 배지안 고객 <b>ORD-20261207-0071</b>(무광 세라믹 머그 2개). 12/08 09:30 대전HUB 하차 이후 30시간 넘게 이동이 없어요. 택배사 확인이 필요해요.</li></ol>';
    return { llm: 1, steps: steps, text: text, actions: [{ label: '주문 상세 (ORD-20261204-0052)', href: 'order-detail.html?no=ORD-20261204-0052', main: true }, { label: '주문 상세 (ORD-20261207-0071)', href: 'order-detail.html?no=ORD-20261207-0071' }] };
  }

  function hCard(req, cx) { // T4: 맥락 get_order → create_approval(AP-06, origin assistant) · LLM 2
    if (!cx || !cx.order_no) // 대상 특정 불가(7-9): 후보를 버튼으로
      return { llm: 1, steps: [], text: '어느 주문 고객인지 알 수 없어요. 주문 상세 화면에서 다시 말씀해 주시거나 아래에서 골라 주세요. <small class="muted">(카드는 만들지 않았어요)</small>', actions: [{ label: '주문 상세 (ORD-20261204-0052)', href: 'order-detail.html?no=ORD-20261204-0052', main: true }, { label: '주문 상세 (ORD-20261207-0071)', href: 'order-detail.html?no=ORD-20261207-0071' }] };
    var o = A.getOrder(cx.order_no); var u = A.me();
    var list = M.st().chatApprovals || [];
    var ex = list.filter(function (x) { var a = A.getApproval(x.id); return x.order_no === o.order_no && a && a.status === 'pending'; })[0];
    var id;
    var body = o.customer.name + ' 고객님, 주문하신 ' + o.items[0].product_name + '의 출고가 저희 실수로 늦어졌습니다. 정말 죄송합니다. 12/10(목) 오전에 출고하고 송장번호를 다시 안내드리겠습니다.';
    if (ex) id = ex.id;
    else { id = 100 + list.length + 1; list.push({ id: id, order_no: o.order_no, body: body, request: req, by_name: u.name, by_role: u.role, created_at: M.nowIso() }); M.setSt({ chatApprovals: list }); }
    var steps = ctxStep(cx);
    steps.push({ tool: 'create_approval', label: '승인 카드 초안 만들기(AP-06)', res: 'APV-' + id + (ex ? ' 반환(existing: 같은 주문의 대기 카드)' : ' 새 카드 pending · origin: assistant · 요청자 ' + u.name + ' · 약속 {date: "12/10(목) 오전 출고"}'), ms: 26 });
    var text = '<b class="k">고객 안내 문구를 승인 카드(AP-06)로 만들었습니다.</b> 대표님이 카드에서 승인하면 발송됩니다.<ul>' +
      '<li>약속 항목: <b>12/10(목) 오전 출고</b></li><li>주문은 아직 <b>' + lab('order', o.status) + '</b> 상태예요. 출고 처리는 당일 출고 화면에서 해 주세요.</li>' +
      (u.role === 'owner' ? '' : '<li>직원 요청으로 표시돼요. 승인은 대표(owner)만 할 수 있어요.</li>') + '</ul>';
    return { kind: 'approval', llm: 2, steps: steps, text: text, actions: [{ label: '승인 카드 열기 (APV-' + id + ')', href: 'approvals.html?id=' + id, main: true }, { label: '당일 출고 화면', href: 'shipping-today.html' }] };
  }

  function hContext(cx) {
    var st0 = ctxStep(cx);
    if (cx.order_no) {
      var o = A.getOrder(cx.order_no);
      if (o) {
        var steps = st0.concat([{ tool: 'get_return_request', label: '반품 진행 상황 조회', res: (o.returns || []).length ? (o.returns || []).map(function (r) { return r.return_no + ' ' + lab('ret', r.status); }).join(', ') : '반품 없음', ms: 9 }]);
        var text = '<b>' + o.order_no + '</b> 요약이에요.<ul><li>' + esc(M.mask(o.customer.name)) + ' · ' + o.items.map(function (i) { return esc(i.product_name) + ' ×' + i.quantity; }).join(', ') + '</li><li>상태 <b>' + lab('order', o.status) + '</b> · 결제 ' + M.won(o.total_amount) + '</li>' +
          ((o.inquiries || []).length ? '<li>연결 문의 ' + o.inquiries.map(function (q) { return '#' + q.id; }).join(', ') + '</li>' : '') + (o.relabel_required ? '<li style="color:var(--red)">라벨 교체 필요 (17:00 집하 전)</li>' : '') + '</ul>';
        var acts = [{ label: '주문 상세 (' + o.order_no + ')', href: 'order-detail.html?no=' + o.order_no, main: true }];
        if ((o.inquiries || []).length) acts.push({ label: '문의 #' + o.inquiries[0].id + ' 보기', href: 'inquiries.html?id=' + o.inquiries[0].id });
        return { llm: 1, steps: steps, text: text, actions: acts };
      }
    }
    if (cx.approval_id) {
      var a = A.getApproval(cx.approval_id);
      return { llm: 1, steps: st0, text: '<b>APV-' + a.id + ' ' + a.kind + '</b> ' + esc(a.title) + '<br>' + esc(a.summary), actions: [{ label: '승인 카드 열기', href: 'approvals.html?id=' + a.id, main: true }] };
    }
    return null;
  }

  // 우선순위(7-10): 카드 요청 표현 > 반품 > 지연 > 승인 대기
  function route(text, cx) {
    var t = text.replace(/\s/g, '');
    if (/처리해|만들어|올려|환불해|교환해|답해|답보내|보내줘/.test(t)) return hCard(text, cx);
    if (/반품|이수아|도마/.test(t)) return hReturn(cx);
    if (/지연|늦/.test(t)) return hDelay();
    if (/승인|대기/.test(t) && !/이(주문|카드|문의)|현재/.test(t)) return hApprovals();
    var c = cx && hContext(cx);
    if (c) return c;
    return { llm: 1, steps: [], text: '이해하지 못했습니다. 셀러 비서는 CS 관련 조회(승인 대기·반품·지연 배송·주문)를 돕고, 바꾸는 일은 승인 카드로 만듭니다. 아래 예시를 눌러 보세요.', actions: [] };
  }

  // ---------- 그리기 ----------
  // 단계 표시: step 이벤트(7-4). total은 지금까지 요청된 도구 수라 진행 중에는 n/n으로 늘어난다
  function toolsHtml(m, upto, runIdx) {
    if (!m.steps.length) return '';
    var done = runIdx === undefined;
    var shown = done ? m.steps : m.steps.slice(0, runIdx + 1);
    var n = shown.length;
    var cur = shown[n - 1];
    var head = done ? '도구 실행 완료' : '도구 실행 중 ' + n + '/' + n + ' 단계 — ' + (cur.label || TOOLS[cur.tool]);
    return '<div class="tools"><div class="tools-h">' + I('tool') + '<span class="grow">' + head + '</span>' + (done ? '<small class="muted">' + n + ' / ' + n + ' 단계</small>' : '') + '</div><ol>' +
      shown.map(function (s, i) {
        var stt = done || i < runIdx ? 'done' : 'run';
        return '<li class="' + stt + '"><span class="st">' + (stt === 'done' ? I('ok') : '') + '</span><span class="tn">' + esc(s.label || TOOLS[s.tool] || s.tool) + '<code>' + s.tool + '</code>' + (s.kind === 'context' ? '<code>사전 조회 · LLM 아님</code>' : '') + '</span><span class="ms">' + (stt === 'done' ? (s.ms / 100).toFixed(2) + 's' : '') + '</span>' +
          (stt === 'done' ? '<span class="res">' + esc(s.res) + '</span>' : '<span class="res muted">실행 중…</span>') + '</li>';
      }).join('') + '</ol>' + (done ? '<div class="tools-f">LLM ' + (m.llm || 0) + '회 · 도구 ' + m.steps.length + '회 · 남은 비서 호출 ' + Math.max(0, LIMIT - (m.usedAfter || 0)) + '/' + LIMIT + '</div>' : '') + '</div>';
  }
  function botHtml(m, runIdx) {
    var h = '<div class="as-row"><span class="as-ava sm">' + I('spark') + '</span><div class="as-col">' + toolsHtml(m, 0, runIdx);
    if (runIdx === undefined) {
      h += '<div class="bubble' + (m.kind === 'approval' ? ' approval' : '') + '">' + m.text + '</div>';
      if (m.actions && m.actions.length) h += '<div class="quick">' + m.actions.map(function (a) { return '<a href="' + a.href + '" class="' + (a.main ? 'main-act' : '') + '">' + esc(a.label) + '</a>'; }).join('') + '</div>';
    }
    return h + '</div></div>';
  }
  function userHtml(m) {
    return '<div class="as-row me"><div class="bubble">' + esc(m.text) + '</div></div><div class="me-meta">' + esc(m.at) + (m.ctx ? ' · @' + esc(m.ctx) : '') + '</div>';
  }
  function ctxLabel() { var c = ctx(); return '현재 페이지: ' + (c.page || '') + (c.label ? ' · ' + c.label : ''); }
  function suggestHtml() {
    var c = ctx(); var ex = EXAMPLES.slice();
    if (c.order_no) ex.unshift({ text: '이 주문 요약해줘', tag: '현재 페이지' });
    return '<div class="as-suggest"><small class="muted">예시 요청 — 눌러서 재생</small>' + ex.map(function (e) {
      return '<button data-q="' + esc(e.text) + '">' + I(e.ap ? 'check' : 'msg') + '<span>' + esc(e.text) + (e.hint ? ' <small class="muted">(' + e.hint + ')</small>' : '') + '</span><span class="tag' + (e.ap ? ' ap' : '') + '">' + e.tag + '</span></button>';
    }).join('') + '</div>';
  }
  function draw() {
    var c = chat(); var u = A.me(); var dash = A.dashboard();
    el.innerHTML = '<div class="as-head"><span class="as-ava">' + I('spark') + '</span><div class="grow"><b>셀러 비서</b> <span class="badge b-purple">A-04</span>' +
      '<small class="muted"><i></i>온라인 · ' + (dash.agent.fake_mode ? '가짜 LLM 모드' : '무료 모델') + '</small></div>' +
      '<button id="asClear" title="대화 지우기">' + I('reset') + '</button><button id="asClose" title="패널 접기">' + I('x') + '</button></div>' +
      '<div class="as-body" id="asBody"><div class="as-day">' + esc(nowLabel()) + '</div>' +
      '<div class="as-row"><span class="as-ava sm">' + I('spark') + '</span><div class="as-col"><div class="bubble">안녕하세요 ' + esc(u.name) + '님, 셀러 비서예요.<br>승인 대기·반품·배송 상황을 바로 찾아 드리고, 환불·교환·약속처럼 되돌리기 어려운 일은 <b>승인 카드</b>로 만들어 둘게요.</div></div></div>' +
      c.msgs.map(function (m) { return m.role === 'user' ? userHtml(m) : botHtml(m); }).join('') +
      '<div id="asLive"></div>' + suggestHtml() + '</div>' +
      '<div class="as-input"><textarea id="asText" rows="2" placeholder="셀러 비서에게 시켜 보세요… (Enter 보내기)"></textarea>' +
      '<div class="row"><span class="ctx-chip' + (ctxOff ? ' off' : '') + '" title="질문에 자동으로 붙는 맥락">@<span>' + esc(ctxLabel()) + '</span><button id="ctxX" title="' + (ctxOff ? '맥락 다시 붙이기' : '맥락 빼기') + '">' + (ctxOff ? '+' : '×') + '</button></span>' +
      '<button class="send" id="asSend" title="보내기">' + I('send') + '</button></div></div>' +
      '<div class="as-foot">오늘 남은 비서 호출 <b>' + Math.max(0, LIMIT - used()) + '/' + LIMIT + '</b> · 금액·환불·약속은 승인 카드에서 확인하세요.</div>';
    var body = document.getElementById('asBody'); body.scrollTop = body.scrollHeight;
    Array.prototype.forEach.call(el.querySelectorAll('.as-suggest button'), function (b) { b.onclick = function () { ask(b.dataset.q); }; });
    document.getElementById('asSend').onclick = function () { var t = document.getElementById('asText').value.trim(); if (t) ask(t); };
    document.getElementById('asText').onkeydown = function (e) { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); var t = this.value.trim(); if (t) ask(t); } };
    document.getElementById('ctxX').onclick = function () { ctxOff = !ctxOff; draw(); };
    document.getElementById('asClear').onclick = function () { if (!running) { saveChat({ msgs: [] }); draw(); } };
    document.getElementById('asClose').onclick = function () { M.closeAssistant(); };
  }

  function ask(text) {
    if (running) return;
    running = true;
    var cx = ctxOff ? null : ctx();
    var c = chat();
    var um = { role: 'user', text: text, at: nowLabel().replace(/^.*\) /, ''), ctx: cx && cx.label ? cx.label : null };
    c.msgs.push(um); saveChat(c); draw();
    var r = route(text, cx);
    var bm = { role: 'bot', steps: r.steps, text: r.text, actions: r.actions, kind: r.kind || 'read', llm: r.llm || 0 }; bm.usedAfter = used() + bm.llm;
    var live = document.getElementById('asLive'); var body = document.getElementById('asBody');
    document.getElementById('asSend').disabled = true;
    var i = 0;
    function tick() {
      if (i < bm.steps.length) { live.innerHTML = botHtml(bm, i); live.scrollIntoView({ block: 'end' }); i++; setTimeout(tick, 650); return; }
      var c2 = chat(); c2.msgs.push(bm); saveChat(c2); running = false; draw();
      if (bm.kind === 'approval') { M.toast('승인 카드가 준비됐습니다. 승인 대기에서 확인하세요.'); }
    }
    tick();
  }

  window.Assistant = { onContext: function () { if (!running) draw(); }, ask: ask };
  draw();
})();
