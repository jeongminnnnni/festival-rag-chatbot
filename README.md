# Festival RAG Chatbot

축제 방문객 문의에 1차로 답하는 RAG 챗봇 데모.

- **처리 흐름**: 입력 가드 → 안전 라우터(긴급 상황은 LLM 없이 고정 문구) → FAQ 캐시 → 하이브리드 검색(BM25 + 벡터, RRF) → 위치 되묻기 → LLM 스트리밍 답변 → 로그
- **구성**: Flask + waitress, SQLite(WAL), ChromaDB, OpenAI 호환 LLM API, SSE 스트리밍, 바닐라 JS 화면
- **어드민**: 활성 축제 전환, 테스트 모드, FAQ 캐시 관리, 대화 로그·KPI 요약

자세한 설계는 각 파일의 머리 주석에 있어요 (시작점: `app.py`).

## 상태

- [x] 엔진·화면 코드
- [x] 가상 축제 데이터 `spring-fest` (`data/{id}/{id}_kb.md`, `festivals/{id}.json`, `festivals/{id}_location.md`)
- [ ] 두 번째 가상 축제 `harbor-fest` (`tests/test_admin.py` 에 필요)
- [x] Gemini API 연동 코드
- [x] 실제 키로 답변·`FAQ_THRESHOLD` 확인 (예시 질문 기준)
- [x] 요청 횟수 제한 (대화·IP·하루 전체)
- [x] LLM 전송 전 개인정보 마스킹 (전화·주민·카드·차량번호, 이메일)

## 실행

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env              # PORT, ADMIN_PASSWORD 등 채우기
.venv/bin/python ingest.py <축제 ID>
.venv/bin/python app.py
```

API 키 없이 화면과 흐름만 보려면 `LLM_MODE=mock`, `EMBED_MODE=mock`으로 두세요.

Gemini 를 쓰려면 `.env` 에 아래처럼 넣고, 확인한 뒤 지식베이스를 다시 적재합니다.

```
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_KEY=<발급받은 키>
LLM_MODE=openai
LLM_MODEL=gemini-3.5-flash-lite
LLM_MAX_TOKENS=2048
EMBED_MODE=openai
EMBED_MODEL=gemini-embedding-2
FAQ_THRESHOLD=0.92
```

```bash
.venv/bin/python llm.py                 # 키·모델 확인
.venv/bin/python ingest.py <축제 ID>
```

## 배포 (Render 무료 플랜)

설정은 `render.yaml` 에 있습니다.

1. Render 대시보드에서 **New → Blueprint** 로 이 저장소를 고릅니다.
2. `LLM_API_KEY`(Gemini 키)와 `ADMIN_PASSWORD`(긴 무작위 값)를 입력합니다.
3. 배포가 끝나면 `/api/admin/status` 의 `proxy_hops` 값으로 `PROXY_COUNT` 를 맞춥니다.

무료 플랜은 15분 동안 접속이 없으면 잠들고, 그때 대화 로그·FAQ·어드민 설정이 초기화됩니다.

## 테스트

```bash
.venv/bin/python tests/test_router.py   # LLM·DB 없이 실행
.venv/bin/python tests/test_location.py # LLM·DB 없이 실행
.venv/bin/python tests/test_llm.py      # 가짜 서버로 실행 (키 필요 없음)
.venv/bin/python tests/test_limits.py   # 요청 횟수 제한 (키 필요 없음)
.venv/bin/python tests/test_links.py    # 답변 아래 연결 페이지 (키 필요 없음)
.venv/bin/python tests/test_admin.py    # 축제 데이터 적재 필요
```
