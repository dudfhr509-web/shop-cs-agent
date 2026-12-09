// Stop hook: Claude가 작업을 끝내려 할 때 커밋 안 된 변경이 있으면 멈추지 못하게 하고,
// CLAUDE.md 기록 규칙(devlog → 커밋)을 따르라고 돌려보낸다.
import { execSync } from 'node:child_process';

let input = '';
process.stdin.on('data', (c) => (input += c));
process.stdin.on('end', () => {
  let data = {};
  try { data = JSON.parse(input || '{}'); } catch {}
  // 이미 한 번 돌려보낸 뒤라면 무한 반복을 막기 위해 통과
  if (data.stop_hook_active) process.exit(0);

  let status = '';
  try { status = execSync('git status --porcelain', { encoding: 'utf8' }).trim(); }
  catch { process.exit(0); } // git 레포가 아니면 검사하지 않음

  if (!status) process.exit(0);

  process.stderr.write(
    '커밋되지 않은 변경이 있습니다:\n' + status + '\n\n' +
    'CLAUDE.md 2번(기록 규칙)과 4번(커밋 규칙)대로 처리하세요: ' +
    'docs/devlog/오늘날짜.md에 기록 → 필요하면 결정-기록.md 갱신 → ' +
    '비밀값이 없는지 git diff --cached로 확인 → 작업 단위별로 커밋 → remote가 있으면 push.'
  );
  process.exit(2);
});
