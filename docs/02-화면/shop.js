// 고객 사이트 시안 공통: 목 상품·고객·주문, 헤더/푸터/데모 버튼. 구매 기능은 없고 누르면 안내만 한다.
var SHOP = (function () {
  var COLORS = ['#8b7dff', '#f2a48b', '#6cc5a8', '#7fb0f0', '#e6b84f', '#d98bc2', '#9aa5b8', '#f08fa0'];
  // 시드 상품 6개(SD-10~15) + 홈을 채우는 배경 상품(예시, 이미지 대신 단색+이니셜)
  var P = [
    { id: 10, nm: '원목 손잡이 세라믹 식기 4인 세트', pr: 42000, cat: '식기', c: 0, ini: '식', tag: 'BEST', stock: 23 },
    { id: 11, nm: '아카시아 원목 도마 L', pr: 32000, cat: '주방', c: 1, ini: '도', tag: 'BEST', stock: 17 },
    { id: 12, nm: '모던 사각 밀폐용기 5종 세트', pr: 19000, cat: '수납', c: 2, ini: '밀', tag: 'BEST', stock: 31 },
    { id: 13, nm: '스테인리스 수저통', pr: 12000, cat: '수납', c: 3, ini: '수', stock: 40 },
    { id: 14, nm: '무광 세라믹 머그 아이보리', pr: 11000, cat: '식기', c: 4, ini: '머', tag: 'NEW', stock: 26 },
    { id: 15, nm: '모던 사각 밀폐용기 단품 L', pr: 9000, cat: '수납', c: 5, ini: '용', tag: 'NEW', stock: 14, soldout: '화이트 L 품절' },
    { id: 20, nm: '린넨 주방 앞치마', pr: 18000, cat: '패브릭', c: 6, ini: '린', tag: 'NEW', stock: 12 },
    { id: 21, nm: '내열 유리 저그 1.2L', pr: 15000, cat: '식기', c: 7, ini: '저', stock: 20 },
    { id: 22, nm: '실리콘 주걱 3종 세트', pr: 8500, cat: '주방', c: 2, ini: '주', tag: 'BEST', stock: 50 },
    { id: 23, nm: '스테인리스 텀블러 500ml', pr: 16500, cat: '주방', c: 3, ini: '텀', tag: 'NEW', stock: 33 },
    { id: 24, nm: '면 행주 5매 세트', pr: 7000, cat: '패브릭', c: 1, ini: '행', stock: 60 },
    { id: 25, nm: '대나무 트레이 M', pr: 14000, cat: '주방', c: 4, ini: '트', tag: 'NEW', stock: 9 }
  ];
  var CUST = [
    { id: 1, code: 'C-101', name: '김도윤' }, { id: 2, code: 'C-102', name: '이수아' }, { id: 3, code: 'C-103', name: '박준호' },
    { id: 4, code: 'C-104', name: '최하린' }, { id: 5, code: 'C-105', name: '정민서' }
  ];
  var ORDERS = {
    1: [{ no: 'ORD-20261210-0087', nm: '원목 손잡이 세라믹 식기 4인 세트', st: '배송 중', trk: 'HB-6120-4471-0087', eta: '12/12', c: 0, ini: '식' }, { no: 'ORD-20261120-0012', nm: '실리콘 주걱 3종 세트', st: '배송 완료', c: 2, ini: '주' }],
    2: [{ no: 'ORD-20261207-0033', nm: '아카시아 원목 도마 L', st: '배송 완료', c: 1, ini: '도' }], 3: [{ no: 'ORD-20261204-0020', nm: '모던 사각 밀폐용기 단품 L', st: '반품 진행 중', c: 5, ini: '용' }],
    4: [{ no: 'ORD-20261209-0075', nm: '린넨 주방 앞치마', st: '상품 준비 중', c: 6, ini: '린' }], 5: [{ no: 'ORD-20261101-0003', nm: '모던 사각 밀폐용기 5종 세트', st: '배송 완료', c: 2, ini: '밀' }]
  };
  var PRESETS = [
    ['SC-01 금요일 밤 배송조회', 1, '안녕하세요 그제 주문한 식기세트 언제 오나요?? 일요일에 집들이라 토요일엔 꼭 받아야 되는데ㅠㅠ 아직 배송중으로만 떠서요', '12-11 22:40'],
    ['SC-02 원목 도마 갈라짐(사진)', 2, '도마 받아서 두 번 썼는데 옆에 금이 쭉 갔어요 사진 보냅니다. 반품하고 환불받고 싶은데 이거 배송비 제가 내야 되나요?', '12-09 10:20'],
    ['SC-03 부분 반품 환불 금액', 3, '반품한 거 어제 들어갔다고 뜨던데 환불은 언제 돼요? 그리고 얼마 돌려받는지도 알려주세요. 19000원 짜리였는데 다 들어오는 거 맞죠?', '12-09 11:30'],
    ['SC-04 출고 마감 전 주소 변경', 4, '헉 주소를 회사로 해놨어요ㅠㅠ 오늘 연차라 집으로 받아야 해요. 주소를 바꿔주실 수 있나요? 아직 안 보내셨죠??', '12-09 15:40'],
    ['SC-05 상품문의 + 재입고', 5, '이 밀폐용기 식세기 돌려도 되나요? 뚜껑도요? 그리고 화이트 L 품절이던데 언제 다시 들어와요?', '12-07 13:40']
  ];
  var won = function (n) { return n.toLocaleString('ko-KR') + '원'; };
  function me() { try { return JSON.parse(localStorage.getItem('shop_demo_me') || 'null'); } catch (e) { return null; } }
  function toast(t) { var e = document.getElementById('toast'); e.textContent = t; e.style.display = 'block'; clearTimeout(toast.h); toast.h = setTimeout(function () { e.style.display = 'none'; }, 2200); }
  function nope() { toast('데모에서는 지원하지 않아요'); }
  function thumb(p, big) { return '<div class="im" style="background:' + COLORS[p.c] + '">' + p.ini + (p.tag ? '<em>' + p.tag + '</em>' : '') + '</div>'; }
  function card(p, rk) {
    return '<a class="pc" href="#" onclick="SHOP.nope();return false">' + thumb(p).replace('</div>', (rk ? '<span class="rk">' + rk + '</span>' : '') + '</div>') +
      '<div class="nm">' + p.nm + '</div><div class="pr">' + won(p.pr) + '</div><div class="st">' + (p.soldout ? '<span class="so">' + p.soldout + '</span>' : '재고 ' + p.stock + '개') + '</div></a>';
  }
  function chrome(active, body, extra) {
    var m = me();
    var nav = [['홈', 'shop-home.html'], ['전체 상품'], ['주방'], ['식기'], ['수납'], ['패브릭']].map(function (n) { return '<a href="' + (n[1] || '#') + '" ' + (n[1] ? '' : 'onclick="SHOP.nope();return false"') + (active === n[0] ? ' class="on"' : '') + '>' + n[0] + '</a>'; }).join('');
    document.body.innerHTML =
      '<div class="top-note">12월 한정 · 5만원 이상 구매 시 무료배송 (데모 사이트, 실제 판매 없음)</div>' +
      '<header class="site"><div class="wrap hd"><a class="brand" href="shop-home.html"><i>새</i>새벽살림</a>' +
      '<label class="search">🔍&nbsp;<input placeholder="상품을 검색해 보세요"></label><span class="grow"></span>' +
      '<div class="me" id="me"></div></div><nav class="gnb"><div class="wrap">' + nav + '<span class="sp"></span><a class="mine" href="#" onclick="SHOP.nope();return false">마이페이지</a><a class="mine' + (active === '1:1 문의' ? ' on' : '') + '" href="shop-inquiry.html">1:1 문의</a></div></nav></header>' +
      body +
      '<footer class="site"><div class="wrap"><b>새벽살림상점</b> · 주방·생활 소품<br>고객센터 평일 10~17시(점심 12~13시) · 시연용 사이트이며 실제 판매·결제는 없습니다.</div></footer>' +
      '<div class="toast" id="toast"></div>' + (extra || '') + demo() + loginPop();
    renderMe();
  }
  function renderMe() {
    var m = me(), e = document.getElementById('me');
    e.innerHTML = m ? '<b>' + m.name + '</b> 님 <a class="l" href="#" onclick="SHOP.logout();return false">로그아웃</a>' : '<a class="btn sm" href="#" onclick="SHOP.openLogin();return false">로그인</a>';
  }
  function loginPop() {
    return '<div class="login-pop" id="lp" onclick="if(event.target===this)SHOP.closeLogin()"><div class="m"><h3>로그인</h3><small style="color:#7b8090">시연용입니다. 비밀번호 없이 고객을 골라 들어갑니다.</small><div class="cl">' +
      CUST.map(function (c) { return '<button onclick="SHOP.login(' + c.id + ')"><b>' + c.name + '</b><small>' + c.code + '</small></button>'; }).join('') + '</div></div></div>';
  }
  function demo() {
    return '<div class="demo" id="demo"><div class="box"><b>데모</b><p>시나리오 문의를 1:1 문의 작성 칸에 채웁니다. 보내기는 직접 누르세요.</p>' +
      PRESETS.map(function (p, i) { return '<button class="sc" onclick="SHOP.preset(' + i + ')">' + p[0] + '<small>접수 ' + p[3] + '</small></button>'; }).join('') +
      '<label>데모 시각 설정(보낼 때 적용)<input type="datetime-local"></label></div><button onclick="document.getElementById(\'demo\').classList.toggle(\'open\')">데모</button></div>';
  }
  return {
    P: P, CUST: CUST, ORDERS: ORDERS, PRESETS: PRESETS, won: won, me: me, toast: toast, nope: nope, card: card, thumb: thumb, chrome: chrome, COLORS: COLORS,
    openLogin: function () { document.getElementById('lp').classList.add('open'); }, closeLogin: function () { document.getElementById('lp').classList.remove('open'); },
    login: function (id) { var c = CUST.filter(function (x) { return x.id === id; })[0]; localStorage.setItem('shop_demo_me', JSON.stringify(c)); location.reload(); },
    logout: function () { localStorage.removeItem('shop_demo_me'); location.reload(); },
    preset: function (i) { var p = PRESETS[i]; var c = CUST.filter(function (x) { return x.id === p[1]; })[0]; localStorage.setItem('shop_demo_me', JSON.stringify(c)); localStorage.setItem('shop_demo_prefill', p[2]); location.href = 'shop-inquiry.html'; }
  };
})();
