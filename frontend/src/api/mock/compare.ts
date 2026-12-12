// 모델 비교 채팅 목(mock). 질문에 '오류'가 들어 있으면 Gemma 가 '응답 시간 초과'로 실패한다. 응답 중 화면을 볼 수 있게 3초쯤 걸린다.
import type { CompareResult } from '../../types';

export function compare(message: string, budget: number): Promise<{ results: CompareResult[] }> {
  const think = (n: string) => (budget > 0 ? `${n}: 질문의 핵심을 먼저 정리한다. 고객이 원하는 것은 정확한 안내와 정중한 말투다. 약속할 수 없는 날짜는 쓰지 않는다. (생각 길이 ${budget})` : '');
  const short = message.length > 24 ? message.slice(0, 24) + '…' : message;
  const q = `안녕하세요, 고객님. “${short}” 문의 주셔서 감사합니다. 확인 후 정확한 내용을 안내드리겠습니다. 불편을 드려 죄송합니다.`;
  const g = `고객님, 안녕하세요. 새벽살림상점입니다. “${short}” 건에 대해 말씀하신 내용을 확인했습니다. 먼저 불편을 드린 점 진심으로 사과드리며, 담당자가 확인하는 대로 가장 빠르게 다시 안내드리겠습니다. 다시 한번 양해 부탁드립니다. 감사합니다.`;
  return new Promise((ok) => setTimeout(() => ok({
    results: [
      { model: 'qwen', label: 'Qwen', ok: true, answer: q, thinking: think('Qwen'), elapsed_sec: 4.2, tokens: 214, chars: q.length },
      message.includes('오류')
        ? { model: 'gemma', label: 'Gemma', ok: false, error_code: 'timeout', error_message: '응답 시간 초과' }
        : { model: 'gemma', label: 'Gemma', ok: true, answer: g, thinking: think('Gemma'), elapsed_sec: 7.8, tokens: 331, chars: g.length },
    ],
  }), 3000));
}
