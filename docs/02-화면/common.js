/* shop-cs-agent 화면 시안 공통 스크립트
 * - 목 데이터: 시나리오 시드(SD-xx)를 api-spec.md 응답 형식(필드 이름) 그대로 만든다.
 * - 상태: 승인 결정·검수·라벨 교체·시계 등 클릭 결과를 localStorage에 저장해 화면 간에 이어지게 한다.
 * - 레이아웃: 왼쪽 메뉴 + 상단 바(가상 시계, 로그인 사용자)를 모든 화면에 붙인다.
 * 실제 구현(frontend/)에서는 이 파일의 API 함수 이름이 src/api 레이어의 함수 이름이 된다.
 */
(function () {
  'use strict';

  // ---------- 저장소 ----------
  var KEY = 'shopcs_mock_v1';
  var mem = {};
  function load() { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return mem; } }
  function save(s) { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) { mem = s; } }
  function st() { return load(); }
  function setSt(patch) { var s = load(); for (var k in patch) s[k] = patch[k]; save(s); return s; }
  function resetSt() { try { localStorage.removeItem(KEY); } catch (e) {} mem = {}; }

  // ---------- 시각 ----------
  var H9 = 9 * 3600 * 1000;
  var WD = ['일', '월', '화', '수', '목', '금', '토'];
  var WD_EN = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];
  function T(s) { return s + '+09:00'; }
  function parse(iso) { return new Date(iso).getTime(); }
  function kst(ms) { return new Date(ms + H9); } // getUTC*로 읽는다
  function p2(n) { return (n < 10 ? '0' : '') + n; }
  function toIso(ms) { var d = kst(ms); return d.getUTCFullYear() + '-' + p2(d.getUTCMonth() + 1) + '-' + p2(d.getUTCDate()) + 'T' + p2(d.getUTCHours()) + ':' + p2(d.getUTCMinutes()) + ':' + p2(d.getUTCSeconds()) + '+09:00'; }
  function fmt(iso, withSec) {
    if (!iso) return '-';
    var d = kst(parse(iso));
    return p2(d.getUTCMonth() + 1) + '/' + p2(d.getUTCDate()) + '(' + WD[d.getUTCDay()] + ') ' + p2(d.getUTCHours()) + ':' + p2(d.getUTCMinutes()) + (withSec ? ':' + p2(d.getUTCSeconds()) : '');
  }
  function fmtDate(ymd) { if (!ymd) return '-'; var d = kst(parse(ymd + 'T00:00:00+09:00')); return p2(d.getUTCMonth() + 1) + '/' + p2(d.getUTCDate()) + '(' + WD[d.getUTCDay()] + ')'; }
  function won(n) { if (n === null || n === undefined) return '-'; return (n < 0 ? '−' : '') + Math.abs(n).toLocaleString('ko-KR') + '원'; }

  function nowMs() { var s = st(); return Date.now() + (s.clockOffsetMs || 0); }
  function nowIso() { return toIso(nowMs()); }

  // ---------- 화면 표기 ----------
  var L = {
    inquiry: { received: ['접수', 'b-gray'], processing: ['에이전트 처리 중', 'b-blue'], answered: ['답변 완료', 'b-green'], in_progress: ['후속 진행 중', 'b-purple'], awaiting_approval: ['승인 대기', 'b-amber'], needs_human: ['사람 확인 필요', 'b-red'], closed: ['종료', 'b-dark'] },
    approval: { pending: ['승인 대기', 'b-amber'], approved: ['승인·실행됨', 'b-green'], rejected: ['반려', 'b-gray'], stale: ['상태 변경됨', 'b-red'], failed: ['실행 실패', 'b-red'] },
    order: { paid: ['결제완료', 'b-gray'], preparing: ['발송준비', 'b-blue'], packed: ['포장완료', 'b-purple'], shipped: ['발송', 'b-blue'], delivered: ['배송완료', 'b-green'], cancelled: ['취소', 'b-red'] },
    ret: { pending_approval: ['승인 대기', 'b-amber'], requested: ['접수', 'b-gray'], pickup_scheduled: ['회수 대기', 'b-blue'], picked_up: ['회수 완료(검수 대기)', 'b-purple'], inspected: ['검수 완료(사람 판단)', 'b-red'], refund_pending: ['환불 대기', 'b-amber'], completed: ['완료', 'b-green'], rejected: ['반려', 'b-gray'], cancelled: ['취소', 'b-gray'] },
    run: { queued: ['대기', 'b-gray'], running: ['실행 중', 'b-blue'], succeeded: ['성공', 'b-green'], failed: ['실패', 'b-red'], skipped: ['건너뜀', 'b-amber'] },
    severity: { info: ['정보', 'b-blue'], warn: ['주의', 'b-amber'], critical: ['긴급', 'b-red'] }
  };
  var CHANNEL = { talktalk: '네이버 톡톡', qna: 'Q&A·판매자센터', phone: '전화', sms: '문자' };
  var QTYPE = { 'Q-01': '배송조회', 'Q-02': '교환·반품', 'Q-03': '환불', 'Q-04': '상품문의', 'Q-05': '주소변경', 'Q-06': '취소', 'Q-07': '기타' };
  var APKIND = { 'AP-01': '불량 판정·배송비 부담', 'AP-02': '교환 승인', 'AP-03': '환불 실행', 'AP-04': '발송 후 취소→반품', 'AP-05': '발송 후 주소 변경', 'AP-06': '금액·일정 약속 답변' };
  var REASON = { change_of_mind: '단순 변심', defective: '불량', damaged: '파손', wrong_item: '오배송', unclear: '애매' };
  var PAYER = { seller: '판매자', customer: '고객' };
  var ACTOR = { agent: 'A-01 에이전트', assistant: 'A-04 셀러 비서', seller: '셀러', executor: 'A-02 실행기', monitor: 'A-03 감시기', system: '시스템' };
  var TOOL_KO = {
    find_orders: '주문 찾기', get_order: '주문 조회', get_shipment: '배송 조회', get_product: '상품 조회', search_product_faq: 'FAQ 검색',
    get_return_request: '반품 조회', check_return_eligibility: '반품 가능 여부 계산', calc_refund_amount: '환불 금액 계산',
    update_shipping_address: '배송지 변경', cancel_order: '주문 취소', create_return_request: '반품 접수', schedule_pickup: '회수 접수',
    create_approval: '승인 카드 생성', send_reply: '고객 답변 발송', send_sms: '문자 발송', notify_seller: '셀러 알림',
    add_inquiry_log: '이력 메모', set_inquiry_status: '문의 상태 변경'
  };
  var TOOL_KIND = {
    find_orders: '조회', get_order: '조회', get_shipment: '조회', get_product: '조회', search_product_faq: '조회', get_return_request: '조회',
    check_return_eligibility: '계산', calc_refund_amount: '계산', update_shipping_address: '변경', cancel_order: '변경', create_return_request: '변경',
    schedule_pickup: '변경', create_approval: '승인 초안', send_reply: '알림', send_sms: '알림', notify_seller: '알림', add_inquiry_log: '기록', set_inquiry_status: '기록'
  };
  var EXEC_ONLY = ['confirm_return', 'confirm_exchange', 'execute_refund', 'convert_cancel_to_return', 'request_carrier_address_change'];
  function badge(map, v) { var x = (L[map] || {})[v] || [v, 'b-gray']; return '<span class="badge ' + x[1] + '">' + x[0] + '</span>'; }
  function mask(name) { if (!name) return ''; if (name.length <= 2) return name[0] + '*'; return name[0] + '*'.repeat(name.length - 2) + name[name.length - 1]; }
  function esc(s) { return String(s === null || s === undefined ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }

  // ---------- 시드 (시나리오 8장 SD-xx) ----------
  var CUSTOMERS = [
    { id: 101, customer_code: 'C-101', name: '김도윤', phone: '010-0000-**01', talktalk_id: 'tt_c101', store_account_id: null, order_count: 1 },
    { id: 102, customer_code: 'C-102', name: '이수아', phone: '010-0000-**02', talktalk_id: 'tt_c102', store_account_id: null, order_count: 1 },
    { id: 103, customer_code: 'C-103', name: '박준호', phone: '010-0000-**03', talktalk_id: null, store_account_id: 'st_c103', order_count: 1 },
    { id: 104, customer_code: 'C-104', name: '최하린', phone: '010-0000-**04', talktalk_id: 'tt_c104', store_account_id: null, order_count: 1 },
    { id: 105, customer_code: 'C-105', name: '정민서', phone: '010-0000-**05', talktalk_id: null, store_account_id: 'st_c105', order_count: 1 },
    // SC-06 배경 시드 (시나리오.md 8장 SD-06~08)
    { id: 106, customer_code: 'C-106', name: '오세린', phone: '010-0000-**06', talktalk_id: 'tt_c106', store_account_id: null, order_count: 0 },
    { id: 107, customer_code: 'C-107', name: '문하준', phone: '010-0000-**07', talktalk_id: null, store_account_id: 'st_c107', order_count: 1 },
    { id: 108, customer_code: 'C-108', name: '배지안', phone: '010-0000-**08', talktalk_id: null, store_account_id: 'st_c108', order_count: 1 }
  ];
  function cust(id) { for (var i = 0; i < CUSTOMERS.length; i++) if (CUSTOMERS[i].id === id) return CUSTOMERS[i]; return null; }
  function cref(id) { var c = cust(id); return { id: c.id, name: c.name }; }

  var OLD_ADDR_0044 = { name: '최하린', phone: '010-0000-**04', zip: '06000', address1: '서울 ○○구 ○○대로 100', address2: '7층 (회사)' };
  var NEW_ADDR_0044 = { name: '최하린', phone: '010-0000-**04', zip: '10000', address1: '경기도 ○○시 ○○로 12', address2: '101동 1203호' };

  function baseOrders() {
    return [
      { order_no: 'ORD-20261210-0087', status: 'shipped', customer: cref(101),
        items: [{ order_item_id: 871, product_id: 10, option_id: 101, product_name: '원목 손잡이 세라믹 식기 4인 세트', option_name: '기본', unit_price: 42000, quantity: 1, line_total: 42000 }],
        items_total: 42000, shipping_fee: 0, remote_area_fee: 0, total_amount: 42000,
        recipient: { name: '김도윤', phone: '010-0000-**01', zip: '04000', address1: '서울 ○○구 ○○로 45', address2: '302호' },
        is_remote_area: false, relabel_required: false,
        paid_at: T('2026-12-10T17:20:00'), packed_at: T('2026-12-11T11:30:00'), shipped_at: T('2026-12-11T17:00:00'), delivered_at: null, cancelled_at: null,
        shipment: { carrier: '한빛택배', tracking_no: 'HB-6120-4471-0087', status: 'in_transit', current_location: '옥천HUB', last_event_at: T('2026-12-11T21:05:00'), estimated_delivery_date: '2026-12-12', address_change_status: 'none',
          events: [{ occurred_at: T('2026-12-11T17:00:00'), location: '경기광주 터미널', description: '집하' }, { occurred_at: T('2026-12-11T21:05:00'), location: '옥천HUB', description: '간선 상차' }] } },
      { order_no: 'ORD-20261204-0031', status: 'delivered', customer: cref(102),
        items: [{ order_item_id: 311, product_id: 11, option_id: 111, product_name: '아카시아 원목 도마 L', option_name: 'L', unit_price: 32000, quantity: 1, line_total: 32000 }],
        items_total: 32000, shipping_fee: 0, remote_area_fee: 0, total_amount: 32000,
        recipient: { name: '이수아', phone: '010-0000-**02', zip: '03000', address1: '서울 ○○구 ○○길 8', address2: '' },
        is_remote_area: false, relabel_required: false,
        paid_at: T('2026-12-04T09:40:00'), packed_at: T('2026-12-04T14:10:00'), shipped_at: T('2026-12-04T17:00:00'), delivered_at: T('2026-12-07T14:10:00'), cancelled_at: null,
        shipment: { carrier: '한빛택배', tracking_no: 'HB-6120-4471-0031', status: 'delivered', current_location: '서울○○ 대리점', last_event_at: T('2026-12-07T14:10:00'), estimated_delivery_date: '2026-12-07', address_change_status: 'none',
          events: [{ occurred_at: T('2026-12-04T17:00:00'), location: '경기광주 터미널', description: '집하' }, { occurred_at: T('2026-12-07T14:10:00'), location: '서울○○ 대리점', description: '배송완료' }] } },
      { order_no: 'ORD-20261201-0012', status: 'delivered', customer: cref(103),
        items: [
          { order_item_id: 221, product_id: 12, option_id: 121, product_name: '모던 사각 밀폐용기 5종 세트', option_name: '기본', unit_price: 19000, quantity: 1, line_total: 19000 },
          { order_item_id: 222, product_id: 13, option_id: 131, product_name: '스테인리스 수저통', option_name: '기본', unit_price: 12000, quantity: 1, line_total: 12000 }],
        items_total: 31000, shipping_fee: 0, remote_area_fee: 0, total_amount: 31000,
        recipient: { name: '박준호', phone: '010-0000-**03', zip: '05000', address1: '서울 ○○구 ○○로 77', address2: '1102호' },
        is_remote_area: false, relabel_required: false,
        paid_at: T('2026-12-01T13:05:00'), packed_at: T('2026-12-02T11:00:00'), shipped_at: T('2026-12-02T17:00:00'), delivered_at: T('2026-12-03T15:20:00'), cancelled_at: null,
        shipment: { carrier: '한빛택배', tracking_no: 'HB-6120-4471-0012', status: 'delivered', current_location: '서울○○ 대리점', last_event_at: T('2026-12-03T15:20:00'), estimated_delivery_date: '2026-12-03', address_change_status: 'none',
          events: [{ occurred_at: T('2026-12-02T17:00:00'), location: '경기광주 터미널', description: '집하' }, { occurred_at: T('2026-12-03T15:20:00'), location: '서울○○ 대리점', description: '배송완료' }] } },
      { order_no: 'ORD-20261209-0044', status: 'packed', customer: cref(104),
        items: [{ order_item_id: 441, product_id: 14, option_id: 141, product_name: '무광 세라믹 머그', option_name: '아이보리', unit_price: 11000, quantity: 2, line_total: 22000 }],
        items_total: 22000, shipping_fee: 3000, remote_area_fee: 0, total_amount: 25000,
        recipient: NEW_ADDR_0044,
        is_remote_area: false, relabel_required: true,
        paid_at: T('2026-12-09T09:12:00'), packed_at: T('2026-12-09T14:20:00'), shipped_at: null, delivered_at: null, cancelled_at: null,
        shipment: { carrier: '한빛택배', tracking_no: 'HB-6120-4471-0144', status: 'ready', current_location: '새벽살림상점 출고장', last_event_at: T('2026-12-09T14:20:00'), estimated_delivery_date: null, address_change_status: 'none',
          events: [{ occurred_at: T('2026-12-09T14:20:00'), location: '새벽살림상점 출고장', description: '송장 출력·라벨 부착 (17:00 집하 대기)' }] } },
      { order_no: 'ORD-20261120-0058', status: 'delivered', customer: cref(105),
        items: [{ order_item_id: 581, product_id: 15, option_id: 42, product_name: '모던 사각 밀폐용기 단품', option_name: '그레이 L', unit_price: 9000, quantity: 2, line_total: 18000 }],
        items_total: 18000, shipping_fee: 3000, remote_area_fee: 0, total_amount: 21000,
        recipient: { name: '정민서', phone: '010-0000-**05', zip: '07000', address1: '서울 ○○구 ○○로 3', address2: '' },
        is_remote_area: false, relabel_required: false,
        paid_at: T('2026-11-20T20:10:00'), packed_at: T('2026-11-21T11:00:00'), shipped_at: T('2026-11-21T17:00:00'), delivered_at: T('2026-11-23T12:30:00'), cancelled_at: null,
        shipment: { carrier: '한빛택배', tracking_no: 'HB-6120-4471-0058', status: 'delivered', current_location: '서울○○ 대리점', last_event_at: T('2026-11-23T12:30:00'), estimated_delivery_date: '2026-11-23', address_change_status: 'none', events: [] } },
      // SC-06 배경: 미출고 3영업일 (A-03 규칙 ① 기준 지연)
      { order_no: 'ORD-20261204-0052', status: 'paid', customer: cref(107),
        items: [{ order_item_id: 521, product_id: 11, option_id: 111, product_name: '아카시아 원목 도마 L', option_name: 'L', unit_price: 32000, quantity: 1, line_total: 32000 }],
        items_total: 32000, shipping_fee: 0, remote_area_fee: 0, total_amount: 32000,
        recipient: { name: '문하준', phone: '010-0000-**07', zip: '08000', address1: '서울 ○○구 ○○로 52', address2: '' },
        is_remote_area: false, relabel_required: false,
        paid_at: T('2026-12-04T14:10:00'), packed_at: null, shipped_at: null, delivered_at: null, cancelled_at: null,
        shipment: { carrier: '-', tracking_no: '(송장 없음)', status: 'none', current_location: '출고 전', last_event_at: null, estimated_delivery_date: null, address_change_status: 'none', events: [] } },
      // SC-06 배경: 대전HUB 30시간 정체 (A-03 규칙 ② 기준 지연)
      { order_no: 'ORD-20261207-0071', status: 'shipped', customer: cref(108),
        items: [{ order_item_id: 711, product_id: 14, option_id: 142, product_name: '무광 세라믹 머그', option_name: '차콜', unit_price: 11000, quantity: 2, line_total: 22000 }],
        items_total: 22000, shipping_fee: 3000, remote_area_fee: 0, total_amount: 25000,
        recipient: { name: '배지안', phone: '010-0000-**08', zip: '34000', address1: '대전 ○○구 ○○로 71', address2: '501호' },
        is_remote_area: false, relabel_required: false,
        paid_at: T('2026-12-07T10:30:00'), packed_at: T('2026-12-07T14:00:00'), shipped_at: T('2026-12-07T17:00:00'), delivered_at: null, cancelled_at: null,
        shipment: { carrier: '한빛택배', tracking_no: 'HB-6120-4471-0171', status: 'in_transit', current_location: '대전HUB', last_event_at: T('2026-12-08T09:30:00'), estimated_delivery_date: '2026-12-08', address_change_status: 'none',
          events: [{ occurred_at: T('2026-12-07T17:00:00'), location: '경기광주 터미널', description: '집하' }, { occurred_at: T('2026-12-08T09:30:00'), location: '대전HUB', description: '간선 하차' }] } }
    ];
  }
  // 배경 주문(월 1,800건 규모 느낌용, backend 시드가 채울 부분) — 당일 출고 목록에 쓰임
  var BG_ORDERS = [
    { order_no: 'ORD-20261209-0038', status: 'packed', customer: { id: 201, name: '강예린' }, items_summary: '스테인리스 수저통 외 1건', total_amount: 27000, paid_at: T('2026-12-09T08:40:00'), shipped_at: null, delivered_at: null, relabel_required: false, open_return_count: 0, address1: '인천 ○○구 ○○로 5' },
    { order_no: 'ORD-20261209-0041', status: 'preparing', customer: { id: 202, name: '한지우' }, items_summary: '아카시아 원목 도마 L', total_amount: 32000, paid_at: T('2026-12-09T10:05:00'), shipped_at: null, delivered_at: null, relabel_required: false, open_return_count: 0, address1: '서울 ○○구 ○○길 21' },
    { order_no: 'ORD-20261209-0047', status: 'paid', customer: { id: 203, name: '윤가람' }, items_summary: '원목 손잡이 세라믹 식기 4인 세트', total_amount: 42000, paid_at: T('2026-12-09T13:22:00'), shipped_at: null, delivered_at: null, relabel_required: false, open_return_count: 0, address1: '경기 ○○시 ○○로 88' },
    { order_no: 'ORD-20261208-0011', status: 'delivered', customer: { id: 204, name: '서도현' }, items_summary: '무광 세라믹 머그 외 2건', total_amount: 35000, paid_at: T('2026-12-05T19:00:00'), shipped_at: T('2026-12-06T17:00:00'), delivered_at: T('2026-12-08T11:00:00'), relabel_required: false, open_return_count: 0, address1: '부산 ○○구 ○○로 9' }
  ];
  var BG_CANCELLED = [{ order_no: 'ORD-20261209-0029', reason: 'cancelled', cancelled_at: T('2026-12-09T11:02:00') }];

  var PRODUCT_15 = {
    id: 15, sku_code: 'ST-SQ-015', name: '모던 사각 밀폐용기 단품', category: 'storage', price: 9000,
    spec: { size: 'L 1.2L', capacity_ml: 1200, material: '본체 PP, 뚜껑 PP+실리콘 패킹', dishwasher_safe: true, microwave_safe: true, oven_safe: false, origin: '국내', care_notes: '뚜껑 실리콘 패킹은 식세기 상단 칸만' },
    description: '겹쳐 쌓을 수 있는 사각 밀폐용기. 본체는 식기세척기·전자레인지 사용 가능.',
    options: [
      { id: 41, name: '화이트 L', extra_price: 0, stock: 0, restock_note: '12월 말 입고 예정(미확정)' },
      { id: 42, name: '그레이 L', extra_price: 0, stock: 14, restock_note: null }],
    faqs: [
      { id: 16, question: '뚜껑도 식기세척기 되나요?', answer: '본체는 가능, 뚜껑은 상단 칸만 가능합니다.' },
      { id: 17, question: '전자레인지에 돌려도 되나요?', answer: '본체는 가능합니다. 뚜껑은 열어서 올려 주세요.' }]
  };
  var PRODUCTS = [
    { id: 10, sku_code: 'CR-DS-010', name: '원목 손잡이 세라믹 식기 4인 세트', category: 'ceramic', price: 42000, is_active: true, total_stock: 23 },
    { id: 11, sku_code: 'WD-CB-011', name: '아카시아 원목 도마 L', category: 'wood', price: 32000, is_active: true, total_stock: 17 },
    { id: 12, sku_code: 'ST-SET-012', name: '모던 사각 밀폐용기 5종 세트', category: 'storage', price: 19000, is_active: true, total_stock: 31 },
    { id: 13, sku_code: 'SS-UT-013', name: '스테인리스 수저통', category: 'kitchen', price: 12000, is_active: true, total_stock: 40 },
    { id: 14, sku_code: 'CR-MG-014', name: '무광 세라믹 머그', category: 'ceramic', price: 11000, is_active: true, total_stock: 52 },
    { id: 15, sku_code: 'ST-SQ-015', name: '모던 사각 밀폐용기 단품', category: 'storage', price: 9000, is_active: true, total_stock: 14 }
  ];

  // ---------- 환불 계산 (mcp-도구-목록 8번 규칙) ----------
  function calcRefund(order, ret) {
    var itemsRefund = 0; ret.items.forEach(function (it) { itemsRefund += it.unit_price * it.quantity; });
    var partial = itemsRefund < order.items_total;
    var rsf = ret.fee_payer === 'customer' ? -6000 : 0;
    var init = (ret.fee_payer === 'customer' && partial && order.shipping_fee === 0 && (order.items_total - itemsRefund) < 30000) ? -3000 : 0;
    var shipRefund = (!partial && ret.fee_payer === 'seller') ? order.shipping_fee + order.remote_area_fee : 0;
    var amount = Math.max(0, itemsRefund + rsf + init + shipRefund);
    var lines = [{ label: '반품 상품', amount: itemsRefund }];
    if (rsf) lines.push({ label: '반품 배송비(고객 부담)', amount: rsf });
    if (init) lines.push({ label: '초기 배송비(무료배송 조건 깨짐)', amount: init });
    if (shipRefund) lines.push({ label: '배송비 환불', amount: shipRefund });
    var notes = [];
    if (init) notes.push('남은 주문 금액 ' + won(order.items_total - itemsRefund) + ' < 30,000원 → 처음 무료였던 배송비 3,000원 차감');
    if (ret.fee_payer === 'seller') notes.push('판매자 부담(불량) → 반품 배송비 차감 없음');
    return { items_refund: itemsRefund, return_shipping_fee: rsf, initial_shipping_fee: init, shipping_refund: shipRefund, refund_amount: amount, lines: lines, notes: notes };
  }

  // ---------- 고객 답변 템플릿 (api-spec 8-2) ----------
  function tplReturnConfirmed(name, payer, pickupDate) {
    var fee = payer === 'seller' ? '상품 불량으로 반품 배송비는 판매자가 부담합니다' : '단순 변심으로 반품 배송비 6,000원(고객 부담, 환불 금액에서 차감)이 적용됩니다';
    return name + ' 고객님, 확인 결과 ' + fee + '. 한빛택배 기사님이 ' + fmtDate(pickupDate) + ' 방문 회수 예정이니 받으신 박스에 담아 문 앞에 두시면 됩니다. 상품 도착·검수 후 환불 금액을 다시 안내드리겠습니다.';
  }
  function tplRefundDone(name, amount, bd) {
    var parts = bd.lines.map(function (l, i) { return (i === 0 ? '상품 ' : ' − ') + (i === 0 ? won(l.amount) : l.label.replace(/\(.*\)/, '') + ' ' + won(-l.amount)); }).join('');
    return name + ' 고객님, 환불이 완료되었습니다. 환불 금액 ' + won(amount) + ' (' + parts + '). 카드사 반영까지 3~5영업일 걸립니다.';
  }
  function tplAddressChanged(name, addr) { return name + ' 고객님, 배송지가 ' + addr.address1 + ', ' + addr.address2 + '로 변경되었고, 포장된 상품의 송장도 새 주소로 교체를 마쳤습니다. 감사합니다.'; }
  function tplRejectPhoto(name, orderNo) { return name + ' 고객님, 정확한 확인을 위해 상품 상태가 잘 보이는 사진을 한 장 더 보내주시겠어요? 확인되는 대로 주문 ' + orderNo + ' 반품 안내를 드리겠습니다.'; }
  function tplRejectPeriod(name) { return name + ' 고객님, 죄송하지만 수령 후 7일이 지나 반품 접수가 어렵습니다.'; }
  var AP06_PLACEHOLDER = '[재입고 날짜 입력]';

  // ---------- 상태를 반영한 전체 데이터 만들기 ----------
  function build() {
    var s = st();
    var dec = s.decisions || {};
    var rs = s.returnsState || {};
    var orders = baseOrders();
    var ord = {}; orders.forEach(function (o) { ord[o.order_no] = o; });
    var msgId = 500, logId = 900, tcId = 1200;

    // 반품
    var returns = [
      { id: 5, return_no: 'RT-1204-0005', order_no: 'ORD-20261201-0012', inquiry_id: null, kind: 'return', reason: 'change_of_mind', status: 'picked_up', fee_payer: 'customer', return_shipping_fee: 6000,
        items: [{ order_item_id: 221, product_name: '모던 사각 밀폐용기 5종 세트', option_name: '기본', unit_price: 19000, quantity: 1 }], exchange_option: null,
        pickup_date: '2026-12-07', pickup_tracking_no: 'HB-R-1204-0005', picked_up_at: T('2026-12-08T14:00:00'), inspection_result: null, inspection_note: null, inspected_at: null, refund_amount: null,
        created_by: 'agent', created_at: T('2026-12-04T11:00:00'), updated_at: T('2026-12-08T14:00:00'), _inquiry_for_ap03: 3 },
      { id: 9, return_no: 'RT-1209-0002', order_no: 'ORD-20261204-0031', inquiry_id: 2, kind: 'return', reason: 'defective', status: 'pending_approval', fee_payer: null, return_shipping_fee: 0,
        items: [{ order_item_id: 311, product_name: '아카시아 원목 도마 L', option_name: 'L', unit_price: 32000, quantity: 1 }], exchange_option: null,
        pickup_date: null, pickup_tracking_no: null, picked_up_at: null, inspection_result: null, inspection_note: null, inspected_at: null, refund_amount: null,
        created_by: 'agent', created_at: T('2026-12-09T10:20:40'), updated_at: T('2026-12-09T10:20:40'), _inquiry_for_ap03: 2 }
    ];
    var retBy = {}; returns.forEach(function (r) { retBy[r.return_no] = r; });

    // 승인 카드
    var approvals = [];
    function mkApproval(a) {
      var d = dec[a.id];
      a.status = 'pending'; a.decision = null; a.edits = null; a.reject_reason = null; a.decision_note = null; a.decided_by = null; a.decided_at = null; a.execution_result = null;
      if (d) { a.status = d.status; a.decision = d.decision; a.edits = d.edits || null; a.reject_reason = d.reject_reason || null; a.decision_note = d.note || null; a.decided_by = d.decided_by; a.decided_at = d.decided_at; a.execution_result = d.execution_result || null; }
      var end = a.decided_at ? parse(a.decided_at) : nowMs();
      a.waiting_minutes = Math.max(0, Math.floor((end - parse(a.created_at)) / 60000));
      approvals.push(a); return a;
    }
    function orderBrief(o) { return { order_no: o.order_no, status: o.status, items: o.items, total_amount: o.total_amount, paid_at: o.paid_at, shipped_at: o.shipped_at, delivered_at: o.delivered_at }; }

    // 문의 (SD-32 데모 입력, 접수 직후 A-01 처리 완료 상태)
    var inquiries = {};
    function inq(id, o) { o.id = id; o.risk_flags = []; o.parent_inquiry_id = null; o.clarification_count = 0; o.closed_at = null; o.messages = []; o.logs = []; o.tool_calls = []; o.runs = []; inquiries[id] = o; return o; }
    function addMsg(q, m) { m.id = ++msgId; m.channel = m.kind === 'sms' ? 'sms' : q.channel; m.status = m.status || 'sent'; m.blocked_reasons = m.blocked_reasons || []; m.approval_id = m.approval_id || null; m.template_id = m.template_id || null; m.purpose = m.purpose || 'answer'; q.messages.push(m); return m; }
    function addLog(q, actor, action, summary, at, tool, actorName) { q.logs.push({ id: ++logId, actor: actor, actor_name: actorName || null, action: action, tool_name: tool || null, summary: summary, detail: {}, created_at: at }); }
    function addTool(q, runId, name, args, result, at, ms) {
      q.tool_calls.push({ id: ++tcId, run_id: runId, tool_name: name, args: args, ok: true, result: result, error_code: null, duration_ms: ms || 12, created_at: at });
      if (TOOL_KIND[name] === '변경' || name === 'send_reply' || name === 'send_sms' || name === 'create_approval') addLog(q, 'agent', 'tool_call', TOOL_KO[name] + ' (' + name + ')', at, name);
    }
    function run(q, id, at, fin, calls) {
      q.runs.push({ id: id, trigger: 'auto', status: 'succeeded', fake_mode: true, llm_calls: calls, models_used: ['fake'], final_message: fin, error_code: null, error_message: null, created_at: at, started_at: at, finished_at: toIso(parse(at) + 40000) });
      addLog(q, 'system', 'run_started', '에이전트 처리 시작 (run #' + id + ')', toIso(parse(at) + 2000));
    }
    function finishRun(q, at) { addLog(q, 'system', 'run_finished', '에이전트 처리 종료', at); }

    // SC-01
    var q1 = inq(1, { channel: 'talktalk', status: 'answered', inquiry_type: 'Q-01', customer: cref(101), order_no: 'ORD-20261210-0087',
      body: '안녕하세요 그제 주문한 식기세트 언제 오나요?? 일요일에 집들이라 토요일엔 꼭 받아야 되는데ㅠㅠ 아직 배송중으로만 떠서요',
      has_attachment: false, attachment_note: null, received_at: T('2026-12-11T22:40:00'), updated_at: T('2026-12-11T22:41:02'), scenario: 'SC-01' });
    run(q1, 51, T('2026-12-11T22:40:03'), '배송 위치와 예상 도착일(12/12)을 안내했습니다.', 2);
    addTool(q1, 51, 'get_shipment', { order_no: 'ORD-20261210-0087' }, { order_no: 'ORD-20261210-0087', order_status: 'shipped', shipment: { carrier: '한빛택배', tracking_no: 'HB-6120-4471-0087', status: 'in_transit', current_location: '옥천HUB', last_event_at: T('2026-12-11T21:05:00'), estimated_delivery_date: '2026-12-12' }, hours_since_last_event: 1.6, is_stuck: false }, T('2026-12-11T22:40:21'), 18);
    var r1 = '김도윤 고객님, 문의 감사합니다. 주문하신 원목 손잡이 세라믹 식기 4인 세트는 12/11(금) 출고되어 현재 한빛택배 옥천HUB에서 이동 중이며, 12/12(토) 도착 예정입니다. 택배사 사정에 따라 하루 정도 달라질 수 있는 점 양해 부탁드립니다. 송장번호: HB-6120-4471-0087';
    addTool(q1, 51, 'send_reply', { body: r1, purpose: 'answer' }, { message_id: msgId + 1, sent: true, blocked: false, reasons: [], approval_id: null, duplicate: false }, T('2026-12-11T22:40:58'), 25);
    addMsg(q1, { kind: 'reply', body: r1, sent_by: 'agent', created_at: T('2026-12-11T22:40:58') });
    addTool(q1, 51, 'add_inquiry_log', { note: '배송조회 – 예상 도착 안내' }, { log_id: 931 }, T('2026-12-11T22:40:59'), 6);
    addLog(q1, 'agent', 'note', '배송조회 – 예상 도착 안내', T('2026-12-11T22:40:59'));
    addTool(q1, 51, 'set_inquiry_status', { status: 'answered', inquiry_type: 'Q-01' }, { inquiry_id: 1, status: 'answered', inquiry_type: 'Q-01' }, T('2026-12-11T22:41:00'), 5);
    addLog(q1, 'agent', 'status_change', '상태 → 답변 완료(answered), 유형 Q-01', T('2026-12-11T22:41:00'));
    finishRun(q1, T('2026-12-11T22:41:02'));

    // SC-02
    var o31 = ord['ORD-20261204-0031'];
    var q2 = inq(2, { channel: 'talktalk', status: 'awaiting_approval', inquiry_type: 'Q-02', customer: cref(102), order_no: o31.order_no,
      body: '도마 받아서 두 번 썼는데 옆에 금이 쭉 갔어요 사진 보냅니다. 반품하고 환불받고 싶은데 이거 배송비 제가 내야 되나요? 제가 뭘 잘못 쓴 것도 아닌데...',
      has_attachment: true, attachment_note: '도마 가장자리 갈라짐 사진 1장 (SD-31)', received_at: T('2026-12-09T10:20:00'), updated_at: T('2026-12-09T10:21:05'), scenario: 'SC-02' });
    run(q2, 52, T('2026-12-09T10:20:03'), '불량 주장이라 AP-01 승인 카드를 만들고 접수 안내를 보냈습니다.', 3);
    var elig = { order_no: o31.order_no, order_status: 'delivered', delivered_at: o31.delivered_at, days_since_delivery: 2, within_7_days: true, reason: 'defective', kind: 'return', default_fee_payer: 'seller', auto_confirmable: false, required_approval: 'AP-01', notes: ['불량 주장은 대표 판정 필요'] };
    addTool(q2, 52, 'check_return_eligibility', { order_no: o31.order_no, reason: 'defective' }, elig, T('2026-12-09T10:20:18'), 14);
    addTool(q2, 52, 'create_approval', { kind: 'AP-01', summary: '수령 후 2일, 7일 이내. 사용 중 가장자리 갈라짐 사진 첨부. 불량 주장이며 기본 부담은 판매자.', action: { order_no: o31.order_no, items: [{ order_item_id: 311, quantity: 1 }], reason: 'defective', judgement: 'defective', fee_payer: 'seller' }, evidence: { days_since_delivery: 2, within_7_days: true } },
      { approval_id: 1, kind: 'AP-01', status: 'pending', title: '불량 반품 판정 · 반품 배송비 부담 결정', return_no: 'RT-1209-0002', planned_steps: ['반품 확정(배송비 판매자 부담)', '회수 접수', '고객 답변 발송', '회수 안내 문자 발송'], existing: false }, T('2026-12-09T10:20:40'), 31);
    addLog(q2, 'system', 'approval_created', '승인 카드 APV-1(AP-01) 생성, 반품 RT-1209-0002 승인 대기', T('2026-12-09T10:20:40'));
    var r2a = '이수아 고객님, 불편을 드려 죄송합니다. 보내주신 사진과 주문(아카시아 원목 도마 L) 확인했고, 반품 접수를 위해 담당자가 확인 중입니다. 배송비 부담 여부와 회수 일정은 확인되는 대로 바로 안내드리겠습니다.';
    addTool(q2, 52, 'send_reply', { body: r2a, purpose: 'answer' }, { message_id: msgId + 1, sent: true, blocked: false, reasons: [], approval_id: null, duplicate: false }, T('2026-12-09T10:21:00'), 22);
    addMsg(q2, { kind: 'reply', body: r2a, sent_by: 'agent', created_at: T('2026-12-09T10:21:00') });
    addTool(q2, 52, 'set_inquiry_status', { status: 'awaiting_approval', inquiry_type: 'Q-02' }, { inquiry_id: 2, status: 'awaiting_approval', inquiry_type: 'Q-02' }, T('2026-12-09T10:21:02'), 5);
    addLog(q2, 'agent', 'status_change', '상태 → 승인 대기(awaiting_approval), 유형 Q-02', T('2026-12-09T10:21:02'));
    finishRun(q2, T('2026-12-09T10:21:05'));

    var rt2 = retBy['RT-1209-0002'];
    var a1 = mkApproval({ id: 1, kind: 'AP-01', title: '불량 반품 판정 · 반품 배송비 부담 결정',
      summary: '수령 후 2일, 7일 이내. 고객이 "두 번 사용 후 옆에 금이 감" 사진 첨부. 불량으로 보이며 기본 부담은 판매자. 변심이 아니라 자동 확정 불가.',
      inquiry: { id: 2, channel: 'talktalk', body: q2.body, received_at: q2.received_at, has_attachment: true, attachment_note: q2.attachment_note },
      customer: { id: 102, name: mask('이수아') }, order: orderBrief(o31), return: null,
      evidence: { days_since_delivery: 2, within_7_days: true, reason: 'defective', default_fee_payer: 'seller' },
      action: { return_no: 'RT-1209-0002', order_no: o31.order_no, items: [{ order_item_id: 311, quantity: 1 }], reason: 'defective', judgement: 'defective', fee_payer: 'seller' },
      planned_steps: ['반품 RT-1209-0002 확정(배송비 판매자 부담)', '회수 접수(한빛택배)', '고객 답변 발송(TPL_RETURN_CONFIRMED)', '문자 발송(SMS_PICKUP_SCHEDULED)'],
      draft_reply: tplReturnConfirmed('이수아', 'seller', '2026-12-10'), warnings: [],
      editable_fields: ['fee_payer', 'judgement', 'reply_body'],
      reject_reasons: [{ code: 'photo_request', label: '사진 재요청', template_id: 'TPL_REJECT_PHOTO_REQUEST' }, { code: 'period_expired', label: '기간 초과 불가', template_id: 'TPL_REJECT_PERIOD_EXPIRED' }, { code: 'manual', label: '사람이 직접 처리', template_id: null }],
      created_by: 'agent', created_at: T('2026-12-09T10:20:40'), inquiry_id: 2, order_no: o31.order_no });
    if (a1.status === 'approved') {
      var payer = (a1.edits && a1.edits.fee_payer) || 'seller';
      rt2.status = 'pickup_scheduled'; rt2.fee_payer = payer; rt2.return_shipping_fee = payer === 'customer' ? 6000 : 0; rt2.pickup_date = '2026-12-10'; rt2.pickup_tracking_no = 'HB-R-1209-0002'; rt2.updated_at = a1.decided_at;
      if (a1.edits && a1.edits.judgement) rt2.reason = a1.edits.judgement;
      q2.status = 'in_progress'; q2.updated_at = a1.decided_at;
      addLog(q2, 'seller', 'approval_decided', 'APV-1 ' + (a1.edits ? '수정 후 승인' : '승인') + ' (부담: ' + PAYER[payer] + ')', a1.decided_at, null, a1.decided_by);
      addLog(q2, 'executor', 'executed', 'confirm_return → schedule_pickup(12/10) 실행', a1.decided_at);
      addMsg(q2, { kind: 'reply', body: (a1.edits && a1.edits.reply_body) || tplReturnConfirmed('이수아', payer, '2026-12-10'), sent_by: 'executor', template_id: (a1.edits && a1.edits.reply_body) ? null : 'TPL_RETURN_CONFIRMED', approval_id: 1, created_at: a1.decided_at });
      addMsg(q2, { kind: 'sms', body: '[새벽살림상점] 주문 ORD-20261204-0031의 반품 회수가 12/10(목) 예정입니다. 받으신 박스에 담아 문 앞에 두세요.', sent_by: 'executor', template_id: 'SMS_PICKUP_SCHEDULED', purpose: 'notice', approval_id: 1, created_at: a1.decided_at });
      addLog(q2, 'executor', 'status_change', '상태 → 후속 진행 중(in_progress)', a1.decided_at);
    } else if (a1.status === 'rejected') {
      rt2.status = 'rejected'; rt2.updated_at = a1.decided_at;
      addLog(q2, 'seller', 'approval_decided', 'APV-1 반려 (' + a1.reject_reason + ')', a1.decided_at, null, a1.decided_by);
      if (a1.reject_reason === 'manual') { q2.status = 'needs_human'; }
      else {
        q2.status = 'answered';
        var rb = (a1.execution_result && a1.execution_result.reply_body) || (a1.reject_reason === 'photo_request' ? tplRejectPhoto('이수아', o31.order_no) : tplRejectPeriod('이수아'));
        addMsg(q2, { kind: 'reply', body: rb, sent_by: 'executor', template_id: a1.reject_reason === 'photo_request' ? 'TPL_REJECT_PHOTO_REQUEST' : 'TPL_REJECT_PERIOD_EXPIRED', approval_id: 1, created_at: a1.decided_at });
      }
      q2.updated_at = a1.decided_at;
    }
    a1.return = JSON.parse(JSON.stringify(rt2));

    // SC-03
    var o12 = ord['ORD-20261201-0012'];
    var q3 = inq(3, { channel: 'qna', status: 'in_progress', inquiry_type: 'Q-03', customer: cref(103), order_no: o12.order_no,
      body: '반품한 거 어제 들어갔다고 뜨던데 환불은 언제 돼요? 그리고 얼마 돌려받는지도 알려주세요. 19000원 짜리였는데 다 들어오는 거 맞죠?',
      has_attachment: false, attachment_note: null, received_at: T('2026-12-09T11:30:00'), updated_at: T('2026-12-09T11:31:04'), scenario: 'SC-03' });
    run(q3, 53, T('2026-12-09T11:30:03'), '검수 대기 상태와 차감 규칙을 안내하고 셀러에게 알렸습니다.', 3);
    var rt5 = retBy['RT-1204-0005'];
    addTool(q3, 53, 'get_return_request', { order_no: o12.order_no }, { returns: [{ return_no: 'RT-1204-0005', order_no: o12.order_no, kind: 'return', reason: 'change_of_mind', status: 'picked_up', fee_payer: 'customer', return_shipping_fee: 6000, pickup_date: '2026-12-07', picked_up_at: rt5.picked_up_at, inspection_result: null, refund_amount: null }] }, T('2026-12-09T11:30:16'), 11);
    var bd5 = calcRefund(o12, rt5);
    addTool(q3, 53, 'calc_refund_amount', { return_no: 'RT-1204-0005' }, { order_no: o12.order_no, return_no: 'RT-1204-0005', fee_payer: 'customer', breakdown: bd5, refund_amount: bd5.refund_amount, is_final: false }, T('2026-12-09T11:30:17'), 9);
    var r3a = '박준호 고객님, 반품 상품은 12/08에 저희 창고에 도착했고 현재 검수 대기 중입니다. 단순 변심 반품은 반품 배송비 6,000원이 차감되며, 남은 주문 금액이 3만원 미만이 되면 처음 무료로 해드린 배송비 3,000원도 함께 차감됩니다. 검수가 끝나면 확정 금액을 바로 안내드리겠습니다.';
    addTool(q3, 53, 'send_reply', { body: r3a, purpose: 'answer' }, { message_id: msgId + 1, sent: true, blocked: false, reasons: [], approval_id: null, duplicate: false }, T('2026-12-09T11:30:58'), 24);
    addMsg(q3, { kind: 'reply', body: r3a, sent_by: 'agent', created_at: T('2026-12-09T11:30:58') });
    addTool(q3, 53, 'notify_seller', { title: 'RT-1204-0005 회수 완료, 검수 대기', body: '고객 환불 문의 있음. 예상 환불 10,000원(승인 전 미확정)', severity: 'warn', order_no: o12.order_no }, { notification_id: 11 }, T('2026-12-09T11:31:00'), 7);
    addLog(q3, 'agent', 'tool_call', '셀러 알림 (notify_seller)', T('2026-12-09T11:31:00'), 'notify_seller');
    addTool(q3, 53, 'set_inquiry_status', { status: 'in_progress', inquiry_type: 'Q-03' }, { inquiry_id: 3, status: 'in_progress', inquiry_type: 'Q-03' }, T('2026-12-09T11:31:02'), 5);
    addLog(q3, 'agent', 'status_change', '상태 → 후속 진행 중(in_progress), 유형 Q-03', T('2026-12-09T11:31:02'));
    finishRun(q3, T('2026-12-09T11:31:04'));

    // 반품 상태 변화(회수 완료·검수) → AP-03 카드
    var nextApId = 3;
    [rt5, rt2].forEach(function (r) {
      var x = rs[r.return_no] || {};
      if (x.picked_up_at && r.status === 'pickup_scheduled') { r.status = 'picked_up'; r.picked_up_at = x.picked_up_at; r.updated_at = x.picked_up_at; }
      if (x.inspection && r.status === 'picked_up') {
        r.inspection_result = x.inspection.result; r.inspection_note = x.inspection.note; r.inspected_at = x.inspection.at; r.updated_at = x.inspection.at;
        var qq = inquiries[r._inquiry_for_ap03];
        addLog(qq, 'seller', 'note', '검수 결과 입력: ' + ({ ok: '이상 없음', defect_confirmed: '불량 확인', customer_damage: '고객 과실 손상' })[x.inspection.result] + (x.inspection.note ? ' – ' + x.inspection.note : ''), x.inspection.at, null, x.inspection.by);
        if (x.inspection.result === 'customer_damage') { r.status = 'inspected'; return; }
        r.status = 'refund_pending';
        var o = ord[r.order_no]; var bd = calcRefund(o, r);
        var apId = r.return_no === 'RT-1204-0005' ? 3 : 4;
        var nm = qq.customer.name;
        var a3 = mkApproval({ id: apId, kind: 'AP-03', title: '환불 ' + won(bd.refund_amount) + ' 실행',
          summary: '반품 ' + r.return_no + ' 검수 "' + ({ ok: '이상 없음', defect_confirmed: '불량 확인' })[x.inspection.result] + '". 규칙 계산 결과 환불 ' + won(bd.refund_amount) + '. ' + (bd.notes[0] || ''),
          inquiry: { id: qq.id, channel: qq.channel, body: qq.body, received_at: qq.received_at, has_attachment: qq.has_attachment, attachment_note: qq.attachment_note },
          customer: { id: qq.customer.id, name: mask(nm) }, order: orderBrief(o), return: null,
          evidence: { return_status: 'refund_pending', picked_up_at: r.picked_up_at, inspection_result: x.inspection.result, breakdown: bd },
          action: { return_no: r.return_no, refund_amount: bd.refund_amount, breakdown: bd },
          planned_steps: ['환불 ' + won(bd.refund_amount) + ' 실행(execute_refund)', '반품 ' + r.return_no + ' 상태 → 완료', '고객 답변 발송(TPL_REFUND_DONE)', '문자 발송(SMS_REFUND_DONE)'],
          draft_reply: tplRefundDone(nm, bd.refund_amount, bd), warnings: [],
          editable_fields: ['refund_amount', 'reply_body'],
          reject_reasons: [{ code: 'hold', label: '보류', template_id: null }, { code: 'manual', label: '사람이 직접 처리', template_id: null }],
          created_by: 'system', created_at: x.inspection.at, inquiry_id: qq.id, order_no: o.order_no });
        addLog(qq, 'system', 'approval_created', '승인 카드 APV-' + apId + '(AP-03) 자동 생성 – 환불 ' + won(bd.refund_amount), x.inspection.at);
        if (qq.status !== 'closed') { qq.status = 'awaiting_approval'; qq.updated_at = x.inspection.at; }
        if (a3.status === 'approved') {
          var amt = (a3.edits && a3.edits.refund_amount !== undefined) ? a3.edits.refund_amount : bd.refund_amount;
          r.status = 'completed'; r.refund_amount = amt; r.updated_at = a3.decided_at;
          addLog(qq, 'seller', 'approval_decided', 'APV-' + apId + ' ' + (a3.edits && a3.edits.refund_amount !== undefined ? '수정 후 승인 (금액 ' + won(amt) + ', 사유: ' + a3.edits.edit_reason + ')' : '승인'), a3.decided_at, null, a3.decided_by);
          addLog(qq, 'executor', 'executed', 'execute_refund ' + won(amt) + ' 실행, 반품 완료', a3.decided_at);
          addMsg(qq, { kind: 'reply', body: (a3.edits && a3.edits.reply_body) || tplRefundDone(nm, amt, bd), sent_by: 'executor', template_id: (a3.edits && a3.edits.reply_body) ? null : 'TPL_REFUND_DONE', approval_id: apId, created_at: a3.decided_at });
          addMsg(qq, { kind: 'sms', body: '[새벽살림상점] 주문 ' + o.order_no + ' 환불 ' + won(amt) + '이 완료되었습니다. 카드사 반영 3~5영업일.', sent_by: 'executor', template_id: 'SMS_REFUND_DONE', purpose: 'notice', approval_id: apId, created_at: a3.decided_at });
          qq.status = 'closed'; qq.closed_at = a3.decided_at; qq.updated_at = a3.decided_at;
          addLog(qq, 'executor', 'status_change', '상태 → 종료(closed)', a3.decided_at);
        } else if (a3.status === 'rejected') {
          addLog(qq, 'seller', 'approval_decided', 'APV-' + apId + ' 반려 (' + a3.reject_reason + ')', a3.decided_at, null, a3.decided_by);
          qq.status = 'needs_human'; qq.updated_at = a3.decided_at;
        }
        a3.return = JSON.parse(JSON.stringify(r));
      }
    });

    // SC-04
    var o44 = ord['ORD-20261209-0044'];
    var q4 = inq(4, { channel: 'talktalk', status: 'in_progress', inquiry_type: 'Q-05', customer: cref(104), order_no: o44.order_no,
      body: '헉 주소를 회사로 해놨어요ㅠㅠ 오늘 연차라 집으로 받아야 해요. 경기도 ○○시 ○○로 12, 101동 1203호로 바꿔주실 수 있나요? 아직 안 보내셨죠??',
      has_attachment: false, attachment_note: null, received_at: T('2026-12-09T15:40:00'), updated_at: T('2026-12-09T15:41:03'), scenario: 'SC-04' });
    run(q4, 54, T('2026-12-09T15:40:03'), '포장완료 주문의 배송지를 바꾸고 접수 안내만 보냈습니다. 라벨 교체 완료 후 완료 안내가 나갑니다.', 2);
    addTool(q4, 54, 'update_shipping_address', { order_no: o44.order_no, zip: NEW_ADDR_0044.zip, address1: NEW_ADDR_0044.address1, address2: NEW_ADDR_0044.address2 },
      { order_no: o44.order_no, status: 'packed', changed: true, new_address: { recipient_name: '최하린', zip: NEW_ADDR_0044.zip, address1: NEW_ADDR_0044.address1, address2: NEW_ADDR_0044.address2 }, relabel_required: true, seller_notified: true, completion_notice: 'after_relabel' }, T('2026-12-09T15:40:19'), 21);
    addLog(q4, 'system', 'note', '배송지 변경: ' + OLD_ADDR_0044.address1 + ' ' + OLD_ADDR_0044.address2 + ' → ' + NEW_ADDR_0044.address1 + ' ' + NEW_ADDR_0044.address2 + ' (라벨 교체 필요, 셀러 알림)', T('2026-12-09T15:40:19'));
    var r4a = '최하린 고객님, 배송지 변경 요청을 접수했습니다. 상품이 이미 포장되어 있어, 새 주소(경기도 ○○시 ○○로 12, 101동 1203호)로 송장을 교체한 뒤 완료 안내를 다시 드리겠습니다.';
    addTool(q4, 54, 'send_reply', { body: r4a, purpose: 'answer' }, { message_id: msgId + 1, sent: true, blocked: false, reasons: [], approval_id: null, duplicate: false }, T('2026-12-09T15:40:58'), 23);
    addMsg(q4, { kind: 'reply', body: r4a, sent_by: 'agent', created_at: T('2026-12-09T15:40:58') });
    addTool(q4, 54, 'add_inquiry_log', { note: '포장완료 건 주소 변경 – 라벨 교체 대기, 완료 안내는 relabel-done 후' }, { log_id: 941 }, T('2026-12-09T15:40:59'), 6);
    addLog(q4, 'agent', 'note', '포장완료 건 주소 변경 – 라벨 교체 대기, 완료 안내는 relabel-done 후', T('2026-12-09T15:40:59'));
    addTool(q4, 54, 'set_inquiry_status', { status: 'in_progress', inquiry_type: 'Q-05' }, { inquiry_id: 4, status: 'in_progress', inquiry_type: 'Q-05' }, T('2026-12-09T15:41:00'), 5);
    addLog(q4, 'agent', 'status_change', '상태 → 후속 진행 중(in_progress), 유형 Q-05', T('2026-12-09T15:41:00'));
    finishRun(q4, T('2026-12-09T15:41:03'));
    o44.address_history = [{ at: T('2026-12-09T09:12:00'), by: '고객 주문', address: OLD_ADDR_0044 }, { at: T('2026-12-09T15:40:19'), by: 'A-01 에이전트 (update_shipping_address)', address: NEW_ADDR_0044 }];
    if (s.relabelDone) {
      o44.relabel_required = false;
      o44.shipment.events.push({ occurred_at: s.relabelDone.at, location: '새벽살림상점 출고장', description: '라벨 교체 완료 (새 주소)' });
      addLog(q4, 'seller', 'message_sent', '라벨 교체 완료 → 배송지 변경 완료 안내 발송', s.relabelDone.at, null, s.relabelDone.by);
      addMsg(q4, { kind: 'reply', body: tplAddressChanged('최하린', NEW_ADDR_0044), sent_by: 'seller', template_id: 'TPL_ADDRESS_CHANGED', purpose: 'notice', created_at: s.relabelDone.at });
      q4.status = 'closed'; q4.closed_at = s.relabelDone.at; q4.updated_at = s.relabelDone.at;
      addLog(q4, 'system', 'status_change', '상태 → 종료(closed)', s.relabelDone.at);
    }

    // SC-05
    var q5 = inq(5, { channel: 'qna', status: 'awaiting_approval', inquiry_type: 'Q-04', customer: cref(105), order_no: null,
      body: '지난번에 산 거 잘 쓰고 있어요~ 이 밀폐용기 식세기 돌려도 되나요? 뚜껑도요? 그리고 화이트 L 품절이던데 언제 다시 들어와요? 3개 더 사려고요',
      has_attachment: false, attachment_note: null, received_at: T('2026-12-07T13:40:00'), updated_at: T('2026-12-07T13:41:05'), scenario: 'SC-05' });
    run(q5, 50, T('2026-12-07T13:40:03'), '스펙은 바로 답하고, 재입고 일정은 AP-06 승인 카드로 넘겼습니다.', 3);
    addTool(q5, 50, 'get_product', { query: '모던 사각 밀폐용기 단품' }, { products: [{ product_id: 15, name: PRODUCT_15.name, price: 9000, spec: PRODUCT_15.spec, options: [{ option_id: 41, name: '화이트 L', stock: 0, in_stock: false, restock_note: '12월 말 입고 예정(미확정)' }, { option_id: 42, name: '그레이 L', stock: 14, in_stock: true, restock_note: null }] }] }, T('2026-12-07T13:40:15'), 13);
    addTool(q5, 50, 'search_product_faq', { query: '뚜껑 식세기', product_id: 15 }, { results: [{ faq_id: 16, product_id: 15, question: '뚜껑도 식기세척기 되나요?', answer: '본체는 가능, 뚜껑은 상단 칸만 가능합니다.', score: 0.62 }] }, T('2026-12-07T13:40:16'), 8);
    var r5a = '정민서 고객님, 다시 찾아주셔서 감사합니다. 모던 사각 밀폐용기 본체는 식기세척기·전자레인지 모두 사용 가능합니다. 뚜껑은 실리콘 패킹이 있어 식기세척기 상단 칸에서만 세척해 주세요. 화이트 L은 현재 품절이고, 그레이 L은 바로 구매 가능합니다. 재입고 일정은 확인 후 따로 안내드리겠습니다.';
    addTool(q5, 50, 'send_reply', { body: r5a, purpose: 'answer' }, { message_id: msgId + 1, sent: true, blocked: false, reasons: [], approval_id: null, duplicate: false }, T('2026-12-07T13:40:55'), 24);
    addMsg(q5, { kind: 'reply', body: r5a, sent_by: 'agent', created_at: T('2026-12-07T13:40:55') });
    var d5 = '정민서 고객님, 화이트 L은 ' + AP06_PLACEHOLDER + ' 입고 예정입니다. 입고되면 상품 페이지에서 바로 구매하실 수 있습니다.';
    addTool(q5, 50, 'create_approval', { kind: 'AP-06', summary: '화이트 L 재입고 일정 문의. 내부 메모는 "12월 말 입고 예정(미확정)"이라 날짜 약속은 대표 확인 필요.', action: { reply_body: d5, promises: [{ type: 'date', text: '재입고 날짜' }], order_no: null } },
      { approval_id: 2, kind: 'AP-06', status: 'pending', title: '재입고 일정 답변 확인', return_no: null, planned_steps: ['확인한 문장으로 고객 답변 발송'], existing: false }, T('2026-12-07T13:41:00'), 28);
    addLog(q5, 'system', 'approval_created', '승인 카드 APV-2(AP-06) 생성', T('2026-12-07T13:41:00'));
    addTool(q5, 50, 'set_inquiry_status', { status: 'awaiting_approval', inquiry_type: 'Q-04' }, { inquiry_id: 5, status: 'awaiting_approval', inquiry_type: 'Q-04' }, T('2026-12-07T13:41:02'), 5);
    addLog(q5, 'agent', 'status_change', '상태 → 승인 대기(awaiting_approval), 유형 Q-04', T('2026-12-07T13:41:02'));
    finishRun(q5, T('2026-12-07T13:41:05'));
    var a2 = mkApproval({ id: 2, kind: 'AP-06', title: '재입고 일정 답변 확인 (화이트 L)',
      summary: '스펙(식세기 가능 여부)은 DB 사실이라 자동 답변 완료. 화이트 L 재입고 날짜는 약속이라 대표 확인 필요. 내부 메모: "12월 말 입고 예정(미확정)".',
      inquiry: { id: 5, channel: 'qna', body: q5.body, received_at: q5.received_at, has_attachment: false, attachment_note: null },
      customer: { id: 105, name: mask('정민서') }, order: null, return: null,
      evidence: { product: '모던 사각 밀폐용기 단품', option: '화이트 L', stock: 0, restock_note: '12월 말 입고 예정(미확정)' },
      action: { reply_body: d5, promises: [{ type: 'date', text: '재입고 날짜' }], order_no: null },
      planned_steps: ['확인한 문장으로 고객 답변 발송(send_reply, 가드 생략)', '문의 종료'],
      draft_reply: d5, warnings: [], editable_fields: ['reply_body'],
      reject_reasons: [{ code: 'manual', label: '사람이 직접 처리', template_id: null }],
      created_by: 'agent', created_at: T('2026-12-07T13:41:00'), inquiry_id: 5, order_no: null });
    if (a2.status === 'approved') {
      addLog(q5, 'seller', 'approval_decided', 'APV-2 ' + (a2.edits ? '수정 후 승인' : '승인'), a2.decided_at, null, a2.decided_by);
      addMsg(q5, { kind: 'reply', body: (a2.edits && a2.edits.reply_body) || d5, sent_by: 'executor', approval_id: 2, created_at: a2.decided_at });
      q5.status = 'closed'; q5.closed_at = a2.decided_at; q5.updated_at = a2.decided_at;
      addLog(q5, 'executor', 'status_change', '상태 → 종료(closed)', a2.decided_at);
    } else if (a2.status === 'rejected') {
      addLog(q5, 'seller', 'approval_decided', 'APV-2 반려 (manual)', a2.decided_at, null, a2.decided_by);
      q5.status = 'needs_human'; q5.updated_at = a2.decided_at;
    }

    // SC-06 배경 시드: 오세린 단체 견적 문의(SD-36) + AP-06 견적 카드(SD-37). 단가·합계 칸이 비어 있어 대표가 채워야 발송
    var q6 = inq(6, { channel: 'talktalk', status: 'awaiting_approval', inquiry_type: 'Q-07', customer: cref(106), order_no: null,
      body: '안녕하세요, 회사 송년회 선물로 아카시아 원목 도마 L 20개 단체 주문하려고 하는데요 15% 정도 할인 가능할까요? 견적 부탁드려요',
      has_attachment: false, attachment_note: null, received_at: T('2026-12-09T09:40:00'), updated_at: T('2026-12-09T09:41:10'), scenario: 'SC-06' });
    run(q6, 56, T('2026-12-09T09:40:03'), '대량구매 견적은 금액 약속이라 AP-06 카드를 만들었습니다.', 2);
    addTool(q6, 56, 'get_product', { product_id: 11 }, { id: 11, name: '아카시아 원목 도마 L', price: 32000, stock: 17 }, T('2026-12-09T09:40:20'), 11);
    var d6 = '오세린 고객님, 단체 주문 문의 감사합니다. 아카시아 원목 도마 L 20개는 개당 [단가 입력], 합계 [합계 입력]으로 안내드립니다. 주문 방법은 확정 후 다시 안내드리겠습니다.';
    addTool(q6, 56, 'create_approval', { kind: 'AP-06', summary: '도마 L 20개 단체 견적, 고객 희망 할인 15%', action: { reply_body: d6, promises: [{ type: 'amount', text: '단가·합계' }], order_no: null } },
      { approval_id: 7, kind: 'AP-06', status: 'pending', title: '대량구매 견적 답변', existing: false }, T('2026-12-09T09:41:00'), 27);
    addLog(q6, 'system', 'approval_created', '승인 카드 APV-7(AP-06) 생성', T('2026-12-09T09:41:00'));
    addTool(q6, 56, 'set_inquiry_status', { status: 'awaiting_approval', inquiry_type: 'Q-07' }, { inquiry_id: 6, status: 'awaiting_approval', inquiry_type: 'Q-07' }, T('2026-12-09T09:41:05'), 5);
    finishRun(q6, T('2026-12-09T09:41:10'));
    var a7 = mkApproval({ id: 7, kind: 'AP-06', title: '대량구매 견적 답변 (도마 L 20개)',
      summary: '아카시아 원목 도마 L 20개 단체 주문 견적. 고객 희망 할인 15%. 금액 약속이라 단가·합계는 대표가 정해야 합니다(정가 32,000원, 재고 17개 — 3개 부족).',
      inquiry: { id: 6, channel: 'talktalk', body: q6.body, received_at: q6.received_at, has_attachment: false, attachment_note: null },
      customer: { id: 106, name: mask('오세린') }, order: null, return: null,
      evidence: { kv: [['요청', '아카시아 원목 도마 L 20개 · 고객 희망 할인 15%'], ['정가·재고', '32,000원 · 재고 17개 (20개에 3개 부족)'], ['약속 항목', '금액(단가·합계) — 초안의 [ ] 칸을 채워야 발송']] },
      action: { reply_body: d6, promises: [{ type: 'amount', text: '단가·합계' }], order_no: null },
      planned_steps: ['확인한 문장으로 고객 답변 발송(send_reply, 가드 생략)', '문의 종료'],
      draft_reply: d6, warnings: [], editable_fields: ['reply_body'],
      reject_reasons: [{ code: 'manual', label: '사람이 직접 처리', template_id: null }],
      created_by: 'agent', origin: 'agent', created_at: T('2026-12-09T09:41:00'), inquiry_id: 6, order_no: null });
    if (a7.status === 'approved') {
      addLog(q6, 'seller', 'approval_decided', 'APV-7 ' + (a7.edits ? '수정 후 승인' : '승인'), a7.decided_at, null, a7.decided_by);
      addMsg(q6, { kind: 'reply', body: (a7.edits && a7.edits.reply_body) || d6, sent_by: 'executor', approval_id: 7, created_at: a7.decided_at });
      q6.status = 'closed'; q6.closed_at = a7.decided_at; q6.updated_at = a7.decided_at;
    } else if (a7.status === 'rejected') { q6.status = 'needs_human'; q6.updated_at = a7.decided_at; }

    // 셀러 비서(A-04)가 만든 승인 카드 (SC-06-T4: 지연 주문 사과·출고일 안내 → AP-06, 문의 없는 카드, origin assistant)
    (s.chatApprovals || []).forEach(function (c) {
      var oc = ord[c.order_no];
      var ac = mkApproval({ id: c.id, kind: 'AP-06', title: '출고 지연 사과·출고일 안내 (' + c.order_no + ')',
        summary: '셀러 비서 대화에서 ' + c.by_name + (c.by_role === 'staff' ? '(직원)' : '(대표)') + '이 요청. 출고일은 지켜야 하는 일정 약속이라 고객에게 바로 보내지 않고 대표 확인을 받습니다. 현재 주문 상태: ' + (L.order[oc.status] || [oc.status])[0] + ', 송장 없음.',
        inquiry: null, customer: { id: oc.customer.id, name: mask(oc.customer.name) }, order: orderBrief(oc), return: null,
        evidence: { kv: [['요청 경로', '셀러 비서(A-04) 대화 · @현재 페이지: 주문 ' + c.order_no], ['주문 상태', (L.order[oc.status] || [oc.status])[0] + ' · ' + fmt(oc.paid_at) + ' 결제 · 미출고 3영업일째'], ['약속 항목', '12/10(목) 오전 출고']] },
        action: { reply_body: c.body, promises: [{ type: 'date', text: '12/10(목) 오전 출고' }], order_no: c.order_no },
        planned_steps: ['확인한 문장으로 고객 답변 발송(send_reply, 가드 생략) — 연결 문의 없음(선제 안내)'],
        draft_reply: c.body, warnings: [], editable_fields: ['reply_body'],
        reject_reasons: [{ code: 'manual', label: '사람이 직접 처리', template_id: null }],
        created_by: 'assistant', origin: 'assistant', requested_by: c.by_name + (c.by_role === 'staff' ? ' (직원 요청)' : ' (대표)'), request_text: c.request, created_at: c.created_at, inquiry_id: null, order_no: c.order_no });
    });

    // 승인 카드 상태 → 반품 연결
    returns.forEach(function (r) { delete r._inquiry_for_ap03; });

    // 문의 공통 필드
    Object.keys(inquiries).forEach(function (k) {
      var q = inquiries[k];
      q.pending_approval_count = approvals.filter(function (a) { return a.inquiry_id === q.id && a.status === 'pending'; }).length;
      q.body_preview = q.body.length > 40 ? q.body.slice(0, 40) + '…' : q.body;
      q.messages.sort(function (a, b) { return parse(a.created_at) - parse(b.created_at); });
      q.logs.sort(function (a, b) { return parse(a.created_at) - parse(b.created_at); });
    });

    // 알림
    var noti = [
      { id: 11, kind: 'seller_alert', severity: 'warn', title: 'RT-1204-0005 회수 완료, 검수 대기', body: '고객 환불 문의 있음. 예상 환불 10,000원(승인 전 미확정). 반품·검수 화면에서 검수 결과를 입력해 주세요.', inquiry_id: 3, order_no: 'ORD-20261201-0012', approval_id: null, return_id: 5, created_by: 'agent', created_at: T('2026-12-09T11:31:00') },
      { id: 12, kind: 'relabel_required', severity: 'warn', title: '[라벨 교체] ORD-20261209-0044 주소 변경됨', body: "17:00 집하 전 라벨 재출력·교체 후 '라벨 교체 완료'를 눌러 주세요.", inquiry_id: 4, order_no: 'ORD-20261209-0044', approval_id: null, return_id: null, created_by: 'system', created_at: T('2026-12-09T15:40:19') }
    ];
    (s.extraNoti || []).forEach(function (n) { noti.push(n); });
    var read = s.readNoti || [];
    noti.forEach(function (n) {
      n.is_read = read.indexOf(n.id) >= 0;
      if (s.relabelDone && n.order_no === 'ORD-20261209-0044' && (n.kind === 'relabel_required' || n.kind === 'cutoff_summary')) n.is_read = true;
      if (n.id === 11 && rt5.status !== 'picked_up') n.is_read = true;
    });
    noti.sort(function (a, b) { return parse(b.created_at) - parse(a.created_at); });

    approvals.sort(function (a, b) { return parse(a.created_at) - parse(b.created_at); });
    return { inquiries: inquiries, approvals: approvals, orders: orders, ord: ord, returns: returns, notifications: noti };
  }

  // ---------- API (api-spec 이름 그대로. 실제 구현에서 src/api로 옮김) ----------
  function apSummary(a) { return { id: a.id, kind: a.kind, status: a.status, title: a.title, inquiry_id: a.inquiry_id, order_no: a.order_no, customer: a.customer, warnings: a.warnings, created_by: a.created_by, created_at: a.created_at, waiting_minutes: a.waiting_minutes }; }
  function inqSummary(q) { return { id: q.id, channel: q.channel, status: q.status, inquiry_type: q.inquiry_type, customer: q.customer, order_no: q.order_no, body_preview: q.body_preview, has_attachment: q.has_attachment, risk_flags: q.risk_flags, pending_approval_count: q.pending_approval_count, received_at: q.received_at, updated_at: q.updated_at, scenario: q.scenario }; }
  function user() { return st().user || null; }
  function clockInfo() {
    var ms = nowMs(), d = kst(ms), wd = d.getUTCDay(), hm = d.getUTCHours() * 60 + d.getUTCMinutes();
    var weekday = wd >= 1 && wd <= 5;
    var s = st();
    return { now: toIso(ms), source: s.clockOffsetMs ? 'api' : 'real', real_now: toIso(Date.now()), offset_sec: Math.round((s.clockOffsetMs || 0) / 1000),
      is_business_hours: weekday && hm >= 600 && hm < 1020 && !(hm >= 720 && hm < 780), before_shipping_cutoff: weekday && hm < 960, weekday: WD_EN[wd] };
  }

  var API = {
    // 1. 인증
    login: function (username, password) {
      if (!password) throw { code: 'VALIDATION', message: '비밀번호를 입력하세요.' };
      var u = username === 'owner' ? { id: 1, username: 'owner', name: '한서윤', role: 'owner' } : username === 'staff' ? { id: 2, username: 'staff', name: '민지호', role: 'staff' } : null;
      if (!u) throw { code: 'UNAUTHORIZED', message: '아이디 또는 비밀번호가 올바르지 않습니다.' };
      setSt({ user: u }); return { token: 'mock.jwt.token', user: u };
    },
    me: user,
    logout: function () { setSt({ user: null }); },
    // 2. 문의
    listInquiries: function (status) {
      var db = build(); var items = Object.keys(db.inquiries).map(function (k) { return inqSummary(db.inquiries[k]); });
      if (status) { var ss = status.split(','); items = items.filter(function (q) { return ss.indexOf(q.status) >= 0; }); }
      items.sort(function (a, b) { return parse(b.received_at) - parse(a.received_at); });
      return { items: items, total: items.length, page: 1, size: 20 };
    },
    getInquiry: function (id) {
      var db = build(); var q = db.inquiries[id]; if (!q) return null;
      var c = cust(q.customer.id); var o = q.order_no ? db.ord[q.order_no] : null;
      var inquiry = {}; for (var k in q) if (['messages', 'logs', 'tool_calls', 'runs', 'body_preview'].indexOf(k) < 0) inquiry[k] = q[k];
      return { inquiry: inquiry, customer: { id: c.id, name: c.name, phone: c.phone, talktalk_id: c.talktalk_id }, order: o, runs: q.runs.slice().reverse(), tool_calls: q.tool_calls, messages: q.messages, logs: q.logs,
        approvals: db.approvals.filter(function (a) { return a.inquiry_id === q.id; }).map(apSummary),
        returns: db.returns.filter(function (r) { return r.order_no === q.order_no; }) };
    },
    listCustomers: function () { return { items: CUSTOMERS }; },
    createInquiry: function (body) {
      var c = cust(Number(body.customer_id));
      var now = nowIso();
      return { inquiry: { id: 6, channel: body.channel, status: 'received', inquiry_type: null, customer: { id: c.id, name: c.name }, order_no: null, body: body.body, has_attachment: !!body.has_attachment, attachment_note: body.attachment_note || null, risk_flags: [], pending_approval_count: 0, received_at: now, updated_at: now, parent_inquiry_id: null, clarification_count: 0, closed_at: null },
        run: { id: 60, status: body.auto_process ? 'queued' : null }, agent_error: null };
    },
    // 3. 승인
    listApprovals: function (status) {
      var db = build(); var items = db.approvals;
      if (status) { var ss = status.split(','); items = items.filter(function (a) { return ss.indexOf(a.status) >= 0; }); }
      return { items: items.map(apSummary), total: items.length, page: 1, size: 20 };
    },
    getApproval: function (id) { var db = build(); for (var i = 0; i < db.approvals.length; i++) if (db.approvals[i].id === id) return db.approvals[i]; return null; },
    decide: function (id, req) {
      var u = user();
      if (!u || u.role !== 'owner') throw { code: 'FORBIDDEN', message: '대표(owner)만 승인·반려할 수 있습니다.' };
      var a = API.getApproval(id);
      if (!a) throw { code: 'NOT_FOUND', message: '카드가 없습니다.' };
      if (a.status !== 'pending') throw { code: 'ALREADY_DECIDED', message: '이미 결정된 카드입니다.' };
      var at = nowIso(); var steps = [];
      if (req.decision === 'approve') {
        if (a.kind === 'AP-03' && req.edits && req.edits.refund_amount !== undefined && req.edits.refund_amount !== a.action.refund_amount && !req.edits.edit_reason) throw { code: 'VALIDATION', message: '금액을 바꾸면 사유를 입력해야 합니다.' };
        if (a.kind === 'AP-06') { var body = (req.edits && req.edits.reply_body) || a.draft_reply; if (/\[[^\]]*입력\]/.test(body)) throw { code: 'VALIDATION', message: '약속 항목([ ] 칸)을 채워야 발송할 수 있습니다.' }; }
        if (a.kind === 'AP-01') { var p = (req.edits && req.edits.fee_payer) || 'seller'; steps = [{ action: 'confirm_return', ok: true, detail: { return_no: a.action.return_no, fee_payer: p } }, { action: 'schedule_pickup', ok: true, detail: { pickup_date: '2026-12-10' } }, { action: 'send_reply', ok: true, detail: { template_id: (req.edits && req.edits.reply_body) ? null : 'TPL_RETURN_CONFIRMED' } }, { action: 'send_sms', ok: true, detail: { template_id: 'SMS_PICKUP_SCHEDULED' } }]; }
        if (a.kind === 'AP-03') { var amt = (req.edits && req.edits.refund_amount !== undefined) ? req.edits.refund_amount : a.action.refund_amount; steps = [{ action: 'execute_refund', ok: true, detail: { return_no: a.action.return_no, refund_amount: amt } }, { action: 'send_reply', ok: true, detail: { template_id: 'TPL_REFUND_DONE' } }, { action: 'send_sms', ok: true, detail: { template_id: 'SMS_REFUND_DONE' } }]; }
        if (a.kind === 'AP-06') steps = [{ action: 'send_reply', ok: true, detail: { reply_body_edited: !!(req.edits && req.edits.reply_body) } }];
      } else {
        if (!req.reject_reason) throw { code: 'VALIDATION', message: '반려 사유를 고르세요.' };
        steps = req.reject_reason === 'manual' || req.reject_reason === 'hold' ? [] : [{ action: 'send_reply', ok: true, detail: { template_id: (a.reject_reasons.filter(function (r) { return r.code === req.reject_reason; })[0] || {}).template_id } }];
      }
      var d = st().decisions || {};
      d[id] = { status: req.decision === 'approve' ? 'approved' : 'rejected', decision: req.decision, edits: req.edits || null, reject_reason: req.reject_reason || null, note: req.note || null, decided_by: u.username, decided_at: at, execution_result: { steps: steps, reply_body: req.reply_body || null } };
      setSt({ decisions: d });
      var a2 = API.getApproval(id); var q = a2.inquiry_id ? build().inquiries[a2.inquiry_id] : null;
      return { approval: a2, inquiry: q ? { id: q.id, status: q.status } : null, execution_result: { steps: steps } };
    },
    // 4. 주문·반품·상품
    listOrders: function (q) {
      var db = build();
      var items = db.orders.map(function (o) { return { order_no: o.order_no, status: o.status, customer: o.customer, items_summary: o.items[0].product_name + (o.items.length > 1 ? ' 외 ' + (o.items.length - 1) + '건' : ''), total_amount: o.total_amount, paid_at: o.paid_at, shipped_at: o.shipped_at, delivered_at: o.delivered_at, relabel_required: o.relabel_required, open_return_count: db.returns.filter(function (r) { return r.order_no === o.order_no && ['completed', 'rejected', 'cancelled'].indexOf(r.status) < 0; }).length }; }).concat(BG_ORDERS);
      if (q) items = items.filter(function (o) { return o.order_no.indexOf(q) >= 0 || o.customer.name.indexOf(q) >= 0; });
      items.sort(function (a, b) { return parse(b.paid_at) - parse(a.paid_at); });
      return { items: items, total: items.length, page: 1, size: 20 };
    },
    getOrder: function (no) {
      var db = build(); var o = db.ord[no]; if (!o) return null;
      o.returns = db.returns.filter(function (r) { return r.order_no === no; });
      o.inquiries = Object.keys(db.inquiries).map(function (k) { return db.inquiries[k]; }).filter(function (q) { return q.order_no === no; }).map(function (q) { return { id: q.id, status: q.status, inquiry_type: q.inquiry_type, received_at: q.received_at }; });
      return o;
    },
    relabelDone: function (no) {
      var o = API.getOrder(no);
      if (!o) throw { code: 'NOT_FOUND', message: '주문이 없습니다.' };
      if (!o.relabel_required || o.status !== 'packed') throw { code: 'PRECONDITION', message: '라벨 교체가 필요한 주문이 아닙니다.' };
      var u = user(); setSt({ relabelDone: { at: nowIso(), by: u ? u.username : 'staff' } });
      return { order_no: no, relabel_required: false, closed_inquiry_ids: [4], messages: [{ inquiry_id: 4, message_id: 0, template_id: 'TPL_ADDRESS_CHANGED' }] };
    },
    listReturns: function () { var db = build(); return { items: db.returns, total: db.returns.length, page: 1, size: 20 }; },
    pickedUp: function (returnNo) {
      var r = build().returns.filter(function (x) { return x.return_no === returnNo; })[0];
      if (r.status !== 'pickup_scheduled') throw { code: 'PRECONDITION', message: '회수 대기 상태가 아닙니다.' };
      var rs = st().returnsState || {}; rs[returnNo] = rs[returnNo] || {}; rs[returnNo].picked_up_at = nowIso(); setSt({ returnsState: rs });
      return API.listReturns().items.filter(function (x) { return x.return_no === returnNo; })[0];
    },
    inspection: function (returnNo, result, note) {
      var r = build().returns.filter(function (x) { return x.return_no === returnNo; })[0];
      if (r.status !== 'picked_up') throw { code: 'PRECONDITION', message: '회수 완료(검수 대기) 상태가 아닙니다.' };
      var u = user(); var rs = st().returnsState || {}; rs[returnNo] = rs[returnNo] || {}; rs[returnNo].inspection = { result: result, note: note, at: nowIso(), by: u ? u.username : null }; setSt({ returnsState: rs });
      var db = build(); var r2 = db.returns.filter(function (x) { return x.return_no === returnNo; })[0];
      var ap = db.approvals.filter(function (a) { return a.kind === 'AP-03' && a.action.return_no === returnNo; })[0];
      return { return: r2, approval: ap ? apSummary(ap) : null };
    },
    listProducts: function () { return { items: PRODUCTS }; },
    getProduct: function (id) { return id === 15 ? PRODUCT_15 : null; },
    shippingToday: function () {
      var db = build(); var o = db.ord['ORD-20261209-0044'];
      var list = [{ order_no: o.order_no, status: o.status, recipient_name: mask(o.recipient.name), address1: o.recipient.address1, items_summary: '무광 세라믹 머그 ×2', relabel_required: o.relabel_required }];
      BG_ORDERS.filter(function (b) { return b.order_no.indexOf('ORD-20261209') === 0; }).forEach(function (b) { list.push({ order_no: b.order_no, status: b.status, recipient_name: mask(b.customer.name), address1: b.address1, items_summary: b.items_summary, relabel_required: false }); });
      return { date: '2026-12-09', cutoff: '16:00', to_ship: list, excluded: BG_CANCELLED };
    },
    listNotifications: function () { var n = build().notifications; return { items: n, total: n.length, unread_count: n.filter(function (x) { return !x.is_read; }).length, page: 1, size: 20 }; },
    readNotification: function (id) { var r = st().readNoti || []; if (r.indexOf(id) < 0) r.push(id); setSt({ readNoti: r }); return { id: id, is_read: true }; },
    monitorRun: function () {
      var c = clockInfo(); var d = kst(nowMs()); var hm = d.getUTCHours() * 60 + d.getUTCMinutes();
      var o = API.getOrder('ORD-20261209-0044'); var s = st(); var extra = s.extraNoti || []; var made = 0;
      var isDemoDay = c.now.slice(0, 10) === '2026-12-09';
      if (isDemoDay && hm >= 990 && o.relabel_required && !extra.some(function (n) { return n.dedupe_key === 'relabel_late:ORD-20261209-0044'; })) {
        extra.push({ id: 20, kind: 'cutoff_summary', severity: 'critical', title: '[재알림] 라벨 교체 미완료 – ORD-20261209-0044', body: '16:30이 지났는데 라벨 교체 완료가 없습니다. 17:00 집하 전에 교체해 주세요. 고객에게는 아직 완료 안내가 나가지 않았습니다.', inquiry_id: 4, order_no: 'ORD-20261209-0044', approval_id: null, return_id: null, created_by: 'monitor', created_at: c.now, dedupe_key: 'relabel_late:ORD-20261209-0044' });
        made = 1;
      }
      var summary = 0;
      if (isDemoDay && hm >= 930 && !extra.some(function (n) { return n.dedupe_key === 'cutoff_summary:2026-12-09'; })) {
        extra.push({ id: 19, kind: 'cutoff_summary', severity: 'info', title: '출고 마감 전 요약 (12/09)', body: '오늘 취소 1건(ORD-20261209-0029, 출고 목록 제외), 주소변경 1건(ORD-20261209-0044' + (o.relabel_required ? ', 라벨 교체 필요' : ', 라벨 교체 완료') + ').', inquiry_id: null, order_no: null, approval_id: null, return_id: null, created_by: 'monitor', created_at: c.now, dedupe_key: 'cutoff_summary:2026-12-09' });
        summary = 1;
      }
      setSt({ extraNoti: extra });
      return { ran_at: c.now, results: [
        { rule: 'R1_shipping_delay', notifications: 0, approvals: 0, actions: [] }, { rule: 'R2_shipment_stuck', notifications: 0, approvals: 0, actions: [] },
        { rule: 'R3_pickup_missing', notifications: 0, approvals: 0, actions: [] }, { rule: 'R4_pickup_overdue', notifications: 0, approvals: 0, actions: [] },
        { rule: 'R5_cutoff_summary', notifications: made + summary, approvals: 0, actions: [] }, { rule: 'R6_approval_reminder', notifications: 0, approvals: 0, actions: [] }] };
    },
    dashboard: function () {
      var db = build(); var by = { received: 0, processing: 0, answered: 0, in_progress: 0, awaiting_approval: 0, needs_human: 0, closed: 0 };
      Object.keys(db.inquiries).forEach(function (k) { by[db.inquiries[k].status]++; });
      var inprog = db.returns.filter(function (r) { return ['pickup_scheduled', 'picked_up', 'refund_pending'].indexOf(r.status) >= 0; }).map(function (r) { return { type: 'return', id: r.id, order_no: r.order_no, return_no: r.return_no, status: r.status, since: r.updated_at }; });
      var o = db.ord['ORD-20261209-0044']; if (o.relabel_required) inprog.push({ type: 'relabel', id: 0, order_no: o.order_no, status: 'relabel_required', since: T('2026-12-09T15:40:19') });
      return { inquiries_by_status: by, pending_approvals: db.approvals.filter(function (a) { return a.status === 'pending'; }).length, unread_notifications: db.notifications.filter(function (n) { return !n.is_read; }).length,
        in_progress: inprog, llm_usage: { date: toIso(Date.now()).slice(0, 10), used: 13, limit: 45, paused: false }, agent: { reachable: true, fake_mode: true }, clock: clockInfo() };
    },
    // 4-1. 가상 시계
    getClock: clockInfo,
    putClock: function (iso) { if (!/\+09:00$/.test(iso)) throw { code: 'VALIDATION', message: '+09:00 형식이어야 합니다.' }; setSt({ clockOffsetMs: parse(iso) - Date.now() }); return clockInfo(); },
    deleteClock: function () { setSt({ clockOffsetMs: 0 }); return clockInfo(); }
  };

  // ---------- 레이아웃 (D-033: 아이콘 레일 + 메뉴 패널 + 상단 검색·사용자 + 오른쪽 셀러 비서) ----------
  var ICON = {
    home: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1z"/>',
    check: '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    box: '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    truck: '<path d="M1 4h14v12H1zM15 9h4l3 3v4h-7"/><circle cx="5.5" cy="18.5" r="2"/><circle cx="18.5" cy="18.5" r="2"/>',
    undo: '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-15-6.7L3 13"/>',
    tag: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L2 12V2h10l8.6 8.6a2 2 0 0 1 0 2.8z"/><circle cx="7" cy="7" r="1.5"/>',
    flask: '<path d="M9 3h6M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3"/><path d="M7 15h10"/>',
    msg: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
    left: '<path d="m15 18-6-6 6-6"/>', right: '<path d="m9 18 6-6-6-6"/>',
    spark: '<path d="M12 3l1.9 5.6L19.5 10.5 13.9 12.4 12 18l-1.9-5.6L4.5 10.5l5.6-1.9z" fill="currentColor" stroke="none"/>',
    send: '<path d="M12 19V5M5 12l7-7 7 7"/>', x: '<path d="M18 6 6 18M6 6l12 12"/>', more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    ok: '<path d="M20 6 9 17l-5-5"/>', tool: '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>', reset: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>'
  };
  function icon(n, cls) { return '<svg class="i ' + (cls || '') + '" viewBox="0 0 24 24">' + (ICON[n] || '') + '</svg>'; }
  var GROUPS = [
    { key: 'home', label: '현황', icon: 'home', title: '현황', desc: '오늘 처리할 일 · 알림', items: [['dashboard.html', '현황', 'home']] },
    { key: 'cs', label: 'CS', icon: 'inbox', title: 'CS 처리', desc: '문의 · 에이전트 결과 · 승인', items: [['inquiries.html', '문의함', 'inbox', 'inq'], ['approvals.html', '승인 대기', 'check', 'apv']] },
    { key: 'order', label: '주문', icon: 'box', title: '주문·출고', desc: '주문 · 당일 출고 · 반품', items: [['orders.html', '주문 조회', 'list'], ['shipping-today.html', '당일 출고', 'truck', 'ship'], ['returns.html', '반품·검수', 'undo'], ['product-detail.html', '상품 상세', 'tag']] },
    { key: 'demo', label: '데모', icon: 'flask', title: '데모 도구', desc: '시연용 가상 입력 · 시계', items: [['simulator.html', '가상 문의 넣기', 'msg'], ['clock.html', '가상 시계', 'clock']] }
  ];
  var PAGE_CTX = null;
  function setContext(c) { var same = JSON.stringify(c) === JSON.stringify(PAGE_CTX); PAGE_CTX = c; if (!same && window.Assistant && Assistant.onContext) Assistant.onContext(c); }
  function ui() { return st().ui || {}; }
  function setUi(p) { var u = ui(); for (var k in p) u[k] = p[k]; setSt({ ui: u }); }
  function mount(active) {
    var u = user();
    if (!u && !/login\.html$/.test(location.pathname)) { location.href = 'login.html'; return; }
    var db = build();
    var counts = { inq: Object.keys(db.inquiries).filter(function (k) { var s = db.inquiries[k].status; return s === 'awaiting_approval' || s === 'needs_human' || s === 'received'; }).length,
      apv: db.approvals.filter(function (a) { return a.status === 'pending'; }).length,
      ship: db.ord['ORD-20261209-0044'].relabel_required ? 1 : 0 };
    var unread = db.notifications.filter(function (n) { return !n.is_read; }).length;
    var grp = GROUPS[0], item = GROUPS[0].items[0];
    GROUPS.forEach(function (g) { g.items.forEach(function (it) { if (it[0] === active) { grp = g; item = it; } }); });
    var page = document.getElementById('page');
    var title = page.querySelector('h1'); var crumbLeaf = item[1];
    var rail = GROUPS.map(function (g) {
      var c = 0; g.items.forEach(function (it) { if (it[3]) c += counts[it[3]] || 0; });
      return '<a href="' + g.items[0][0] + '" class="' + (g === grp ? 'on' : '') + '" title="' + g.title + '">' + icon(g.icon) + g.label + (c ? '<span class="cnt">' + c + '</span>' : '') + '</a>';
    }).join('');
    var nav = grp.items.map(function (it) {
      var c = it[3] && counts[it[3]] ? '<span class="cnt">' + counts[it[3]] + '</span>' : '';
      return '<a href="' + it[0] + '" class="' + (it === item ? 'on' : '') + '">' + icon(it[2]) + '<span>' + it[1] + '</span>' + c + '</a>';
    }).join('');
    var usage = API.dashboard().llm_usage; var pct = Math.round(usage.used / usage.limit * 100);
    var role = u.role === 'owner' ? '대표 · 승인 권한' : '파트타임 · 승인 불가';
    var uiS = ui();
    var top = document.createElement('header'); top.className = 'topbar';
    top.innerHTML = '<div class="tb-brand"><span class="logo">새</span><b>새벽살림상점</b><span class="chip-draft">CS 시안</span></div>' +
      '<div class="tb-crumb">' + grp.title + ' / <b>' + crumbLeaf + '</b></div>' +
      '<label class="tb-search">' + icon('search') + '<input id="gSearch" placeholder="주문번호, 고객명으로 주문 찾기"><kbd>Enter</kbd></label>' +
      '<div class="tb-clock"><b id="topClock"></b><span class="row" id="topBadges"></span></div>' +
      '<a class="tb-icon" href="clock.html" title="가상 시계">' + icon('clock') + '</a>' +
      '<a class="tb-icon" href="dashboard.html" title="알림 ' + unread + '건 안 읽음">' + icon('bell') + (unread ? '<span class="dot"></span>' : '') + '</a>' +
      '<button class="tb-asst" id="asstToggle" title="셀러 비서 패널 열기/닫기">' + icon('spark') + '셀러 비서</button>' +
      '<div class="tb-user"><span class="avatar ' + u.role + '">' + esc(u.name[0]) + '</span><div><b>' + esc(u.name) + '</b><small>' + role + '</small></div></div>';
    var shell = document.createElement('div'); // 저장된 선택이 없으면 폭으로 정한다: 1500px 미만은 메뉴 패널 접음(아이콘 레일만), 1200px 미만은 셀러 비서 패널도 접음
    var menuOff = uiS.menuOff !== undefined ? uiS.menuOff : window.innerWidth < 1500;
    var asstOff = uiS.asstOff !== undefined ? uiS.asstOff : window.innerWidth < 1200;
    shell.className = 'shell' + (menuOff ? ' menu-off' : '') + (asstOff ? ' asst-off' : '');
    shell.innerHTML = '<nav class="rail">' + rail + '<span class="grow"></span><button class="expand" id="menuExpand" title="메뉴 펼치기">' + icon('right') + '</button><a href="#" id="logoutBtn" title="로그아웃">' + icon('logout') + '로그아웃</a></nav>' +
      '<aside class="menu-panel"><div class="mp-head"><h2>' + grp.title + '</h2><small>' + grp.desc + '</small></div><div class="mp-nav">' + nav + '</div>' +
      '<div class="mp-foot">' +
        '<div class="mp-card"><div class="row" style="justify-content:space-between"><b>LLM 사용량(오늘)</b><span>' + pct + '%</span></div><div class="bar"><i style="width:' + pct + '%"></i></div><small style="color:#a9acd0">' + usage.used + ' / ' + usage.limit + '회 · 무료 모델 · 가짜 LLM 모드</small></div>' +
        '<div class="mp-card"><div class="row" style="justify-content:space-between"><b>화면 시안 · 목 데이터</b></div><small style="color:#a9acd0;display:block;margin:4px 0 8px">클릭 결과는 이 브라우저에만 저장됩니다.</small><button id="resetBtn">' + '데모 초기화</button></div>' +
        '<div class="mp-card mp-user"><span class="avatar ' + u.role + '">' + esc(u.name[0]) + '</span><div class="grow"><b>' + esc(u.name) + '</b><br><small>' + (u.role === 'owner' ? '대표' : '파트타임') + ' · ' + u.username + '</small></div></div>' +
        '<button class="mp-collapse" id="menuCollapse" title="메뉴 접기">' + icon('left') + '</button>' +
      '</div></aside>' +
      '<main class="main"></main><aside class="assistant" id="assistant"></aside>';
    document.body.insertBefore(shell, document.body.firstChild);
    document.body.insertBefore(top, shell);
    shell.querySelector('.main').appendChild(page);
    page.classList.add('content');
    document.getElementById('logoutBtn').onclick = function (e) { e.preventDefault(); API.logout(); location.href = 'login.html'; };
    document.getElementById('resetBtn').onclick = function () { var u2 = user(); resetSt(); if (u2) setSt({ user: u2 }); location.reload(); };
    document.getElementById('menuCollapse').onclick = function () { shell.classList.add('menu-off'); setUi({ menuOff: true }); };
    document.getElementById('menuExpand').onclick = function () { shell.classList.remove('menu-off'); setUi({ menuOff: false }); };
    var tg = document.getElementById('asstToggle');
    function syncT() { tg.classList.toggle('on', !shell.classList.contains('asst-off')); }
    tg.onclick = function () { shell.classList.toggle('asst-off'); setUi({ asstOff: shell.classList.contains('asst-off') }); syncT(); };
    syncT();
    document.getElementById('gSearch').onkeydown = function (e) { if (e.key === 'Enter') location.href = 'orders.html?q=' + encodeURIComponent(this.value.trim()); };
    drawClock(); setInterval(drawClock, 15000);
    if (!PAGE_CTX) PAGE_CTX = { page: crumbLeaf, href: active };
    var sc = document.createElement('script'); sc.src = 'assistant.js'; document.body.appendChild(sc);
  }
  function closeAssistant() { var sh = document.querySelector('.shell'); if (sh) { sh.classList.add('asst-off'); setUi({ asstOff: true }); var tg = document.getElementById('asstToggle'); if (tg) tg.classList.remove('on'); } }
  function drawClock() {
    var c = clockInfo(); var el = document.getElementById('topClock'); if (!el) return;
    el.textContent = fmt(c.now) + (c.source === 'api' ? ' (가상 시각)' : '');
    document.getElementById('topBadges').innerHTML = (c.is_business_hours ? '<span class="badge b-green">영업시간</span>' : '<span class="badge b-red">영업시간 외</span>') +
      (c.before_shipping_cutoff ? '<span class="badge b-blue">출고 마감 전</span>' : '<span class="badge b-gray">출고 마감 후</span>');
  }
  function toast(msg) {
    var t = document.querySelector('.toast'); if (!t) { t = document.createElement('div'); t.className = 'toast'; document.body.appendChild(t); }
    t.textContent = msg; t.style.display = 'block'; clearTimeout(t._h); t._h = setTimeout(function () { t.style.display = 'none'; }, 2600);
  }
  function qs(name) { var m = new RegExp('[?&]' + name + '=([^&]*)').exec(location.search); return m ? decodeURIComponent(m[1]) : null; }

  window.Mock = { API: API, mount: mount, setContext: setContext, getContext: function () { return PAGE_CTX; }, closeAssistant: closeAssistant, icon: icon, st: st, setSt: setSt, clockInfo: clockInfo, nowMs: nowMs, parse: parse, fmt: fmt, fmtDate: fmtDate, won: won, badge: badge, esc: esc, mask: mask, toast: toast, qs: qs, nowIso: nowIso,
    tplReturnConfirmed: tplReturnConfirmed, CHANNEL: CHANNEL, QTYPE: QTYPE, APKIND: APKIND, REASON: REASON, PAYER: PAYER, ACTOR: ACTOR, TOOL_KO: TOOL_KO, TOOL_KIND: TOOL_KIND, EXEC_ONLY: EXEC_ONLY, AP06_PLACEHOLDER: AP06_PLACEHOLDER, L: L };
})();
