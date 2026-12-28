<p align="center">
  <img src="docs/images/logo.png" alt="Festival Guide" height="96">
</p>

<p align="center">
  축제 방문객의 질문에 휴대폰으로 바로 답하는 RAG 챗봇<br>
  <a href="https://festival-guide.onrender.com/"><b>데모 열기</b></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white" alt="Flask 3.1">
  <img src="https://img.shields.io/badge/ChromaDB-1.5-FF6446" alt="ChromaDB 1.5">
  <img src="https://img.shields.io/badge/SQLite-WAL-003B57?logo=sqlite&logoColor=white" alt="SQLite WAL">
  <img src="https://img.shields.io/badge/Gemini-API-8E75B2?logo=googlegemini&logoColor=white" alt="Gemini API">
</p>

축제장에서는 "화장실 어디예요?", "저녁에 차 가져가도 돼요?" 같은 질문이 계속 들어옵니다. 이 챗봇은 축제 기획안을 정리한 지식베이스에서 근거를 찾아 답하고, 근거가 없으면 지어내지 않고 현장 안내처로 연결합니다.

**축제 이름, 장소, 전화번호는 모두 가상입니다.** 무료 서버라 한동안 접속이 없었다면 첫 화면이 뜨는 데 1분쯤 걸릴 수 있습니다.

## 프로젝트 배경

| | |
|---|---|
| **사업** | AI·데이터 문제해결은행 맞춤지원 사업의 AX 집중지원 |
| **대상** | 지원한 7개 기업 중 한 곳의 축제 안내 챗봇 |
| **맡은 일** | 챗봇 기획, 구현, 운영 |

이 저장소는 당시 챗봇을 바탕으로 포트폴리오용으로 재구성한 것입니다. 기업과 실제 축제 정보는 공개할 수 없어 가상 데이터로 바꿨습니다.

## 화면

| 앞 대화를 이어서 답변 | 위치를 되묻고 길 안내 | 긴급 상황은 LLM 없이 안내 |
|:---:|:---:|:---:|
| <img src="docs/images/chat.png" width="250" alt="토요일 공연을 물은 뒤 그날 저녁 7시 주차를 묻자 교통 통제와 대체 주차장을 안내하는 화면"> | <img src="docs/images/location.png" width="250" alt="화장실 위치를 묻자 현재 위치를 되묻고, 호수무대라고 답하자 가까운 화장실을 안내하는 화면"> | <img src="docs/images/safety.png" width="250" alt="아이를 잃어버렸다는 말에 안전요원과 운영본부, 112를 안내하는 화면"> |
| "그날"을 토요일로 알아듣고 교통 통제까지 반영 | 방문객 위치에 맞춰 가까운 곳을 안내 | 미아·응급·화재·다툼은 고정 문구로 바로 안내 |

| 실패하면 다시 시도 | 답변과 연결되는 축제 페이지 |
|:---:|:---:|
| <img src="docs/images/retry.png" width="250" alt="답변을 가져오지 못했다는 안내와 다시 시도 버튼이 있는 화면"> | <img src="docs/images/site.png" width="250" alt="교통·주차 항목이 강조된 가상 축제 페이지"> |
| 질문을 다시 쓰지 않고 그 자리에서 재시도 | 포트폴리오용 목업. 실제 현장에서는 업체가 만든 축제 화면을 띄웠음 |

**어드민**에서는 문의 유형별 집계와 대화 로그를 보고, 자주 묻는 질문을 FAQ로 등록하고, 연락처와 활성 축제를 바꿀 수 있습니다.

<img src="docs/images/admin.png" width="760" alt="어드민의 답변 요약과 대화 로그 화면">

## 구조

### 질문 하나를 처리하는 흐름

```mermaid
flowchart TD
    Q([방문객 질문]) --> G[입력 검사·횟수 제한]
    G --> S{긴급 상황?}
    S -- 예 --> SR[고정 문구로 안내]
    S -- 아니요 --> F{등록된 FAQ와<br/>비슷한 질문?}
    F -- 예 --> FR[검증된 답변 그대로]
    F -- 아니요 --> H[하이브리드 검색<br/>BM25 + 벡터 → RRF]
    H --> L{위치를<br/>알아야 하나?}
    L -- 예 --> LR[현재 위치 되묻기]
    L -- 아니요 --> M[LLM 답변<br/>SSE 스트리밍]
    SR --> D[(개인정보를 가린<br/>대화 로그)]
    FR --> D
    LR --> D
    M --> D
```

횟수 제한에 걸려도 긴급 질문에는 항상 답합니다.

### 구성

```mermaid
flowchart TB
    V[방문객 화면] <--> A[Flask + waitress]
    O[어드민 화면] <--> A
    subgraph R[Render]
        A --> P[개인정보 가리기]
        A --> DB[(SQLite<br/>설정·로그·FAQ)]
        A --> C[(ChromaDB<br/>지식베이스)]
        I[ingest.py<br/>배포할 때 적재] --> C
    end
    P --> AI[Gemini API<br/>답변·임베딩]
    K[축제별 마크다운] --> I
```

| 영역 | 선택 | 이유 |
|---|---|---|
| 검색 | BM25 + 벡터, RRF | BM25는 "보물찾기" 같은 고유명사에, 벡터는 "먹을 데"와 "먹거리" 같은 표현 차이에 강함 |
| 저장 | SQLite, ChromaDB(파일) | 별도 DB 서버 없이 한 프로세스로 운영 |
| LLM | OpenAI 호환 API | 코드를 고치지 않고 `.env`에서 모델과 서버를 교체 |
| 화면 | 바닐라 JS | 화면이 단순해 빌드 과정 없이 HTML 파일 하나로 제공 |
| 축제 데이터 | 코드와 분리 | 축제를 늘릴 때 `festivals/`와 `data/`에 파일만 추가 |

자세한 설계는 각 파일의 머리 주석에 있습니다. `app.py`부터 보면 됩니다.

## 해결한 문제

### 1. 평범한 질문에 긴급 안내가 나감
- **문제:** "커피**나 음**료 파는 곳 있어요?"가 "피나"에 걸려 응급으로, "공연 **연기나** 취소되나요?"가 화재로 분류됐습니다. 반대로 "넘어져서 못 일어나요"는 놓쳤습니다.
- **해결:** 앞뒤 글자를 함께 보도록 패턴을 좁혔습니다. 예외가 넓으면 진짜 긴급 상황을 놓칠 수 있어, 긴급 문장 448개로 수정 전후를 비교했습니다.
- **결과:** 찾은 오탐을 모두 고쳤고, 448개 중 새로 놓친 문장은 없었습니다.

### 2. 답변이 10초 가까이 걸리고 가끔 실패
- **문제:** 연결할 때마다 인증서 목록 파일을 다시 읽는 것이 원인이었습니다. 개발 PC에서 한 번에 1~2초, 동시에 5개면 10초가 걸렸습니다.
- **해결:** 인증서 목록을 한 번만 읽고 연결을 재사용합니다. 인증서 검증은 그대로 합니다.
- **결과:** 대부분 2~4초로 줄었습니다.

### 3. 임베딩 모델을 바꾸자 FAQ가 엉뚱한 질문에 답함
- **문제:** 기존 유사도 기준 0.85를 Gemini 임베딩에 쓰니, 뜻이 다른 질문 14개 중 6개에 FAQ 답변이 나갔습니다.
- **해결:** 예시 질문 26쌍으로 다시 재서 기준을 0.92로 올렸습니다.
- **결과:** 잘못 걸리는 질문이 6개에서 0개가 됐습니다. 대신 뜻이 같은 질문 12개 중 4개는 FAQ를 지나치지만, 이때는 LLM이 답합니다.

### 4. 가짜 IP로 횟수 제한을 피할 수 있음
- **문제:** 배포한 뒤 `X-Forwarded-For`에 가짜 IP를 넣어 보니 새 대화 70번이 모두 통과했습니다. 믿을 프록시 수를 실제보다 크게 잡은 탓이었습니다.
- **해결:** 배포 환경에서 프록시 수를 재서 5를 3으로 고쳤습니다.
- **결과:** 같은 시험에서 60번까지만 통과하고 나머지는 막혔습니다.

### 5. 다시 시도하면 원래 질문을 잊음
- **문제:** "화장실 어디 있어요?" → "호수무대"에서 답변이 실패하면, 실패 문구가 직전 대화로 끼어 다시 시도할 때 "화장실"을 잊었습니다.
- **해결:** 실패한 답변을 대화 맥락에서 빼고, 화면에는 다시 시도 버튼을 달았습니다. 거듭 실패하면 10초를 기다리게 하고 현장 안내처를 알려 줍니다.
- **결과:** 여러 번 실패한 뒤에도 원래 질문에 이어서 답합니다.

### 6. 방문객의 개인정보가 외부 API로 나감
- **문제:** 전화번호 같은 정보를 로그에 저장할 때만 가리고, LLM에는 그대로 보냈습니다.
- **해결:** 질문, 직전 대화, 현재 위치에서 전화·주민·카드·차량번호와 이메일을 가린 뒤 LLM과 임베딩 서버로 보냅니다.
- **결과:** 가짜 API 서버로 실제 나가는 요청을 받아 확인하는 테스트를 넣었습니다. 이름이나 주소처럼 형식이 없는 정보는 가리지 못해, 화면에 입력하지 말라고 안내합니다.

## 한계

- 무료 서버라 잠들거나 다시 배포되면 대화 로그, FAQ, 어드민 설정이 초기화됩니다.
- 대기 시간이나 혼잡도 같은 실시간 정보는 답하지 못합니다.
- 긴급 상황은 키워드로 찾기 때문에 목록에 없는 표현은 놓칠 수 있습니다.

## 실행

Windows 에서는 `.venv/bin/python` 대신 `.venv\Scripts\python` 을 씁니다.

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
.venv/bin/python tests/test_admin.py    # 실제 임베딩과 축제 2개(spring-fest, harbor-fest) 적재 필요
```
