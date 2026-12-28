"""Flask 앱: 축제 설정을 읽고 공개 화면·API 와 어드민 API 를 둠.

축제 방문객 문의에 1차로 답하는 RAG 챗봇의 진입점. 서버 시작 때 축제 설정을 읽고 DB 를 준비하고
모든 축제의 검색 인덱스를 메모리에 올린 뒤 waitress 로 실행함. 질문 1개의 처리 흐름은 chat.py.

    .venv/bin/python app.py      waitress 로 실행 (포트는 .env 의 PORT)

[1] 개요
    - 축제 정보를 정리한 표준 마크다운을 지식베이스로 삼아 방문객 문의에 1차로 답하는 챗봇
    - 답변 방식 = RAG: 질문과 관련된 지식베이스 청크를 찾고(검색) LLM 이 찾은 내용으로만 답을 씀(생성)
    - 원칙
        1. 지식베이스에 있는 것만 답함. 없으면 지어내지 않고 안내처·안내팀으로 연결
        2. 긴급 상황(미아·응급·화재·다툼)은 LLM 을 거치지 않고 고정 문구로 답함 (router.py 머리 주석 [1])
        3. 축제마다 다른 것은 코드 밖(festivals/, data/)에 둠. 축제를 늘릴 때 코드를 고치지 않음
    - 구성
        구성             쓰는 사람       하는 일
        방문객 화면      방문객(휴대폰)  질문, 빠른 질문 칩, 스트리밍 답변, 참고 자료·연결 페이지, 피드백, 연락처
        어드민 화면      축제 운영자     활성 축제 전환, 테스트 모드, 시연 기준일, 연락처, FAQ 캐시, 요약·대화 로그
        지식베이스 적재  데이터 담당자   표준 마크다운을 청크로 나눠 벡터 DB 에 넣음 (ingest.py, 서버와 따로 실행)
        답변 엔진        (서버 내부)     가드 → 안전 분류 → FAQ 캐시 → 검색 → 위치 되묻기 → LLM 답변 → 로그
    - 기술 구성
        영역          기술                       비고
        서버          Flask + waitress           포트 1개
        대화·설정 DB  SQLite (WAL 모드)          db/chatbot.db 파일 하나 (db.py 머리 주석 [1])
        벡터 DB       ChromaDB PersistentClient  db/chroma/ 파일 저장, 별도 서버 없음
        답변 LLM      OpenAI 호환 API            모델은 .env 의 LLM_MODEL (llm.py 머리 주석 [1])
        임베딩        OpenAI 호환 API            모델은 .env 의 EMBED_MODEL
        화면          정적 HTML + 바닐라 JS      프레임워크·빌드 도구 없음, Flask 가 직접 서빙
        답변 전송     SSE 스트리밍               만들어지는 대로 글자를 보냄 (chat.py 머리 주석 [2])

[2] 폴더 구조
    (루트)/
     ├─ app.py              진입점: 라우트, 어드민 인증, 서버 실행 (이 파일)
     ├─ chat.py             질문 1개 처리 순서 (/api/chat)
     ├─ router.py           LLM 없는 규칙 분류: 안전·카테고리·문의 유형 10종·실시간·위치 질문
     ├─ rag.py              하이브리드 검색(BM25 + 벡터 → RRF), FAQ 캐시 조회, 프롬프트 만들기
     ├─ location.py         위치 응대: 되묻기, 사용자 위치 알아듣기, 경로 행 고르기, 위치 규칙 프롬프트
     ├─ llm.py              LLM 호출 (답변 생성·임베딩, OpenAI 호환 API). mock 모드 포함
     ├─ limits.py           요청 횟수 제한 (세션·IP별)
     ├─ db.py               SQLite: 설정·세션·대화 로그·피드백·FAQ 캐시, 개인정보 마스킹
     ├─ ingest.py           지식베이스 적재 명령 (서버와 따로 실행)
     ├─ static/             공개 파일: index.html(방문객 화면), fonts/(Pretendard 경량판, LICENSE.txt)
     ├─ private/admin.html  어드민 화면 (/admin 에서 로그인한 뒤에만 내려 줌)
     ├─ festivals/          축제별 설정 {id}.json, 위치 응대 규칙 {id}_location.md
     ├─ data/{id}/          지식베이스 원본 {id}_kb.md
     ├─ db/                 chroma/(벡터 DB), chatbot.db (둘 다 실행하면 생김)
     ├─ tests/              자동 시험 (tests/common.py 머리 주석 [1])
     ├─ requirements.txt    chromadb, Flask, python-dotenv, requests, waitress (버전 고정)
     └─ .env.example        환경변수 견본 → .env 로 복사 ([3])

[2-1] 파일 관계
        브라우저 ──► app.py ──► chat.py ──┬─► router.py    (분류)
                                          ├─► location.py  (위치 응대)
                                          ├─► rag.py       (검색·프롬프트) ──► llm.py (임베딩)
                                          │                      └──────────► location.py (위치 규칙 프롬프트)
                                          ├─► llm.py       (답변 생성)
                                          └─► db.py        (세션·로그)
        ingest.py ──► llm.py (임베딩) ──► db/chroma/ 에 저장   (서버와 따로 실행)
    - 부르는 방향은 한쪽으로만 흐름 (app → chat → 부품). 부품끼리는 거의 서로 부르지 않음
    - 한 가지 일은 한 곳에서만 함
        - LLM·임베딩 호출 = llm.py, SQLite 접근 = db.py
        - 위치 응대 판단 = location.py (DB 는 모름. 위치 저장은 chat.py)
        - 활성 축제 ID 읽기 = db.get_festival_id()

[3] 설치·실행
    Python 3.10 이상 (dict | None 같은 타입 표기를 씀).

        python3 -m venv .venv
        .venv/bin/pip install -r requirements.txt
        cp .env.example .env              # 값 채우기
        .venv/bin/python ingest.py <축제 ID>   # 지식베이스 적재 (ingest.py 머리 주석 [1])
        .venv/bin/python app.py           # http://localhost:<PORT>/ 방문객 화면, /admin 어드민

    - LLM 없이 화면·흐름만 볼 때는 LLM_MODE=mock, EMBED_MODE=mock (적재도 mock 으로 해야 함)
    - EMBED_MODE·EMBED_MODEL 을 바꾸면 지식베이스를 다시 적재함 (다른 임베딩으로 적재된 컬렉션이 있으면 서버가 시작하지 않음)
    - 시작할 때 festivals/*.json 검사, DB 준비, 모든 축제의 인덱스 적재를 하고, 틀리면 [오류] 메시지로 멈춤
    - 설정·코드를 바꾸면 재시작. 화면 파일(static/, private/)과 어드민에서 바꾼 값은 재시작 없이 반영
    - WARNING: Flask debug 모드는 쓰지 않음 (원격 코드 실행 취약점)

[4] 환경변수 (.env)
    키별 설명·기본값·예시는 .env.example. 여기는 요약.
        키                   뜻
        PORT                 서버 포트 1개 (필수, 기본값 없음)
        ADMIN_PASSWORD       어드민 비밀번호 (아이디 admin). 비우면 어드민 503. 코드·로그에 남기지 않음
        LLM_MODE             mock(가짜 답변) | openai
        LLM_BASE_URL         OpenAI 호환 API 주소, /v1 까지
        LLM_API_KEY          API 키 (Gemini 등). 비우면 인증 헤더 없이 부름
        LLM_MODEL            답변 생성 모델 (openai 모드에서 필수)
        LLM_MAX_TOKENS       답변 길이 상한 (기본 800, 추론 토큰 포함)
        LLM_MAX_CONCURRENCY  LLM 동시 호출 수 (기본 2)
        EMBED_MODE           mock(가짜 벡터) | openai. 바꾸면 다시 적재
        EMBED_API_KEY        임베딩 서버가 답변 서버와 다를 때의 API 키
        EMBED_MODEL          임베딩 모델. 바꾸면 다시 적재, FAQ 도 다시 임베딩
        RATE_*, PROXY_COUNT  요청 횟수 제한 ([6-1])
        FAQ_THRESHOLD        FAQ 캐시 적용 기준 코사인 유사도 (기본 0.85)

[5] API 목록
    라우트별 요청·응답은 각 함수의 docstring. 오류 응답은 {"error": 화면에 보여 줄 문구} + 4xx·5xx.

    공개 (인증 없음)
        메서드·경로          하는 일
        GET  /               방문객 화면 (static/index.html)
        GET  /static/<파일>  로고·글꼴 등 정적 파일
        POST /api/session    세션 발급·이어 쓰기 (직전 대화, 화면용 축제 설정)
        POST /api/chat       질문 → 답변 SSE 스트리밍 (이벤트 형식은 chat.py 머리 주석 [2])
        POST /api/feedback   해결됐어요/아니요

    어드민 (Basic Auth. 응답에 Cache-Control: no-store, X-Frame-Options: DENY)
        메서드·경로                    하는 일
        GET    /admin                  어드민 화면 (private/admin.html)
        GET    /api/admin/status       활성 축제, 테스트 모드, 시연 기준일, 연락처, 축제·문의 유형 목록, 모델
        POST   /api/admin/festival     활성 축제 전환
        POST   /api/admin/test-mode    테스트 모드 켜기·끄기
        POST   /api/admin/demo-date    시연 기준일 정하기·해제
        POST   /api/admin/contacts     활성 축제 연락처 변경·기본값으로 되돌리기
        GET    /api/admin/faq          FAQ 목록
        POST   /api/admin/faq          FAQ 추가 (질문을 임베딩해 저장)
        PUT    /api/admin/faq/<id>     FAQ 수정
        DELETE /api/admin/faq/<id>     FAQ 삭제
        GET    /api/admin/faq/test?q=  질문 하나가 어떤 FAQ 에 몇 점으로 걸리는지 (저장 안 함)
        GET    /api/admin/logs         대화 로그·집계 (필터, 더 보기)

    - festival·test-mode·demo-date·contacts 는 성공하면 GET /api/admin/status 와 같은 형식을 돌려줌
      (어드민 화면이 그 값으로 다시 그림)
    - 다른 화면에 챗봇만 넣을 때는 공개 API 3개(/api/session, /api/chat, /api/feedback)만 부르면 됨

[6] 보안·개인정보
    - 개인정보 가림: 대화를 DB 에 저장하기 전에 주민번호·카드번호·전화번호·이메일·차량번호를 [전화번호] 같은 표시로 바꿈
      (db.mask_pii. 가리는 값은 db.py 머리 주석 [1])
    - LLM·임베딩 서버로 보내는 방문객 글(질문·직전 대화·현재 위치)도 같은 규칙으로 가림 (rag.embed_query, rag.build_messages).
      분류(router)는 서버 안에서만 하므로 원문으로 함 ("[차량번호]" 의 '차량' 이 주차 키워드에 걸리지 않게)
      NOTE: 정규식이라 이름·주소·계좌번호는 가리지 못함
    - ChromaDB 사용 통계(텔레메트리) 전송도 끔 (ingest.chroma_client)
    - 어드민 접근
        - Basic Auth (아이디 admin, 비밀번호 .env 의 ADMIN_PASSWORD). 비밀번호는 코드·로그에 남기지 않음.
          비교는 hmac.compare_digest (_same)
        - 화면 파일은 private/ 에 두고 /admin 에서 로그인한 뒤에만 내려 줌 (static/ 에 두면 /static/admin.html 로 그냥 열림)
        - 응답에 Cache-Control: no-store(브라우저에 저장 안 함), X-Frame-Options: DENY(다른 사이트에 끼워 넣기 금지)
        - 설정을 바꾸는 요청은 JSON 만 받음 → 다른 사이트의 폼 전송으로 설정이 바뀌는 것(CSRF)을 막음
        - 어드민 화면은 로그 내용을 textContent 로만 넣음 (방문객이 쓴 HTML·스크립트가 실행되지 않음)
    - 공개 API: 세션 UUID 는 서버가 uuid4 로 발급. 피드백은 자기 세션의 답변에만 남길 수 있음 (db.add_feedback)
    - 서버 보호: debug 모드 안 씀, 요청 본문 16KB·질문 300자 제한, LLM 동시 호출 수 제한 (llm.py 머리 주석 [3])
    - WARNING: 운영 전에 보완할 것
        - HTTPS 가 없으면 Basic Auth 비밀번호가 암호화되지 않고 오감
          → HTTPS 뒤에 두거나 별도 로그인으로 교체 (admin_required)
        - 로그아웃 기능이 없음 (브라우저를 닫으면 풀림)
        - CORS 설정이 없음 → 지금은 같은 주소에서 연 화면만 API 를 부를 수 있음

[6-1] 요청 횟수 제한 (limits.py. 넘으면 429 + Retry-After)
        대상                한도 (기본)                    .env 키
        대화 하나의 질문    1분 10번                       RATE_SESSION_PER_MIN
        IP 하나의 질문      1분 60번                       RATE_IP_PER_MIN
        IP 하나의 새 대화   1분 60번                       RATE_IP_PER_MIN (따로 셈)
        하루 전체 질문      1000번 (DB 로 세어 재시작해도 이어짐, 자정에 풀림)  RATE_DAILY_TOTAL
        어드민 로그인 실패  IP 하나에 5분 10번             (고정)
    - 안전 질문(미아·응급·화재·다툼)은 한도를 넘어도 고정 문구로 답함. LLM 을 부르지 않으므로 비용이 없음
    - 공용 와이파이·통신사망은 여러 사람이 IP 하나를 함께 쓰므로 IP 한도를 대화 한도보다 넉넉히 둠
    - 프록시(호스팅·Cloudflare Tunnel) 뒤에서는 PROXY_COUNT 를 정해야 방문객 IP 로 셈. 안 정하면 모두가 한 IP 로 보임
      맞추는 법: PROXY_COUNT 를 넉넉히(5) 두고 브라우저로 /api/admin/status 를 열어 proxy_hops 를 봄 → 그 수로 바꿈
      WARNING: 실제보다 크게 두면 방문객이 X-Forwarded-For 를 붙여 IP 를 속일 수 있음

[7] 축제 설정 파일 (festivals/{id}.json)
    서버 시작 때 festivals/*.json 을 모두 읽음 (load_festivals).
    파일 이름 = 축제 ID = ChromaDB 컬렉션 이름 = data/{id}/ 폴더 이름.
    새 축제는 기존 json 을 복사해 고침. 새 축제 추가 절차 전체는 ingest.py 머리 주석 [4].

        키                    필수  내용
        id                    O     축제 ID. 파일 이름과 같아야 함
        name                  O     정식 이름. 프롬프트에도 들어감
        short_name                  화면 머리글에 쓰는 짧은 이름 (없으면 name)
        period                O     {"start", "end"} (YYYY-MM-DD). 프롬프트의 축제 날짜·요일 계산에 씀
        logo                        축제 로고 주소. 있으면 화면에서 축제 이름 대신 보여 줌
        welcome                     첫 인사 문구
        quick_questions       O     첫 화면 빠른 질문 칩. LLM·임베딩 실패 때 대체 칩으로도 씀
        help_desk             O     안전 고정 문구(미아·응급 등)의 안내처 (예: 가까운 안전요원이나 행사장 본부)
        info_desk             O     일반 문의 안내처. 근거가 없을 때 "여기에 문의" 로 씀 (예: 행사장 본부)
        staff_contact               안내팀 {"label", "phone"} (아래)
        emergency_contacts          화면에 띄울 그 밖의 연락처 [{"label", "phone"}] (119·112 등)
        page_links          O     답변 아래 연결 페이지 (아래)
        link_labels                 page_links 키별 링크 글자 (아래)
        notices                     운영 공지 (아래)
        prompt_notes                이 축제에만 덧붙이는 답변 지시 목록 → 프롬프트의 "[이 축제의 추가 지시]"
        location              O     위치 되묻기 문구·칩·기준점 낱말 (키별 뜻은 location.py 머리 주석 [1])
        _note, official_site        사람용 메모 (코드는 읽지 않음)

    - staff_contact: 안전 고정 문구, 근거가 없을 때의 문의처, 신고·분실물 답변에 "안내팀(번호)"로 들어가고
      화면 연락처 맨 앞에 뜸. 번호를 비우면 답변에 넣지 않음 (staff_phone)
    - page_links: "home" + 지식베이스 카테고리 6개(행사기본정보, 프로그램·공연, 부스·존, 편의시설, 교통·주차,
      운영·안전)별 주소 (https://... 또는 이 서버의 경로 /...). 카테고리 키가 없으면 home.
      선택 키 "혼잡도" = 실시간 혼잡도 페이지 → 혼잡도 질문을 이 페이지로 연결
      (없으면 "실시간 정보는 아직 제공하지 않아요"로 답함. router.py 머리 주석 [3])
    - link_labels: 예 {"교통·주차": "주차 안내 페이지 보기"}. 적은 키는 화면 기본 글자("축제 페이지에서 자세히 보기") 대신
      이 글자로 보이고, LLM 에도 답변 끝에서 이 링크를 가리키라고 지시함
    - notices: [{"patterns": [정규식, ...], "text", "exclude"?, "link"?, "link_label"?}]
        - 지식베이스를 다시 적재할 틈이 없을 때 운영 기준을 급히 넣는 용도. 다음 지식베이스 갱신 때 kb.md 로 옮김
          (link 는 그 섹션의 "페이지:" 줄로)
        - 질문(띄어쓰기 제거)이나 직전 질문이 patterns 에 걸리면 text 를 [근거] 맨 앞에 넣음. patterns 가 비면 항상.
          exclude 에 걸리는 질문은 뺌 (예: 일정 공지에서 주차 질문 제외)
        - text 끝에 [운영 기준, 날짜] 를 붙임 (다른 근거와 다르면 LLM 이 운영 기준을 우선함)
        - link·link_label: 이 공지가 걸린 질문의 연결 페이지와 링크 글자.
          목록 앞쪽 공지가 우선, 혼잡도 질문은 실시간 혼잡도 페이지가 우선
        - 정규식이 틀리면 서버가 시작하지 않음
    - prompt_notes 는 말하는 방식만 씀 (예: 일정 변동 안내 덧붙이기). 사실(운영 기준)은 notices 나 kb.md 에
    - location: 시작 때 location.check_config 가 ask_first·first_choices 형식과 정규식을 검사함
    - 어드민에서 바꾼 연락처는 DB 에 따로 저장되고 json 은 바뀌지 않음 (festival_config, db.py 머리 주석 [2])
    - 축제 전환: 어드민이 고른 활성 축제 하나만 응대함 (DB settings 의 active_festival).
      서버 시작 때 모든 축제의 컬렉션을 올려 두므로 전환에 재시작이 필요 없음.
      축제 ID 는 db.get_festival_id() 한 곳에서만 읽음 → 축제별 URL 방식으로 바꿀 지점

[8] 코드를 고칠 때 알아둘 점
    - rag.py 가 ingest.chroma_client 를 가져다 씀 (적재·검색이 같은 DB 위치를 쓰도록).
      ingest.py 를 고칠 때 이 함수가 서버에서도 쓰인다는 점 주의
    - 위치 응대는 location.py 한 곳에 있음: 위치 규칙 읽기(load_rules, 서버 시작 때 load_festivals 가 부름),
      되묻기 판단(chat.py 가 부름), 위치 규칙 프롬프트(rag.build_messages 가 부름).
      위치 질문인지 가르는 router.location_intent 만 다른 분류와 함께 router.py 에 둠
    - 축제 하나의 파일이 두 폴더에 나뉨: festivals/ 는 Git 에 올리는 설정, data/ 는 Git 에서 빼는 원천 데이터 (의도한 구조)
    - 같은 축제 문구가 json 과 location.md 양쪽에 나옴: 되묻기 문구·칩은 json 의 location, 그 대답별 안내는 location.md.
      하나를 바꾸면 다른 쪽도 맞춤

[9] 용어
        용어            뜻
        RAG             관련 문서를 먼저 찾아 그 내용으로 LLM 이 답을 쓰게 하는 방식 (검색 증강 생성)
        청크            검색 단위 문서 조각. 여기서는 섹션 하나, 표 하나, 하루치 시간표 하나
        임베딩·벡터     글의 의미를 숫자 목록으로 바꾼 것. 의미가 비슷한 글끼리 가까움
        BM25            겹치는 낱말이 많고 드문 낱말일수록 점수가 높은 키워드 검색
        RRF             여러 검색 순위를 1/(60+순위) 점수의 합으로 합치는 방법 (rag.RRF_K)
        토큰·문맥 한도  LLM 이 읽는 글 단위(한글 약 1.5자)와 한 번에 읽는 최대 분량. 프롬프트는 4,096토큰에 맞춤
        프롬프트        LLM 에 보내는 지시문과 자료 전체 (답변 규칙 + 근거 청크 + 직전 대화 + 질문)
        SSE             서버가 답변을 만들어지는 대로 조금씩 보내는 방식 (text/event-stream)
        FAQ 캐시        어드민이 등록한 검증 답변. 비슷한 질문이면 LLM 없이 그 답을 그대로 씀
        활성 축제       지금 응대하는 축제 하나 (settings 의 active_festival)
        테스트 대화     테스트 모드를 켜 둔 동안 시작한 세션 (is_test=1). 집계에서 빠짐, '테스트만' FAQ·시연 기준일 적용
        시연 기준일     테스트 대화에서만 '오늘'로 볼 날짜
        문의 유형       inquiry_type. 로그·KPI 용 10종 + 기타 (router.py [2])
        카테고리        category. 지식베이스 섹션 분류 6종 (검색·연결 페이지용)
        처리 유형       handling_type. 즉시답변 / 페이지연결 / 현장조치
        신뢰도 태그     kb.md 항목의 [원문]·[추정]·[기획안에 없음]·[불일치]·[운영 기준] (rag.py [3])
        연결 페이지     답변 아래 링크 (linked_page). page_links, kb.md 의 "페이지:" 줄, notices 의 link 에서 고름
        안내처·안내팀   help_desk·info_desk = 현장 장소, staff_contact = 전화 연락처
        되묻기          길찾기·주차 질문에서 위치를 모를 때 한 번만 위치를 묻는 것 (location.py [1])
"""
import functools
import hmac
import json
import logging
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, make_response, request, send_from_directory

import chat
import db
import limits
import llm
import location
import rag
import router

load_dotenv()

ROOT = Path(__file__).resolve().parent
FESTIVALS_DIR = ROOT / "festivals"
PRIVATE_DIR = ROOT / "private"      # 어드민 화면. static/ 에 두면 로그인 없이 열리므로 따로 두고 /admin 에서만 내려 줌
# festivals/{id}.json 필수 키. 빠지면 시작하지 않음 (머리 주석 [7])
REQUIRED_KEYS = ["id", "name", "period", "help_desk", "info_desk", "quick_questions", "page_links", "location"]
# /api/session 으로 화면에 내려 보내는 축제 설정 키 (나머지는 서버에서만 씀)
PUBLIC_KEYS = ["id", "name", "short_name", "period", "logo", "welcome",
               "quick_questions", "info_desk", "staff_contact", "emergency_contacts", "page_links"]
MAX_QUESTION_CHARS = 300    # 질문 글자 수 상한 (화면 입력칸도 300자)
SHOWN_TURNS = 10        # 새로고침 때 화면에 다시 보여 줄 직전 대화 턴 수 (질문+답변 = 1턴)
THREADS = 8             # waitress 스레드 수. SSE 답변 하나가 끝날 때까지 스레드 하나를 차지함
ADMIN_USER = "admin"    # Basic Auth 아이디 (고정)
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")    # 비워 두면 어드민 화면·API 모두 503
LOG_PAGE_SIZE = 50      # 어드민 로그 한 번에 내려 줄 건수 (더 보기 단위)

# 요청 횟수 제한 (머리 주석 [6-1]). 0 이면 제한하지 않음
RATE_SESSION_PER_MIN = int(os.getenv("RATE_SESSION_PER_MIN", "10"))
RATE_IP_PER_MIN = int(os.getenv("RATE_IP_PER_MIN", "60"))
RATE_DAILY_TOTAL = int(os.getenv("RATE_DAILY_TOTAL", "1000"))
PROXY_COUNT = int(os.getenv("PROXY_COUNT", "0"))        # 앞에 있는 프록시 수
chat_by_session = limits.Limiter(RATE_SESSION_PER_MIN, 60)
chat_by_ip = limits.Limiter(RATE_IP_PER_MIN, 60)
session_by_ip = limits.Limiter(RATE_IP_PER_MIN, 60)
login_fails = limits.Limiter(10, 300)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")


# ---------- 축제 설정 ----------

def load_festivals() -> dict[str, dict]:
    """festivals/{id}.json 을 모두 읽어 검사하고 위치 응대 규칙을 붙임.

    서버 시작 때 한 번 부름. 설정이 틀리면 [오류] 메시지를 내고 프로세스를 끝냄 (서버가 시작하지 않음).
    검사: 필수 키(REQUIRED_KEYS), id 와 파일 이름 일치, location 설정(location.check_config),
    notices 정규식, {id}_location.md 가 있는지와 섹션 태그(location.load_rules).

    Returns:
        {축제 ID: 축제 설정}. 설정에 location_rules·route_rows(위치 규칙·경로 행)와
        staff_phone(답변에 넣을 안내팀 글자)를 덧붙임
    """
    festivals = {}
    for path in sorted(FESTIVALS_DIR.glob("*.json")):
        festival = json.loads(path.read_text(encoding="utf-8"))
        missing = [k for k in REQUIRED_KEYS if k not in festival]
        if missing:
            sys.exit(f"[오류] {path.name} 에 없는 항목: {missing}")
        if festival["id"] != path.stem:
            sys.exit(f"[오류] {path.name} 의 id '{festival['id']}' 가 파일 이름과 다릅니다")
        location.check_config(festival, path.name)
        festival["location_rules"], festival["route_rows"] = location.load_rules(FESTIVALS_DIR / f"{festival['id']}_location.md")
        festival["staff_phone"] = staff_phone(festival.get("staff_contact"))
        for notice in festival.get("notices", []):      # 운영 공지 정규식이 틀렸으면 시작 때 바로 멈춤
            for pattern in notice.get("patterns", []) + notice.get("exclude", []):
                try:
                    re.compile(pattern)
                except re.error as e:
                    sys.exit(f"[오류] {path.name} notices 의 정규식 '{pattern}' 이 잘못됐습니다: {e}")
        festivals[festival["id"]] = festival
    if not festivals:
        sys.exit("[오류] festivals/ 에 축제 설정(json)이 없습니다")
    return festivals


def staff_phone(contact: dict | None) -> str:
    """답변에 넣을 "안내팀(번호)" 글자를 만듦.

    사람이 처리해야 하는 일(안전·고장·분실물)과 근거가 없을 때의 문의처 안내에 쓰임.

    Args:
        contact: 축제 설정의 staff_contact ({"label", "phone"}) 또는 None
    Returns:
        "{label}({phone})" (예: "안내팀(02-000-0000)"). 번호가 비었으면 "" → 답변에 번호를 넣지 않음
    """
    contact = contact or {}
    return f"{contact['label']}({contact['phone']})" if contact.get("phone") else ""


def festival_config(festival_id: str) -> dict:
    """응대에 쓸 축제 설정을 돌려줌.

    어드민이 연락처를 바꿨으면(db.get_contacts) json 기본값 대신 그 값을 끼움 (화면 표시·답변 모두).
    /api/session·/api/chat 은 FESTIVALS[...] 대신 이 함수를 씀.

    Args:
        festival_id: 축제 ID (예: "spring-fest")
    Returns:
        축제 설정. 바꾼 연락처가 있으면 staff_contact·emergency_contacts·staff_phone 을 덮어쓴 사본
    """
    festival = FESTIVALS[festival_id]
    contacts = db.get_contacts(festival_id)
    if contacts is None:
        return festival
    return {**festival, **contacts, "staff_phone": staff_phone(contacts.get("staff_contact"))}


# 서버 시작 처리 (머리 주석 [4-1]): 축제 설정 → DB 준비 → 활성 축제 확인 → 검색 인덱스. 하나라도 틀리면 멈춤
FESTIVALS = load_festivals()
db.init_db(default_festival=next(iter(FESTIVALS)))      # 처음 만드는 DB 면 이름순 첫 축제가 활성 축제
if db.get_festival_id() not in FESTIVALS:
    sys.exit(f"[오류] 활성 축제 '{db.get_festival_id()}' 의 설정 파일이 festivals/ 에 없습니다")
for _id in FESTIVALS:
    # 축제마다 컬렉션·BM25 인덱스를 메모리에 올림. 적재 안 된 축제나 임베딩 모델이 다르면 RuntimeError
    rag.load_festival(_id)
if not ADMIN_PASSWORD:
    log.warning("ADMIN_PASSWORD 가 .env 에 없어 어드민(/admin)을 쓸 수 없습니다")

app = Flask(__name__, static_folder="static")     # static/ 의 파일은 /static/... 으로 공개 (로고·글꼴)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024    # 요청 본문 상한 16KB (질문은 300자라 충분)
app.json.ensure_ascii = False


def active_session(session_uuid) -> dict | None:
    """세션 UUID 가 지금 활성 축제의 세션이면 세션 정보를 돌려줌.

    Args:
        session_uuid: 브라우저가 보낸 값 (None·숫자 등 아무 값이나 올 수 있음)
    Returns:
        db.get_session 의 세션 정보. 없는 UUID 이거나 그 사이 어드민이 활성 축제를 바꿨으면 None
        (새 대화를 시작해야 함)
    """
    session = db.get_session(str(session_uuid or ""))
    if session is None or session["festival_id"] != db.get_festival_id():
        return None
    return session


def too_many(message: str, wait: int) -> Response:
    """429 응답. wait 는 다시 해도 되는 때까지 남은 초 (Retry-After)."""
    resp = jsonify(error=message, code="too_many")
    resp.status_code = 429
    resp.headers["Retry-After"] = str(wait)
    return resp


def chat_limit(session_uuid: str, festival: dict) -> Response | None:
    """질문 횟수 한도를 넘었으면 429 응답, 아니면 None (횟수를 셈)."""
    if 0 < RATE_DAILY_TOTAL <= db.questions_today():
        log.warning("하루 질문 한도 %d 번을 넘음", RATE_DAILY_TOTAL)
        now = datetime.now()
        midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time())
        return too_many(f"오늘 챗봇이 답할 수 있는 횟수를 모두 썼어요. {rag.contact_text(festival)}에 문의해 주세요.",
                        int((midnight - now).total_seconds()) + 1)
    wait = chat_by_session.hit(session_uuid) or chat_by_ip.hit(limits.ip_key(request.remote_addr))
    return too_many(f"질문이 너무 빨라요. {wait}초 뒤에 다시 물어봐 주세요.", wait) if wait else None


# ---------- 공개 화면·API ----------

@app.get("/")
def index():
    """방문객 화면 static/index.html 을 내려 줌 (공개)."""
    return app.send_static_file("index.html")


@app.post("/api/session")
def api_session():
    """대화 세션을 이어 쓰거나 새로 발급함 (공개).

    저장해 둔 세션이 아직 유효하면 직전 대화와 함께 이어 주고, 아니면 새 UUID 를 발급함.
    화면의 "새 대화" 버튼은 session_uuid 없이 부름.

    Request:
        {"session_uuid": 브라우저에 저장해 둔 UUID 또는 null}
    Response:
        200 {"session_uuid",
             "history": [{"role": "user"|"assistant", "content", "failed"}, ...] (최근 SHOWN_TURNS 턴, 오래된 것부터),
             "festival": 활성 축제 설정 중 PUBLIC_KEYS (어드민이 바꾼 연락처 반영)}
        429 {"error", "code": "too_many"}: 한 IP 에서 새 대화를 너무 많이 만듦 (이어 쓰기는 세지 않음)
    """
    body = request.get_json(silent=True) or {}
    session = active_session(body.get("session_uuid"))
    if session:
        session_uuid = session["session_uuid"]
        history = chat.shown_history(session_uuid, SHOWN_TURNS)
    else:
        wait = session_by_ip.hit(limits.ip_key(request.remote_addr))
        if wait:
            return too_many(f"새 대화를 너무 많이 시작했어요. {wait}초 뒤에 다시 해 주세요.", wait)
        session_uuid, history = db.create_session(), []
    festival = festival_config(db.get_festival_id())
    return jsonify(session_uuid=session_uuid, history=history,
                   festival={k: festival.get(k) for k in PUBLIC_KEYS})


@app.post("/api/chat")
def api_chat():
    """질문 하나에 답변을 SSE 로 스트리밍함 (공개).

    Request:
        {"session_uuid": ..., "message": 질문 (앞뒤 공백을 뺀 1~300자)}
    Response:
        200 text/event-stream. 이벤트 형식은 chat.py 머리 주석 [2]
        400 {"error"}: 빈 질문, 300자 초과
        400 {"error", "code": "invalid_session"}: 없는 세션이거나 활성 축제가 바뀜
            → 화면이 새 세션을 받아 같은 질문을 한 번 다시 보냄
        429 {"error", "code": "too_many"}: 횟수 제한 (머리 주석 [6-1]). 안전 질문은 막지 않음
    """
    body = request.get_json(silent=True) or {}
    question = str(body.get("message") or "").strip()
    if not question:
        return jsonify(error="질문을 입력해 주세요."), 400
    if len(question) > MAX_QUESTION_CHARS:
        return jsonify(error=f"질문은 {MAX_QUESTION_CHARS}자 이내로 입력해 주세요."), 400

    session = active_session(body.get("session_uuid"))
    if session is None:
        return jsonify(error="대화가 만료됐어요. 새 대화를 시작해 주세요.", code="invalid_session"), 400

    festival = festival_config(session["festival_id"])
    if not router.check_safety(question)[0]:        # 미아·응급 등은 한도를 넘어도 항상 답함
        blocked = chat_limit(session["session_uuid"], festival)
        if blocked:
            return blocked

    # no-cache·X-Accel-Buffering: 브라우저·프록시(nginx 등)가 답변을 모아 두지 않고 바로 흘려보내게 함
    return Response(chat.answer(session, festival, question),
                    mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/feedback")
def api_feedback():
    """답변에 해결됐어요/아니요 피드백을 남김 (공개).

    자기 세션의 답변에만 남길 수 있음 (db.add_feedback). 다시 누르면 덮어씀.

    Request:
        {"session_uuid": ..., "message_id": 답변 id (done 이벤트의 message_id), "resolved": true|false}
    Response:
        200 {"ok": true}
        400 {"error"}: message_id 가 정수가 아니거나 resolved 가 true/false 가 아님
        404 {"error"}: 이 세션의 답변이 아님
    """
    body = request.get_json(silent=True) or {}
    message_id, resolved = body.get("message_id"), body.get("resolved")
    if not isinstance(message_id, int) or not isinstance(resolved, bool):
        return jsonify(error="message_id(숫자)와 resolved(true/false)가 필요해요."), 400
    if not db.add_feedback(str(body.get("session_uuid") or ""), message_id, resolved):
        return jsonify(error="이 대화의 답변이 아니에요."), 404
    return jsonify(ok=True)


# ---------- 어드민 (Basic Auth) ----------

def admin_required(view):
    """어드민 라우트에 Basic Auth 를 씌우는 데코레이터.

    아이디 ADMIN_USER("admin"), 비밀번호 ADMIN_PASSWORD. 응답에 캐시 금지·끼워 넣기 금지 헤더를 붙임.
    어드민 로그인 방식을 바꿀 때는 이 함수를 고침.

    Args:
        view: 감쌀 Flask 뷰 함수
    Returns:
        감싼 뷰. 인증 실패면 401 (WWW-Authenticate 로 브라우저 로그인 창을 띄움),
        ADMIN_PASSWORD 가 비었으면 503, 비밀번호를 여러 번 틀린 IP 면 429 (모두 text/plain)
    """
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if not ADMIN_PASSWORD:
            return Response("ADMIN_PASSWORD 가 .env 에 없어 어드민을 쓸 수 없습니다.", 503, mimetype="text/plain")
        ip = limits.ip_key(request.remote_addr)
        wait = login_fails.wait(ip)         # 막힌 동안에는 맞는 비밀번호도 받지 않음 (맞았는지 알 수 없게)
        if wait:
            return Response(f"로그인을 여러 번 틀렸습니다. {wait}초 뒤에 다시 하세요.", 429, mimetype="text/plain",
                            headers={"Retry-After": str(wait)})
        auth = request.authorization
        if not (auth and _same(auth.username, ADMIN_USER) and _same(auth.password, ADMIN_PASSWORD)):
            if auth:                        # 로그인 창을 띄우기 전의 첫 요청은 세지 않음
                login_fails.hit(ip)
            return Response("로그인이 필요합니다.", 401, mimetype="text/plain",
                            headers={"WWW-Authenticate": 'Basic realm="chatbot-admin", charset="UTF-8"'})
        resp = make_response(view(*args, **kwargs))
        resp.headers["Cache-Control"] = "no-store"      # 대화 로그를 브라우저 캐시에 남기지 않음
        resp.headers["X-Frame-Options"] = "DENY"        # 다른 사이트 화면(iframe)에 끼워 넣지 못하게 함
        return resp
    return wrapper


def _same(given: str | None, expected: str) -> bool:
    """두 글자를 hmac.compare_digest 로 비교함 (걸리는 시간으로 비밀번호를 짐작하지 못하게)."""
    return hmac.compare_digest((given or "").encode(), expected.encode())


def _admin_status() -> dict:
    """어드민 상태 (키는 admin_status 참고). 설정을 바꾸는 어드민 API 도 이 값으로 응답함."""
    demo = db.get_demo_date()
    festival_id = db.get_festival_id()
    festival = festival_config(festival_id)
    return {"active_festival": festival_id, "test_mode": db.is_test_mode(),
            "demo_date": demo.isoformat() if demo else None,
            # 활성 축제의 연락처 (화면 하단·안전 답변에 쓰는 값). is_default=False 면 어드민이 바꾼 값
            "contacts": {"staff_contact": festival.get("staff_contact"),
                         "emergency_contacts": festival.get("emergency_contacts") or [],
                         "is_default": db.get_contacts(festival_id) is None},
            # X-Forwarded-For 에 남은 주소 수 (PROXY_COUNT 까지만 보임). PROXY_COUNT 를 맞출 때 봄
            "proxy_hops": len([h for h in request.headers.get("X-Forwarded-For", "").split(",") if h.strip()]),
            "inquiry_types": router.INQUIRY_TYPES + [router.OTHER_TYPE],
            "festivals": [{"id": f["id"], "name": f["name"]} for f in FESTIVALS.values()],
            "llm": {"mode": llm.LLM_MODE, "model": llm.model_name(), "embed": llm.embed_model_name()}}


@app.get("/admin")
@admin_required
def admin():
    """어드민 화면 private/admin.html 을 내려 줌 (로그인한 뒤에만)."""
    return send_from_directory(PRIVATE_DIR, "admin.html")


@app.get("/api/admin/status")
@admin_required
def admin_status():
    """어드민 상태를 돌려줌.

    Response:
        200 {"active_festival", "test_mode", "demo_date": "YYYY-MM-DD" | null,
             "contacts": {"staff_contact", "emergency_contacts", "is_default": 어드민이 안 바꿨으면 true},
             "inquiry_types": 문의 유형 10종 + 기타, "festivals": [{"id", "name"}],
             "llm": {"mode", "model", "embed"}}
    """
    return jsonify(_admin_status())


# NOTE: 설정을 바꾸는 요청은 JSON 만 받음 (Content-Type 이 JSON 이 아니면 get_json 이 None → 400).
# 다른 사이트가 폼 전송으로 브라우저에 저장된 로그인 정보를 이용해 설정을 바꾸는 것(CSRF)을 막음

@app.post("/api/admin/festival")
@admin_required
def admin_festival():
    """활성 축제를 바꿈.

    방문객의 진행 중 대화는 다음 질문 때 invalid_session 을 받고, 화면이 자동으로 새 세션을 받음.

    Request:
        {"festival_id": festivals/ 에 있는 축제 ID}
    Response:
        200 admin_status 와 같은 형식, 400 {"error"}: 없는 축제
    """
    festival_id = (request.get_json(silent=True) or {}).get("festival_id")
    if festival_id not in FESTIVALS:
        return jsonify(error="없는 축제예요."), 400
    db.set_festival_id(festival_id)
    log.info("활성 축제 전환 → %s", festival_id)
    return jsonify(_admin_status())


@app.post("/api/admin/test-mode")
@admin_required
def admin_test_mode():
    """테스트 모드를 켜고 끔.

    켜 둔 동안 새로 시작한 세션은 sessions.is_test=1 로 기록됨 (이미 시작한 세션은 그대로).
    로그 조회·집계는 기본으로 테스트 세션을 뺌. 리허설·시연에 씀.

    Request:
        {"on": true|false}
    Response:
        200 admin_status 와 같은 형식, 400 {"error"}: on 이 true/false 가 아님
    """
    on = (request.get_json(silent=True) or {}).get("on")
    if not isinstance(on, bool):
        return jsonify(error="on(true/false)이 필요해요."), 400
    db.set_test_mode(on)
    log.info("테스트 모드 → %s", "켜짐" if on else "꺼짐")
    return jsonify(_admin_status())


@app.post("/api/admin/demo-date")
@admin_required
def admin_demo_date():
    """시연 기준일을 정하거나 해제함.

    테스트 세션에서만 '오늘'을 이 날짜로 봄 (chat._today). 실제 방문객 대화에는 적용되지 않음.
    이미 끝난 축제를 진행 중인 것처럼 시연할 때 테스트 모드와 함께 켬.

    Request:
        {"date": "YYYY-MM-DD"} (예: "2026-05-03") 또는 {"date": null}(해제)
    Response:
        200 admin_status 와 같은 형식, 400 {"error"}: date 키가 없거나 날짜 형식이 틀림
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or "date" not in body:
        return jsonify(error="date(YYYY-MM-DD 또는 null)가 필요해요."), 400
    try:
        day = date.fromisoformat(body["date"]) if body["date"] else None
    except (TypeError, ValueError):
        return jsonify(error="날짜는 YYYY-MM-DD 형식이어야 해요."), 400
    db.set_demo_date(day)
    log.info("시연 기준일 → %s", day or "해제")
    return jsonify(_admin_status())


# 연락처 이름·번호 최대 글자 수, 비상 연락처 최대 개수
CONTACT_LABEL_MAX, CONTACT_PHONE_MAX, EMERGENCY_MAX = 20, 20, 5
PHONE_RE = re.compile(r"^[0-9][0-9\-]*$")       # 숫자로 시작하는 숫자·하이픈 (예: 119, 02-000-0000, 010-0000-0000)


def _clean_contact(item) -> dict | None:
    """연락처 하나({"label", "phone"})를 검사하고 앞뒤 공백을 정리함. 틀리면 None."""
    if not isinstance(item, dict):
        return None
    label = str(item.get("label") or "").strip()
    phone = str(item.get("phone") or "").strip()
    if not (0 < len(label) <= CONTACT_LABEL_MAX) or not (0 < len(phone) <= CONTACT_PHONE_MAX) or not PHONE_RE.match(phone):
        return None
    return {"label": label, "phone": phone}


@app.post("/api/admin/contacts")
@admin_required
def admin_contacts():
    """활성 축제의 안내팀·비상 연락처를 바꾸거나 기본값으로 되돌림.

    바꾼 값은 DB settings 의 contacts:{축제 ID} 에 저장되고 json 파일은 바뀌지 않음 (db.py 머리 주석 [2]).
    바로 반영됨: 답변 속 안내팀 번호는 다음 질문부터, 열려 있는 방문객 화면은 새로고침·새 대화 때.

    Request:
        {"staff_contact": {"label", "phone"} | null, "emergency_contacts": [{"label", "phone"}, ...]}
            - label 1~20자, phone 은 숫자·하이픈 20자 이내, 비상 연락처 5개까지
            - staff_contact 가 null 이면 안내팀 번호를 화면에도 답변에도 넣지 않음
        {"reset": true}: festivals/{id}.json 의 기본값으로 되돌림
    Response:
        200 admin_status 와 같은 형식, 400 {"error"}: 형식 틀림
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="JSON 요청이 필요해요."), 400
    festival_id = db.get_festival_id()
    if body.get("reset") is True:
        db.set_contacts(festival_id, None)
        log.info("연락처 기본값으로 되돌림 (%s)", festival_id)
        return jsonify(_admin_status())

    staff = body.get("staff_contact")
    if staff is not None and _clean_contact(staff) is None:
        return jsonify(error=f"안내팀 연락처: 이름(1~{CONTACT_LABEL_MAX}자)과 번호(숫자·하이픈, {CONTACT_PHONE_MAX}자 이내)가 필요해요."), 400
    emergency = body.get("emergency_contacts")
    if not isinstance(emergency, list) or len(emergency) > EMERGENCY_MAX:
        return jsonify(error=f"비상 연락처는 목록이어야 하고 {EMERGENCY_MAX}개까지예요."), 400
    cleaned = [_clean_contact(item) for item in emergency]
    if None in cleaned:
        return jsonify(error=f"비상 연락처: 이름(1~{CONTACT_LABEL_MAX}자)과 번호(숫자·하이픈, {CONTACT_PHONE_MAX}자 이내)가 필요해요."), 400
    db.set_contacts(festival_id, {"staff_contact": _clean_contact(staff) if staff is not None else None,
                                  "emergency_contacts": cleaned})
    log.info("연락처 변경 (%s): 안내팀 %s, 비상 %d개", festival_id, "있음" if staff else "없음", len(cleaned))
    return jsonify(_admin_status())


# ---------- 어드민: FAQ 캐시 ----------
# 활성 축제 기준. 저장할 때 질문을 바로 임베딩해 SQLite faq 표에 넣고, 조회(rag.faq_lookup)는 요청마다
# 읽으므로 재시작 없이 다음 질문부터 적용됨. 어드민 화면에서 쓰는 법은 private/admin.html 머리 주석 [1]

FAQ_QUESTION_MAX, FAQ_ANSWER_MAX = 200, 1000    # FAQ 질문·답변 최대 글자 수


def _clean_faq(body) -> tuple[dict | None, str]:
    """FAQ 요청 본문을 검사해 정리함.

    Args:
        body: request.get_json(silent=True) 결과 (JSON 이 아니면 None)
    Returns:
        (정리한 값, "") 또는 (None, 오류 메시지). 정리한 값의 키: question, answer,
        inquiry_type(없으면 None), handling_type(기본 즉시답변), linked_page(없으면 None), test_only
    """
    if not isinstance(body, dict):
        return None, "JSON 요청이 필요해요."
    question = str(body.get("question") or "").strip()
    answer = str(body.get("answer") or "").strip()
    if not (0 < len(question) <= FAQ_QUESTION_MAX):
        return None, f"질문은 1~{FAQ_QUESTION_MAX}자여야 해요."
    if not (0 < len(answer) <= FAQ_ANSWER_MAX):
        return None, f"답변은 1~{FAQ_ANSWER_MAX}자여야 해요."
    inquiry_type = str(body.get("inquiry_type") or "").strip() or None
    if inquiry_type and inquiry_type not in router.INQUIRY_TYPES + [router.OTHER_TYPE]:
        return None, "모르는 문의 유형이에요."
    handling_type = str(body.get("handling_type") or "즉시답변").strip()
    if handling_type not in rag.HANDLING_TYPES:
        return None, "처리 유형은 즉시답변·페이지연결·현장조치 중 하나예요."
    linked_page = str(body.get("linked_page") or "").strip() or None
    if linked_page and not linked_page.startswith(("http://", "https://")):
        return None, "연결 페이지는 http:// 또는 https:// 로 시작해야 해요."
    return {"question": question, "answer": answer, "inquiry_type": inquiry_type, "handling_type": handling_type,
            "linked_page": linked_page, "test_only": bool(body.get("test_only"))}, ""


def _faq_public(item: dict) -> dict:
    """화면에 보낼 FAQ 한 건. 벡터는 빼고, 임베딩 모델이 지금 설정과 달라 조회에서 빠지는지(stale)를 붙임."""
    return {k: v for k, v in item.items() if k != "embedding"} | {"stale": item["embed_model"] != llm.embed_model_name()}


def _embed_question(question: str):
    """질문 하나를 임베딩함 → (벡터, None). 임베딩 서버 오류면 (None, 502 오류 응답)."""
    try:
        return rag.embed_query(question), None
    except llm.LLMError as e:
        return None, (jsonify(error=f"임베딩 서버 오류로 저장하지 못했어요: {e}"), 502)


@app.get("/api/admin/faq")
@admin_required
def admin_faq_list():
    """활성 축제의 FAQ 목록을 돌려줌 (최근 수정 순).

    Response:
        200 {"items": [{"id", "festival_id", "question", "answer", "inquiry_type", "handling_type",
                        "linked_page", "test_only", "embed_model", "created_at", "updated_at",
                        "hits": 이 FAQ 로 답한 횟수, "stale": 임베딩 모델이 달라 조회에서 빠짐}],
             "threshold": 적용 기준 유사도 (rag.FAQ_THRESHOLD)}
    """
    return jsonify(items=[_faq_public(f) for f in db.list_faq(db.get_festival_id())], threshold=rag.FAQ_THRESHOLD)


@app.post("/api/admin/faq")
@admin_required
def admin_faq_add():
    """FAQ 를 추가함. 저장할 때 질문을 임베딩함.

    Request:
        {"question": 1~200자, "answer": 1~1000자,
         "inquiry_type"?: 문의 유형 10종·기타 (비우면 규칙 분류 결과를 씀),
         "handling_type"?: 즉시답변(기본) | 페이지연결 | 현장조치,
         "linked_page"?: http(s) 주소 (비우면 카테고리별 연결 페이지),
         "test_only"?: true 면 테스트 대화에만 적용 (확인한 뒤 끄면 공개)}
    Response:
        200 저장한 FAQ (admin_faq_list 의 items 한 건과 같은 형식)
        400 {"error"}: 형식 틀림, 502 {"error"}: 임베딩 서버 오류
    """
    item, error = _clean_faq(request.get_json(silent=True))
    if item is None:
        return jsonify(error=error), 400
    vector, failure = _embed_question(item["question"])
    if failure:
        return failure
    festival_id = db.get_festival_id()
    faq_id = db.add_faq(festival_id, item, vector, llm.embed_model_name())
    log.info("FAQ 추가 (%s) #%d", festival_id, faq_id)
    return jsonify(_faq_public(db.get_faq(faq_id)))


@app.put("/api/admin/faq/<int:faq_id>")
@admin_required
def admin_faq_update(faq_id: int):
    """FAQ 를 수정함. 질문이 바뀌었거나 임베딩 모델이 바뀌었으면(stale) 다시 임베딩함.

    Args:
        faq_id: FAQ id (URL 경로)
    Request:
        admin_faq_add 와 같은 형식
    Response:
        200 수정한 FAQ, 400 형식 틀림, 404 없는 FAQ, 502 임베딩 서버 오류 (오류는 모두 {"error"})
    """
    old = db.get_faq(faq_id)
    if old is None:
        return jsonify(error="없는 FAQ 예요."), 404
    item, error = _clean_faq(request.get_json(silent=True))
    if item is None:
        return jsonify(error=error), 400
    vector = None
    if item["question"] != old["question"] or old["embed_model"] != llm.embed_model_name():
        vector, failure = _embed_question(item["question"])
        if failure:
            return failure
    db.update_faq(faq_id, item, vector, llm.embed_model_name() if vector else None)
    log.info("FAQ 수정 #%d", faq_id)
    return jsonify(_faq_public(db.get_faq(faq_id)))


@app.delete("/api/admin/faq/<int:faq_id>")
@admin_required
def admin_faq_delete(faq_id: int):
    """FAQ 를 지움. 다음 질문부터 조회에서 빠짐.

    Args:
        faq_id: FAQ id (URL 경로)
    Response:
        200 {"ok": true}, 404 {"error"}: 없는 FAQ
    """
    if not db.delete_faq(faq_id):
        return jsonify(error="없는 FAQ 예요."), 404
    log.info("FAQ 삭제 #%d", faq_id)
    return jsonify(ok=True)


@app.get("/api/admin/faq/test")
@admin_required
def admin_faq_test():
    """질문 하나가 어떤 FAQ 에 몇 점으로 걸리는지 봄 ('테스트만' FAQ 포함, 저장·로그 없음).

    Request:
        쿼리 q: 질문
    Response:
        200 {"best": 가장 가까운 FAQ (rag.faq_lookup 형식: id, question, answer, similarity, hit 등) 또는 null,
             "threshold"}
        400 {"error"}: q 없음, 502 {"error"}: 임베딩 서버 오류
    """
    question = (request.args.get("q") or "").strip()
    if not question:
        return jsonify(error="q(질문)가 필요해요."), 400
    vector, failure = _embed_question(question)
    if failure:
        return failure
    return jsonify(best=rag.faq_lookup(db.get_festival_id(), vector, include_test=True), threshold=rag.FAQ_THRESHOLD)


@app.get("/api/admin/logs")
@admin_required
def admin_logs():
    """대화 로그(질문·답변 쌍)를 최근 것부터 LOG_PAGE_SIZE 개씩 돌려줌. 첫 쪽에는 같은 조건의 집계도 붙임.

    Request:
        쿼리 (모두 선택)
            festival_id: 기본 활성 축제
            include_test=1: 테스트 세션 포함 (기본 제외)
            inquiry_type: 문의 유형 10종·기타, "미분류" = 값 없음
            handling_type: 즉시답변·페이지연결·현장조치, "없음" = 되묻기·대체 문구
            realtime_only=1: 실시간 정보 요청만, unresolved_only=1: '아니요' 피드백만
            session_uuid: 한 대화만
            before_id: 더 보기. 앞서 받은 마지막 id
    Response:
        200 {"items": db.list_logs 형식, "summary": db.log_summary 형식 (before_id 가 있으면 null)}
    """
    args = request.args
    filters = {"festival_id": args.get("festival_id") or db.get_festival_id(),
               "include_test": args.get("include_test") == "1",
               "inquiry_type": args.get("inquiry_type") or None,
               "handling_type": args.get("handling_type") or None,
               "realtime_only": args.get("realtime_only") == "1",
               "unresolved_only": args.get("unresolved_only") == "1",
               "session_uuid": args.get("session_uuid") or None}
    before_id = args.get("before_id", type=int)
    return jsonify(items=db.list_logs(filters, before_id, LOG_PAGE_SIZE),
                   summary=None if before_id else db.log_summary(filters))


if __name__ == "__main__":
    from waitress import serve

    port = os.getenv("PORT")
    if not port:
        sys.exit("[오류] .env 에 할당받은 포트를 PORT=번호 로 적으세요")
    # WARNING: Flask debug 모드(app.run(debug=True))는 쓰지 않음 (원격 코드 실행 취약점). 실행은 waitress 로만
    # 0.0.0.0 = 서버의 모든 주소에서 받음. 외부 공개 범위는 방화벽·프록시로 정함
    # PROXY_COUNT: X-Forwarded-For 의 뒤에서 그 수만큼 앞에 있는 주소를 방문객 IP 로 봄 (0 이면 헤더를 믿지 않음)
    proxy = {"trusted_proxy": "*", "trusted_proxy_count": PROXY_COUNT,
             "trusted_proxy_headers": {"x-forwarded-for"}} if PROXY_COUNT > 0 else {}
    serve(app, host="0.0.0.0", port=int(port), threads=THREADS, clear_untrusted_proxy_headers=True, **proxy)
