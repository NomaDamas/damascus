# 코딩 에이전트 벤치마크 연동 기능 요구사항 명세 (v1)

이 문서는 새로 개발하는 코딩 에이전트를 로컬 AA-복제 벤치마크
(Harbor/Pier 기반, Terminal-Bench 2.0 / DeepSWE / SWE-Atlas)에서 평가 가능하게
만들기 위한 **기능 요구사항(FR)** 을 정의한다.

우선순위: **MUST**(없으면 벤치 불가) / **SHOULD**(없어도 돌지만 공정성·신뢰도·운영성 좌우).

평가 단위는 "**코딩 하네스 + 모델**" 조합이며, 각 조합을 balanced48 프로파일
(터미널16 + DeepSWE16 + SWE-Atlas16 = 48태스크) × 3회 = 144 유효 태스크로 측정한다.

---

## 0. 통합 방식 (택1)
- **FR-0.1 (MUST)** 다음 중 하나로 하네스에 연결 가능해야 한다.
  - (a) 하네스의 설치형 에이전트 인터페이스 구현(설치 스크립트 + 실행 커맨드 빌더), 또는
  - (b) `--agent-import-path`로 로드되는 커스텀 어댑터 클래스 제공(입력 주입·실행·로그수집 담당).
- **FR-0.2 (MUST)** 컨테이너 이미지에 사전 설치되어 있거나, 어댑터가 런타임에 자체 설치 가능해야 한다(오프라인/인터넷 차단 고려 → 바이너리 번들 권장).

## 1. 호출 계약 (Invocation Contract)
- **FR-1.1 (MUST)** 단일 비대화형 호출로 태스크 1건 수행: `agent run --model <M> [옵션] -- "<INSTRUCTION>"`(또는 stdin 주입). 실행 후 자동 종료.
- **FR-1.2 (MUST)** 지시문(자연어 태스크 설명)을 인자 또는 stdin으로 수신(수 KB 처리).
- **FR-1.3 (MUST)** 작업 디렉터리 `/app`(리포 체크아웃)에서 동작. 별도 지정 없이 현재 디렉터리를 대상 리포로 간주.
- **FR-1.4 (SHOULD)** 최대 턴/스텝 상한 인자(`--max-turns` 등) 준수.

## 2. 모델·프로바이더 주입
- **FR-2.1 (MUST)** `--model <id>`로 모델 지정. 하드코딩 금지.
- **FR-2.2 (MUST)** 자격증명·엔드포인트를 환경변수로 외부 주입 받아 사용.
  - OpenAI 호환: `OPENAI_API_KEY`, `OPENAI_BASE_URL`
  - Anthropic: `ANTHROPIC_API_KEY` 또는 OAuth 토큰(`CLAUDE_CODE_OAUTH_TOKEN` 등)
  - OpenRouter: `OPENROUTER_API_KEY`
  - 최소한 키/베이스URL을 env로 바꿔 프로바이더 교체가 가능해야 함.
- **FR-2.3 (MUST)** `provider/model` 형식(예: `openrouter/z-ai/glm-5.2`) 또는 provider별 model id 파싱·라우팅.
- **FR-2.4 (SHOULD)** 추론 노브 노출: `--effort low|medium|high|xhigh|max`(또는 `reasoning_effort`), `--thinking`. **공정 비교의 핵심.** 미지원이면 "미지원"으로 명시 가능해야 함.

## 3. 실행 환경·권한
- **FR-3.1 (MUST)** 권한 자동승인/비대화 모드 지원(예: `--dangerously-skip-permissions`, `permission-mode=bypassPermissions`). 매 명령 확인 요구 시 실격.
- **FR-3.2 (MUST)** `/app` 내 파일 읽기·쓰기·편집 및 셸 명령 실행.
- **FR-3.3 (MUST)** 인터넷 차단 + egress proxy 환경에서 동작. 모델 API 호출은 주입된 base_url/proxy로만. 임의 외부 접속 의존 금지.
- **FR-3.4 (MUST)** 작업공간 외부(시스템)로의 파괴적 변경 금지.

## 4. 태스크 산출물 계약 (채점 가능성)
- **FR-4.1 (MUST, 코드수정 태스크)** 해결책을 `/app` 내 실제 파일 변경(diff/patch)으로 남긴다. verifier가 패치를 적용·테스트 가능해야 함.
- **FR-4.2 (MUST, QnA 태스크)** 최종 답을 지정 경로·형식으로 출력(예: `/logs/agent/answer.txt`에 `<<FINAL_ANSWER>> … <<FINAL_ANSWER>>` 태그). 채팅 출력만으로 종료 금지.
- **FR-4.3 (SHOULD)** 새 브랜치 생성·커밋 등 지시문 내 절차적 요구 수행 가능.

## 5. 종료·타임아웃
- **FR-5.1 (MUST)** 명확한 종료코드: 정상=0, 실패/오류=비0.
- **FR-5.2 (MUST)** 외부 부과 실행 타임아웃 존중(SIGTERM 시 안전 종료). kill 후 좀비 프로세스·컨테이너 없이 정리 가능.
- **FR-5.3 (MUST)** 무한 루프·행(hang) 금지: 진전 없으면 스스로 종료하거나 최소한 타임아웃에 걸려 종료(부분 산출물 보존).

## 6. 로그·관측성 (채점 신뢰도)
- **FR-6.1 (MUST)** 실행 로그를 `/logs/agent/`에 남긴다.
- **FR-6.2 (SHOULD)** 스텝 단위 구조화 로그(JSON stream): 추론/도구호출/명령/결과.
- **FR-6.3 (MUST)** 실패 원인이 로그에서 식별 가능해야 한다. 특히 아래를 구분할 신호를 남길 것.
  - 인증 실패(401), 프로바이더 레이트리밋(429/quota), 크레딧 부족 → 운영 무효(모델 실패로 오분류 금지, 재시도/제외 대상)
  - 에이전트 자체 오류/타임아웃 → 유효 실패
- **FR-6.4 (MUST)** 비밀값 레댁션: 토큰/키가 로그·트라젝토리에 평문 노출 금지.

## 7. 재현성·비용 (권장)
- **FR-7.1 (SHOULD)** 동일 태스크·모델·설정에서 재현 가능하도록 버전·시드 고정 노출.
- **FR-7.2 (SHOULD)** 토큰 사용량·비용 리포팅.
- **FR-7.3 (SHOULD)** 사용한 실제 설정(model, effort, thinking, 버전)을 결과 메타로 기록.

## 8. 리소스·동시성 (비기능)
- **FR-8.1 (MUST)** cpu/메모리/스토리지 제한 하의 컨테이너에서 동작.
- **FR-8.2 (SHOULD)** 여러 인스턴스 동시 실행 시 상호 간섭 없음(전역 상태·포트 충돌 회피).

---

## 수용 기준 (Acceptance)
새 에이전트는 다음을 통과하면 벤치 연동 완료로 본다.
1. `agent run --model <M> -- "<task>"` 를 격리 컨테이너·인터넷차단·권한자동 환경에서 실행 → 파일변경 또는 answer 파일 산출 후 종료코드 반환.
2. env로 키/베이스URL 교체 시 다른 프로바이더로 동작.
3. verifier(pytest / LLM 심판)가 산출물을 채점 가능.
4. 인증/레이트리밋 실패가 로그로 구분 식별 가능.
5. 외부 타임아웃에 걸리면 안전 종료(행·좀비 없음).

---

## 부록: 레퍼런스 하네스 실행 예시
기존 연동 하네스의 실제 컨테이너 내 호출 형태(참고용).

- **claude-code**: `claude --print --output-format=stream-json --permission-mode=bypassPermissions --disallowedTools EnterPlanMode -- "<INSTRUCTION>"` (env: `CLAUDE_FORCE_OAUTH=1`, `CLAUDE_CODE_OAUTH_TOKEN`; effort 기본 high + adaptive thinking)
- **codex**: `--agent codex --model <m>` (env: `OPENAI_API_KEY`, `OPENAI_BASE_URL`; `reasoning_effort` 미지정 시 codex 기본 medium)
- **opencode**: `opencode --model=<provider>/<model> run --format=json --thinking --dangerously-skip-permissions -- "<INSTRUCTION>"` (env: 프로바이더 키; provider/model 등록 후 실행)

## 부록: 공정성 라벨링
결과 표·스코어보드에는 조합별로 아래 세팅값을 반드시 병기한다(공정 비교용).
- 모델 사이즈(공개 시), reasoning/effort 세팅(명시/기본/미지원), 하네스 종류.
- 하네스별 effort 기본이 다름에 유의: claude-code 기본 `high`, codex 기본 `medium`, opencode는 effort tier 없이 reasoning on(`--thinking`).
- 로컬 AA-복제(부분집합) 결과이며 공식 AA 리더보드와 동일시 불가(officialAAParityClaim=false).
