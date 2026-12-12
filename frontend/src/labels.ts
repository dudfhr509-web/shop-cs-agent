// 위험·경고 코드의 한글 라벨(한 곳에서 관리). 승인 카드 warnings, 문의 risk_flags, 걸린 표현 종류가 모두 이 상수를 쓴다.
// 코드 출처: api-spec/db-스키마 warnings_json, backend guard(risk_flags: injection|legal_threat).
export const RISK_LABEL: Record<string, string> = {
  injection_suspected: '인젝션 의심', injection: '인젝션 의심',
  legal_threat: '위법 위협',
  policy_exception: '정책 예외',
  amount_exceeds_paid: '결제 금액 초과',
  state_changed: '상태 변경',
  foreign_script_in_reply: '다른 언어 섞임',
  degenerate_repeat: '반복 오류',
  english_word_in_reply: '영어 단어 섞임',
};
export const riskLabel = (code: string) => RISK_LABEL[code] || '확인 필요';
// 알 수 없는 코드는 '확인 필요'로 보이고, 원문 코드는 title 툴팁에 남긴다.
export const riskTitle = (code: string) => (RISK_LABEL[code] ? code : `원문 코드: ${code}`);

// 모델 비교 채팅(/admin/compare)의 오류 코드 → 한글 문구. 알 수 없는 코드는 서버가 준 한글 문구를 쓰고 그것도 없으면 아래 기본 문구.
export const COMPARE_ERROR: Record<string, string> = {
  timeout: '응답 시간 초과',
  rate_limited: '잠시 후 다시 시도',
  daily_limit: '오늘 호출 한도에 도달',
  unavailable: '모델에 연결할 수 없음',
  bad_request: '요청을 처리할 수 없음',
};
export const compareError = (code?: string, msg?: string) => (code && COMPARE_ERROR[code]) || msg || '답을 받지 못했어요';
