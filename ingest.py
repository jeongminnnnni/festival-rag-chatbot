"""표준 마크다운 지식베이스(data/{id}/{id}_kb.md)를 청크로 나눠 ChromaDB 컬렉션에 적재.

축제 원천 자료(스캔 PDF·한글·엑셀 등)는 축제마다 형식이 달라 OCR 파이프라인을 만들지 않음.
사람이(AI 보조) 원문과 대조해 정리한 표준 마크다운 1개를 입력으로 고정하고, 이 스크립트는 그 형식만 읽음.
자동 변환 오류(표 칸 뒤섞임, 안내도 위치 누락)가 그대로 답변 오류가 되기 때문임.

[1] 적재 명령
    .venv/bin/python ingest.py <축제 ID> --dry-run        청크 목록·경고만 출력 (임베딩·DB 쓰기 없음)
    .venv/bin/python ingest.py <축제 ID> --show <청크 ID> 청크 본문·메타데이터 출력 (적재 안 함, ID 여러 개 가능)
    .venv/bin/python ingest.py <축제 ID>                  컬렉션을 지우고 새로 적재

    - 적재 위치: db/chroma/, 컬렉션 이름 = 축제 ID. 지우고 새로 만들므로 다시 실행해도 중복되지 않음
    - 임베딩(llm.embed)을 먼저 만들고, 성공해야 기존 컬렉션을 지움 (임베딩 서버 장애 때 기존 데이터 보존)
    - 컬렉션 메타데이터 embed_model 에 임베딩 이름(mock 이면 "mock")을 기록함. 서버 시작 때
      rag._check_embed_model 이 .env 설정과 비교해 다르면 시작을 멈춤
      → EMBED_MODE·EMBED_MODEL 을 바꾸면 다시 적재해야 함 (mock 벡터와 실제 벡터는 섞어 쓸 수 없음)
    - 적재한 뒤에는 서버를 재시작해야 반영됨 (rag.load_festival 이 시작 때 컬렉션·BM25 인덱스를 메모리에 올림)
    - FAQ 캐시는 여기서 적재하지 않음. 어드민 화면에서 등록하면 SQLite faq 표에 벡터까지 저장됨 (db.py 머리 주석 [1])
    - chroma_client() 는 rag.py 도 가져다 씀 (적재·검색이 같은 DB 위치를 쓰도록). 고치면 서버 검색에도 영향 있음

[2] 표준 마크다운 형식 (data/{id}/{id}_kb.md)
    흐름: 원천 자료(축제 기획안 등) → 사람이(AI 보조) 원문과 대조하며 이 형식으로 정리([5]~[6])
          → dry-run 확인([7]) → 청크 분할·임베딩·적재([1], [3]).
    - 맨 위 HTML 주석에 "festival_id: {id}" 필수 (명령 인자와 다르면 적재 중단)
      같은 주석에 출처 문서명, 추출 일자, 쪽 번호 기준, 표기 규칙, 제외한 내용, 주의, 정정 이력을 적음
    - HTML 주석(<!-- -->)은 적재하지 않음 (오류 메시지의 줄 번호는 원본 파일과 같게 유지). 정정 메모를 남기는 데 씀
    - 섹션 제목: "## [카테고리] 제목". "## " 로 시작하는 줄은 모두 섹션 제목으로 봄 (형식이 틀리면 오류). "###" 는 쓰지 않음
    - 카테고리 6종 (CATEGORIES, 그 외는 오류): 행사기본정보 / 프로그램·공연 / 부스·존 / 편의시설 / 교통·주차 / 운영·안전
    - 첫 섹션 앞(# 제목 등)은 버림
    - 사실을 적은 줄마다 끝에 신뢰도·출처 태그를 붙임 (pN = 출처 쪽 번호, 여러 쪽이면 p6·p8)
        태그                     뜻
        [원문, p6]               기획안에 그대로 있음. 안내도 라벨은 [원문 라벨, p9], 표 칸 안은 [p6] 만 적어도 됨
        [추정, p9]               안내도·문맥으로 판단. [추정, p9 판독 불확실], '일부만 판독' 도 추정으로 봄
        [기획안에 없음]          정보 없음 (챗봇은 그 내용을 답하지 않고 안내처로 안내)
        [불일치] (줄 맨 앞)      기획안 안에서 서로 다르게 적힘. 양쪽 내용을 모두 적음
        [운영 기준, 2026-04-20]  기획안에는 없지만 운영 측이 정한 기준 (결정일). 사람만 넣음
      태그는 청크 본문에 그대로 남김 (LLM 이 줄마다 신뢰도를 보고 답변 수위를 정함, rag.py 머리 주석 [3])
      태그가 아닌 대괄호는 쓰지 않음 (원문의 대괄호는 ( ) 로). 모르는 태그는 dry-run 경고
    - 표는 마크다운 표 ("|" 로 시작하는 줄)
    - 날짜별 시간표는 날짜마다 섹션을 나눔 (예: "## [프로그램·공연] 4월 10일(토) 시간표")
      제목의 "M월 D일" 이 date 메타데이터가 됨. 표 안에서 날짜를 나누지 않으므로 표 하나에 날짜가 여럿이면 dry-run 경고
    - 시간표 장소가 하나면 표 바로 위에 "장소: 주무대 [원문, p8]" 줄 (앞에 - 없이) → place 메타데이터
    - 넣지 않는 것: 추진 배경·전략, 홍보 계획, 예산, 추진 일정, 업무 분담, 담당자 개인 이름·휴대전화 번호
    - 연결 페이지 (선택): 섹션 안에 "페이지: [링크 글자](https://...)" 한 줄 (글자 없이 "페이지: https://..." 도 됨).
      이 서버의 페이지면 주소를 / 로 시작 (예: /static/site/...). 섹션마다 하나
        - 본문에서 빠져 LLM 에는 가지 않고, 청크 메타데이터 page_url·page_label 로 들어감
        - 그 섹션이 검색 1위 근거면 답변 아래 링크가 카테고리별 페이지(page_links) 대신 이 페이지가 됨 (예: 체험 예약 페이지)
        - 쓰이는 조건: 1위 근거의 카테고리가 질문의 카테고리와 같고 질문과 낱말이 겹칠 때 (chat._chunk_page)
          혼잡도 질문의 실시간 혼잡도 페이지, 운영 공지(notices)의 링크가 이보다 우선
        - 페이지를 붙일 프로그램은 한 섹션에 모아 씀. 같은 내용이 다른 표·섹션에도 있으면 그쪽이 1위가 되어 페이지가 안 붙음
          (다른 표에는 이름과 "아래 섹션 참고"만 둠)
        - 이름이 겹치는 프로그램("보물찾기"·"어린이 보물찾기")은 한 섹션으로 합침 (나누면 짧은 쪽 섹션이 두 질문을 다 가져감)
    - 완성본 예시: data/{id}/{id}_kb.md

[3] 청킹 규칙
    - 섹션 1개 = 청크 1개. 표는 앞뒤 설명·메모와 함께 한 청크
      (표를 자르면 "시식 시간 [불일치]" 같은 메모가 떨어져 나가 검색되지 않음)
    - 한 섹션에 표가 2개 이상이면 표마다 나눔. 첫 표 앞 글은 첫 표에, 표 뒤 글은 바로 앞 표 청크에 붙음 (split_by_tables)
    - 시간표는 날짜별 섹션이므로 하루치가 한 청크
    - 청크 본문 = "## [카테고리] 제목" 줄 + 섹션 본문 (태그 포함, '페이지:' 줄 제외, 빈 줄 정리)
    - 청크 ID: {id}-01, {id}-02, ... (파일 순서. 섹션을 넣거나 빼면 뒤 번호가 밀림)
    - LONG_CHUNK(2,000자)보다 긴 청크는 경고만 하고 자르지 않음
    - 메타데이터 (Chroma 메타데이터는 None 을 못 넣어 값이 없으면 빈 글)
        키           내용
        festival_id  축제 ID
        category     카테고리 6종 중 하나 (검색 1위 청크의 카테고리로 문의 유형·연결 페이지를 정할 때 씀)
        title        섹션 제목
        date         제목의 "M월 D일" → MM-DD (없으면 빈 글)
        place        첫 표 앞의 '장소:' 줄 (태그 뺌)
        pages        태그에 적힌 출처 쪽 (예: p6,p8)
        confidence   청크 안 태그의 신뢰도 종류 (CONFIDENCES 순서, 예: 원문,추정)
        page_url     '페이지:' 줄의 주소 (없으면 빈 글)
        page_label   '페이지:' 줄의 링크 글자 (없으면 빈 글)
    - 컬렉션 설정: 코사인 거리(hnsw space cosine). 벡터는 llm.embed 로 만들어 직접 넣음 (embedding_function=None)

[4] 새 축제 추가 절차
    1. data/{id}/{id}_kb.md 작성: [2] 형식. 원천 자료를 AI 채팅 도구로 변환하는 방법은 [5]~[7]
    2. festivals/{id}.json, festivals/{id}_location.md 작성: 기존 축제 파일을 복사해 고침
       (형식은 app.py 머리 주석 [7], location.py 머리 주석 [2])
    3. .venv/bin/python ingest.py {id} --dry-run 으로 청크·경고 확인 ([7]) → ingest.py {id} 로 적재
    4. 서버 재시작: 시작할 때 festivals/*.json 의 축제를 모두 읽음. json 만 있고 적재하지 않은 축제가 있으면 서버가 시작하지 않음
    5. 어드민(/admin)에서 활성 축제를 새 축제로 전환
    6. 대표 질문으로 검색 결과를 확인함 (python rag.py {id} "질문")

[5] 원천 자료 → 표준 마크다운 변환 (프롬프트 A·B)
    OCR 프로그램 없이 이미지·PDF 를 읽는 AI 채팅 도구(ChatGPT, Claude, Gemini 등)로 초안을 만들고 사람이 검수함.
    개발 작업은 없음. 개발자가 아닌 담당자도 할 수 있음.
    OCR 자동 추출은 시간표(표)의 칸이 뒤섞이고 안내도(그림)의 위치 정보를 읽지 못함 (둘 다 방문객이 가장 많이 묻는 정보).
    신뢰도 태그도 붙지 않아, 챗봇이 기획안의 모든 문장을 똑같이 확신해서 답하게 됨.

[5-1] 시작 전 확인
    - 담당자 개인 이름·휴대전화 번호가 있는 쪽은 가리고 올리거나 변환 결과에서 뺌
    - 쪽 번호 기준을 정함: 문서에 인쇄된 번호인지 PDF 파일의 쪽 번호인지 (2쪽 모아찍기 스캔이면 인쇄된 번호). 머리 주석에 적음
    - 최종 확정본인지 "(안)"인지 확인. "(안)"이면 머리 주석의 "주의"에 적음

[5-2] 절차
    1. 쪽 나누기: 한 번에 5쪽 안팎. 표·안내도가 있는 쪽은 1~2쪽씩 (한꺼번에 넣으면 AI 가 항목을 빠뜨림)
    2. 변환: 새 대화를 열고 프롬프트 A 의 { } 를 채워 붙인 뒤 그 쪽들의 이미지·PDF 를 첨부. 머리 주석은 첫 묶음만 만듦
    3. 합치기: 결과(코드 블록 안 마크다운)를 data/{id}/{id}_kb.md 에 차례로 이어 붙임
       같은 제목의 섹션이 두 번 나오면 하나로 합침. 코드 블록 밖의 "검수자 확인 필요" 목록은 따로 모아 둠
    4. 빠진 항목 점검: 다 합친 파일을 프롬프트 B 로 점검해, 자주 묻는데 빠진 항목을 [기획안에 없음] 줄로 넣음
    5. 사람 검수: [6] 체크리스트로 원문과 대조. 건너뛰면 안 됨 (AI 초안의 숫자 하나가 틀리면 챗봇이 그대로 틀리게 답함)
    6. 확인·적재: ingest.py {id} --dry-run → [7] 대로 고침 → ingest.py {id}. 이어서 [4] 의 2번부터

[5-3] 프롬프트 A: 변환
    { } 부분만 채워 그대로 붙여 넣음. 아래 시작·끝 줄 사이를 복사.

    ----- 프롬프트 A 시작 -----
    너는 축제 기획안을 "방문객 안내 챗봇"의 지식베이스로 옮겨 적는 사람이다.
    첨부한 자료(기획안 {시작 쪽}~{끝 쪽}쪽)를 아래 규칙에 맞는 마크다운으로 바꿔라.
    이번 묶음: {첫 묶음 / 이어지는 묶음}

    가장 중요한 원칙: 자료에 없는 내용을 만들지 않는다. 확실하지 않으면 단정하지 말고 태그로 표시한다.

    [출력]
    - 결과 마크다운 전체를 ```markdown 코드 블록 하나에 담는다.
    - 코드 블록 다음에 "검수자 확인 필요" 목록을 적는다: 판독이 어려운 글자, 오타로 보이는 곳, 쪽마다 다르게 적힌 내용.
    - 첫 묶음이면 맨 위에 아래 머리 주석과 # 제목을 채워 넣는다. 이어지는 묶음이면 머리 주석과 # 제목 없이 섹션만 쓴다.

    <!--
    festival_id: {영문 소문자 ID}
    출처: 「{문서 제목}」({작성 기관}, {스캔 PDF 등 형식}, {쪽수})
    추출: {오늘 날짜}, AI 변환 초안 (사람 검수 전)
    쪽 번호: pN = {문서에 인쇄된 쪽 번호 / PDF 파일의 쪽 번호}
    표기 규칙:
      [원문]   기획안에 그대로 적힌 내용
      [추정]   안내도·문맥으로 판단한 내용
      [기획안에 없음] 기획안에 정보가 없음
      [불일치] 기획안 안에서 서로 다르게 적힌 내용
    제외: (뺀 내용과 쪽 번호)
    주의: (최종 확정본이 아니면 그 사실)
    -->

    # {축제 이름} 지식베이스

    [섹션]
    - 섹션 제목은 반드시 "## [카테고리] 제목" 한 줄로 쓴다. 카테고리는 아래 6개 중 하나만 쓴다.
      - 행사기본정보: 축제명, 기간, 장소, 주최, 입장료, 공식 홈페이지, 대표 프로그램 목록
      - 프로그램·공연: 무대 공연, 개막식, 경연·대회, 날짜별 시간표
      - 부스·존: 체험, 먹거리, 판매·홍보 부스, 행사장 안 시설 배치
      - 편의시설: 화장실, 의무실, 미아보호소, 분실물, 안내소, 쉼터, 수유실
      - 교통·주차: 주차장, 셔틀버스, 대중교통, 차량 동선·통제
      - 운영·안전: 종합상황실, 안전 인력, 긴급 연락처
    - "##" 는 섹션 제목에만 쓴다. "###" 는 쓰지 않는다. 나눌 필요가 있으면 섹션을 하나 더 만든다.
    - 섹션 하나는 2,000자를 넘지 않게 하고, 표는 섹션 하나에 하나만 둔다.

    [신뢰도·출처 태그]
    - 사실을 적은 줄마다 끝에 태그를 붙인다. pN 은 그 내용이 있는 쪽 번호다.
      - [원문, p6]: 기획안에 그대로 적힌 내용. 여러 쪽이면 [원문, p6·p8]
      - [원문 라벨, p9]: 안내도·배치도에 이름이 적혀 있는 시설
      - [추정, p9]: 안내도의 그림·화살표나 문맥을 보고 판단한 위치·방향·해석
      - [추정, p9 판독 불확실]: 글자가 흐려 확실히 읽지 못한 것
      - [기획안에 없음]: 방문객이 물을 만한데 자료에 없는 세부. 예) - 참가비: [기획안에 없음]
      - [불일치]: 같은 내용이 쪽마다 다르게 적힌 경우. 줄 맨 앞에 쓰고 양쪽 내용을 모두 적는다.
        예) - [불일치] 무료 시식: 2쪽은 "매일 11시~12시", 5쪽 표는 "토·일 11:00~12:00" [p2·p5]
    - [운영 기준, 날짜] 태그는 사람이 넣는 것이므로 쓰지 않는다.
    - 대괄호 [ ] 는 태그에만 쓴다. 원문에 대괄호가 있으면 ( ) 로 바꾼다. 링크도 [글](주소) 대신 주소만 적는다.

    [표·시간표]
    - 표는 마크다운 표로 옮기고, 행과 열을 원문과 똑같이 둔다. 합쳐진 칸은 같은 값을 칸마다 반복한다.
    - 표 칸 안의 출처는 [p6] 처럼 쪽만 적어도 된다.
    - 날짜별 시간표는 날짜마다 섹션을 나누고, 제목에 날짜를 "4월 10일(토)" 형식으로 넣는다.
      예) ## [프로그램·공연] 4월 10일(토) 시간표
    - 시간표의 장소가 하나로 정해져 있으면 표 바로 위에 "장소: 주무대 [원문, p8]" 줄을 둔다 (앞에 - 없이).

    [옮겨 적는 방법]
    - 날짜·요일·시간·장소·금액·인원·전화번호는 원문 글자 그대로 옮긴다. 계산하거나 바꿔 쓰지 않는다.
    - 오타로 보여도 고치지 않는다. 원문대로 두고 "검수자 확인 필요"에 적는다.
    - 프로그램은 있는데 방문객이 물을 세부(시간, 장소, 요금, 대상, 예약 방법)가 없으면 [기획안에 없음] 줄로 적는다.
    - 넣지 않는 것: 추진 배경·방향·전략, 홍보 계획, 예산·사업비, 추진 일정, 위원회·부서 업무 분담, 담당자 개인 이름과 휴대전화 번호.
      뺀 내용은 머리 주석의 "제외"에 쪽 번호와 함께 적는다.

    [예시] 형식만 참고하고, 내용은 첨부 자료에서만 가져온다.

    ## [프로그램·공연] 5월 3일(토) 시간표
    장소: 주무대 [원문, p5]
    | 시간 | 프로그램 |
    |---|---|
    | 14:00 ~ 15:00 | 어린이 합창 |
    | 19:00 ~ 20:30 | 축하공연 |
    - 축하공연 출연진: [기획안에 없음]

    ## [편의시설] 화장실
    - 화장실: 주차장 옆, 체험존 뒤 2곳 [원문 라벨, p4]
    - 체험존 뒤 화장실은 행사장 북쪽으로 보임 [추정, p4]
    - 장애인 화장실: [기획안에 없음]
    ----- 프롬프트 A 끝 -----

[5-4] 프롬프트 B: 빠진 항목 점검
    다 합친 {id}_kb.md 를 붙여 넣음. 원본 자료는 첨부하지 않음.
    AI 가 추가할 줄만 보여 주게 해서 이미 검토한 내용을 다시 쓰지 못하게 함.
    AI 가 "없다"고 한 항목이 정말 기획안에 없는지는 사람이 원문에서 한 번 더 찾음 (AI 가 원문 내용을 놓쳤을 수 있음).

    ----- 프롬프트 B 시작 -----
    아래는 축제 안내 챗봇의 지식베이스 초안이다. 방문객이 자주 묻는 아래 점검 항목이 초안에 있는지 하나씩 확인하라.
    - 이미 있으면(값이 있든 [기획안에 없음]이든) 건드리지 않는다.
    - 없으면 알맞은 "## [카테고리]" 섹션 끝에 "- 항목: [기획안에 없음]" 한 줄을 넣는다. 알맞은 섹션이 없으면 새 섹션을 만든다.
    - 내용을 지어내거나 다른 곳에서 찾아 채우지 않는다.
    - 결과는 추가할 줄만 섹션 제목과 함께 보여 준다. 초안 전체를 다시 쓰지 않는다.

    [점검 항목]
    행사기본정보: 입장료, 날짜별 운영 시간(시작·종료), 우천 시 운영, 반려동물 동반
    프로그램·공연: 프로그램별 시간·장소, 참가 방법·예약, 참가비, 참가 대상(나이)
    부스·존: 먹거리 위치, 체험 참가비, 체험 접수 방법
    편의시설: 화장실, 의무실(응급처치), 미아보호소, 분실물 센터, 안내소, 수유실, 휠체어·유모차 대여, 흡연구역
    교통·주차: 주차장 위치, 주차 대수, 주차 요금, 셔틀버스, 대중교통, 교통 통제
    운영·안전: 운영본부(종합상황실) 위치, 긴급 연락처

    [지식베이스 초안]
    (여기에 붙여 넣기)
    ----- 프롬프트 B 끝 -----

[6] 사람 검수 체크리스트
    원문과 한 글자씩 대조할 것 (틀리면 챗봇이 그대로 틀리게 답함)
    - 날짜와 요일 (달력으로 요일이 맞는지도 봄)
    - 시간: 시작·종료, 시간표의 순서가 겹치지 않는지
    - 장소 이름
    - 전화번호, 요금, 인원, 참가 대상(나이)
    - 표의 행·열이 원문과 같은지 (칸이 한 줄씩 밀리는 실수가 잦음)
    태그
    - 안내도를 보고 판단한 위치·방향이 [원문] 으로 적혀 있지 않은지 → [추정] 으로 바꿈
    - 쪽마다 다른 내용이 [불일치] 로 표시되어 있는지
    - 출처 쪽 번호가 맞는지 (머리 주석의 쪽 번호 기준대로)
    - 프롬프트 B 로 넣은 [기획안에 없음] 이 정말 원문에 없는지
    빼야 할 것
    - 추진전략·홍보·예산 문구
    - 담당자 개인 이름, 휴대전화 번호
    사람이 고치거나 더할 때
    - 원문 오타를 고쳤으면 그 자리에 HTML 주석을 남김 (적재되지 않음)
      예: <!-- 정정(2027-03-02): 원문 "14:30 ~ 15:40" 은 다음 순서와 겹쳐 오타로 판단해 14:40 으로 정정 -->
    - 운영 측이 정한 기준을 더하면 [운영 기준, 결정일] 태그를 붙임 (예: [운영 기준, 2027-03-02])
    - 그 내용의 웹 페이지(체험 예약, 부스 안내, 공지사항 등)가 있으면 섹션 안에 "페이지:" 줄을 넣음 ([2] 연결 페이지)
    - 축제 기간에 축제 설정 notices 로 급히 넣은 운영 기준은 다음 갱신 때 kb.md 로 옮기고 notices 에서 지움
      (공지의 link 는 그 섹션의 "페이지:" 줄로. notices 형식은 app.py 머리 주석 [7])
    - 검수가 끝나면 머리 주석의 "추출" 줄을 "원본 대조 검수 완료" 로 바꾸고 "제외"·"주의"를 갱신함

[7] dry-run 오류·경고 대응
    .venv/bin/python ingest.py {id} --dry-run 결과에 따라 고침. 청크 하나를 자세히 보려면 --show {id}-03.
    [오류] 는 적재를 멈추고(SystemExit), [경고] 는 적재를 막지 않음.
    - "[오류] 지식베이스 파일이 없습니다"
      → data/{id}/{id}_kb.md 경로·파일 이름 확인
    - "[오류] {id}_kb.md 머리 주석의 festival_id 가 '…' 가 아닙니다"
      → 파일 맨 위 <!-- --> 의 "festival_id:" 가 명령에 쓴 ID 와 다름
    - "[오류] N행: 섹션 제목은 '## [카테고리] 제목' 형식이어야 합니다"
      → "## " 로 시작하는 줄의 형식이 틀림. 섹션 제목이 아니면 "##" 를 지움
    - "[오류] N행: 알 수 없는 카테고리"
      → 6개 카테고리 이름과 글자가 다름 (가운뎃점 "·" 포함)
    - "[오류] N행: '페이지: [링크 글자](https://…)' 또는 '페이지: https://…' 형식이어야 합니다"
      → 주소가 http:// 나 https:// 로 시작하지 않거나 형식이 틀림
    - "[오류] N행: 섹션 '…' 에 '페이지:' 줄이 두 개입니다"
      → 섹션마다 하나만 둠
    - "[오류] '## [카테고리] 제목' 섹션이 하나도 없습니다"
      → 섹션 제목이 없음
    - "[경고] {청크 ID}: 신뢰도를 알 수 없는 태그 [...]"
      → 태그가 아닌 대괄호가 본문에 있거나 태그 글자가 틀림. 태그 5종으로 고치거나 대괄호를 ( ) 로 바꿈
    - "[경고] {청크 ID}: N자" (길면 검색 정확도가 떨어질 수 있음)
      → 섹션이 LONG_CHUNK(2,000자)보다 김. 주제별로 섹션을 나눔
    - "[경고] {청크 ID}: 표 안에 날짜가 여러 개"
      → 여러 날 시간표가 표 하나에 있음. 날짜별 섹션으로 나눔
        날짜별 시간표가 아닌 요약표면 그대로 두고 머리 주석에 이유를 적음 (예: "주무대 일정" 요약표)
    "경고 없음" 이 나오고 청크 목록의 카테고리·일자·출처가 원문과 맞으면 적재함.

참고:
    - 신뢰도 태그에 따른 답변 방식: rag.py 머리 주석 [3]
    - 축제 설정 파일(festivals/{id}.json): app.py 머리 주석 [7]
    - 위치 규칙 파일(festivals/{id}_location.md): location.py 머리 주석 [2]
    - 검색 확인 명령: rag.py 머리 주석 [4]
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import chromadb
from chromadb.config import Settings

import llm

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CHROMA_DIR = BASE_DIR / "db" / "chroma"

CATEGORIES = ["행사기본정보", "프로그램·공연", "부스·존", "편의시설", "교통·주차", "운영·안전"]
CONFIDENCES = ["원문", "운영기준", "추정", "불일치", "기획안에 없음"]   # 메타데이터에 적는 순서
LONG_CHUNK = 2000   # 이보다 긴 청크는 경고만 한다 (자르지 않음)

SECTION_RE = re.compile(r"^## \[(.+?)\]\s*(.+)$")
TAG_RE = re.compile(r"\[([^\[\]]+)\]")                 # [원문, p6] 같은 태그
PAGE_RE = re.compile(r"(?<![A-Za-z])p(\d+)")            # 태그 안의 p6
TITLE_DATE_RE = re.compile(r"(\d{1,2})월\s*(\d{1,2})일")
PAGE_LINE_RE = re.compile(r"^페이지:\s*(?:\[(?P<label>[^\]]+)\]\((?P<url>[^)\s]+)\)|(?P<bare>\S+))\s*$")
TABLE_DATE_RE = re.compile(r"\d{1,2}월\s*\d{1,2}일|\d{1,2}/\d{1,2}|\d+일차")


# ---------- 읽기 ----------

def read_kb(festival_id: str) -> list[str]:
    """kb.md 를 줄 목록으로 읽음. HTML 주석은 지우되 줄 번호는 원본과 같게 둠.

    Args:
        festival_id: 축제 ID (예: "spring-fest")
    Returns:
        줄 목록 (주석 자리는 빈 줄)
    Raises:
        SystemExit: 파일이 없거나 머리 주석의 festival_id 가 인자와 다를 때
    """
    path = DATA_DIR / festival_id / f"{festival_id}_kb.md"
    if not path.exists():
        sys.exit(f"[오류] 지식베이스 파일이 없습니다: {path}")
    text = path.read_text(encoding="utf-8")

    # 머리 주석의 festival_id 가 명령 인자와 같은지 확인 (다른 축제 파일을 잘못 적재하지 않게)
    header = re.match(r"\s*<!--(.*?)-->", text, re.S)
    found = re.search(r"festival_id:\s*(\S+)", header.group(1)) if header else None
    if not found or found.group(1) != festival_id:
        sys.exit(f"[오류] {path.name} 머리 주석의 festival_id 가 '{festival_id}' 가 아닙니다")

    # 주석 자리에는 줄바꿈만 남김 (오류 메시지의 줄 번호를 원본 파일과 맞추려고)
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)
    return text.splitlines()


def split_sections(lines: list[str]) -> list[dict]:
    """'## [카테고리] 제목' 단위로 나눔. 첫 섹션 앞(# 제목 등)은 버림.

    Args:
        lines: read_kb() 결과 (줄 번호를 오류 메시지에 씀)
    Returns:
        섹션 목록. 키: category, title, body(줄 목록, '페이지:' 줄 제외), page_url, page_label
    Raises:
        SystemExit: 섹션 제목 형식이 틀리거나 모르는 카테고리일 때, '페이지:' 줄이 틀렸을 때
    """
    sections = []
    for no, line in enumerate(lines, 1):
        if line.startswith("## "):
            m = SECTION_RE.match(line.strip())
            if not m:
                sys.exit(f"[오류] {no}행: 섹션 제목은 '## [카테고리] 제목' 형식이어야 합니다 → {line}")
            category, title = m.group(1).strip(), m.group(2).strip()
            if category not in CATEGORIES:
                sys.exit(f"[오류] {no}행: 알 수 없는 카테고리 '{category}' (허용: {', '.join(CATEGORIES)})")
            sections.append({"category": category, "title": title, "body": [], "page_url": "", "page_label": ""})
        elif sections and line.startswith("페이지:"):
            set_page(sections[-1], line, no)
        elif sections:
            sections[-1]["body"].append(line)
    return sections


def set_page(section: dict, line: str, no: int) -> None:
    """'페이지:' 줄을 섹션의 연결 페이지(page_url·page_label)로 넣음.

    주소를 LLM 에 보내지 않으려고 본문에서 뺌 (링크는 화면에서 답변 아래에 붙음).

    Args:
        section: split_sections() 가 만드는 섹션 (page_url·page_label 을 채움)
        line: '페이지:' 로 시작하는 줄
        no: 줄 번호 (오류 메시지용)
    Raises:
        SystemExit: 주소가 http(s) 나 / 로 시작하지 않거나 한 섹션에 '페이지:' 줄이 두 개일 때
    """
    m = PAGE_LINE_RE.match(line.strip())
    url = m and (m.group("url") or m.group("bare"))
    if not url or not re.match(r"https?://|/(?!/)", url):       # /로 시작하면 이 서버의 페이지 (예: /static/site/...)
        sys.exit(f"[오류] {no}행: '페이지: [링크 글자](https://…)' 또는 '페이지: https://…' 형식이어야 합니다 → {line}")
    if section["page_url"]:
        sys.exit(f"[오류] {no}행: 섹션 '{section['title']}' 에 '페이지:' 줄이 두 개입니다 (섹션마다 하나)")
    section["page_url"], section["page_label"] = url, (m.group("label") or "").strip()


# ---------- 청크 만들기 ----------

def is_table_line(line: str) -> bool:
    """마크다운 표 줄("|" 로 시작)인지."""
    return line.lstrip().startswith("|")


def split_by_tables(body: list[str]) -> list[list[str]]:
    """섹션 본문을 표 단위 덩어리로 나눔. 표가 1개 이하면 덩어리 1개.

    표가 2개 이상이면 두 번째 표부터 새 덩어리를 시작함.
    첫 표 앞 글은 첫 표에, 표 뒤 글은 바로 앞 표에 붙음.

    Args:
        body: 섹션 본문 줄 목록
    Returns:
        덩어리(줄 목록) 목록. 덩어리 하나가 청크 하나가 됨
    """
    parts = [[]]
    seen_table = False
    for i, line in enumerate(body):
        table_starts = is_table_line(line) and (i == 0 or not is_table_line(body[i - 1]))
        if table_starts and seen_table:
            parts.append([])
        if table_starts:
            seen_table = True
        parts[-1].append(line)
    return parts


def confidence_of(tag: str) -> str | None:
    """태그 하나의 신뢰도. 위에서부터 먼저 맞는 값을 씀 (예: '라벨 … 추정, p9' → 추정).

    Args:
        tag: 대괄호 안 글 (예: "원문, p6")
    Returns:
        CONFIDENCES 중 하나. 신뢰도 태그가 아니면 None (dry-run 경고 대상)
    """
    if "기획안에 없음" in tag:
        return "기획안에 없음"
    if "불일치" in tag:
        return "불일치"
    if "추정" in tag or "판독 불확실" in tag or "일부만 판독" in tag:
        return "추정"
    if tag.replace(" ", "").startswith("운영기준"):
        return "운영기준"
    if tag.startswith("원문") or PAGE_RE.search(tag):   # [원문 라벨, p9], 표 칸의 [p6] 포함
        return "원문"
    return None


def tidy(lines: list[str]) -> list[str]:
    """앞뒤 빈 줄을 없애고 연속된 빈 줄은 하나로 줄임. 줄 끝 공백도 지움."""
    out = []
    for line in lines:
        line = line.rstrip()
        if not line and (not out or not out[-1]):
            continue
        out.append(line)
    while out and not out[-1]:
        out.pop()
    return out


def make_chunk(festival_id: str, section: dict, body: list[str]) -> dict:
    """섹션(또는 표 덩어리) 하나로 청크 하나를 만듦.

    신뢰도·출처 태그는 본문에 그대로 남김 (LLM 이 줄마다 신뢰도를 보도록). 메타데이터 키는 머리 주석 [3].

    Args:
        festival_id: 축제 ID
        section: split_sections() 의 섹션 (category·title·page_url·page_label 을 씀)
        body: 이 청크에 넣을 본문 줄 (split_by_tables() 의 덩어리)
    Returns:
        dict. 키: text(제목 줄 + 본문), meta(Chroma 메타데이터), unknown_tags(신뢰도를 모르는 태그 목록).
        id 는 build_chunks() 가 붙임
    """
    body = tidy(body)

    pages, levels, unknown_tags = set(), set(), []
    for tag in TAG_RE.findall("\n".join(body)):
        level = confidence_of(tag)
        if level is None:
            unknown_tags.append(tag)
            continue
        levels.add(level)
        pages.update(int(p) for p in PAGE_RE.findall(tag))

    # 장소: 첫 표가 나오기 전의 '장소:' 줄만 봄
    place = ""
    for line in body:
        if is_table_line(line):
            break
        if line.startswith("장소:"):
            place = TAG_RE.sub("", line[len("장소:"):]).strip()
            break

    date = TITLE_DATE_RE.search(section["title"])
    return {
        "text": "\n".join([f"## [{section['category']}] {section['title']}"] + body),
        "meta": {
            "festival_id": festival_id,
            "category": section["category"],
            "title": section["title"],
            "date": f"{int(date.group(1)):02d}-{int(date.group(2)):02d}" if date else "",
            "place": place,
            "pages": ",".join(f"p{n}" for n in sorted(pages)),
            "confidence": ",".join(c for c in CONFIDENCES if c in levels),
            "page_url": section["page_url"],           # 없으면 빈 글 (Chroma 메타데이터에는 None 을 못 넣음)
            "page_label": section["page_label"],
        },
        "unknown_tags": unknown_tags,
    }


def build_chunks(festival_id: str) -> list[dict]:
    """kb.md 를 읽어 청크 목록을 만듦 (임베딩·적재 전 단계, dry-run 도 여기까지).

    Args:
        festival_id: 축제 ID
    Returns:
        make_chunk() 결과에 id({festival_id}-01 부터 파일 순서)를 붙인 목록
    Raises:
        SystemExit: 형식 오류이거나 섹션이 하나도 없을 때
    """
    chunks = []
    for section in split_sections(read_kb(festival_id)):
        for body in split_by_tables(section["body"]):
            chunk = make_chunk(festival_id, section, body)
            chunk["id"] = f"{festival_id}-{len(chunks) + 1:02d}"
            chunks.append(chunk)
    if not chunks:
        sys.exit("[오류] '## [카테고리] 제목' 섹션이 하나도 없습니다")
    return chunks


def chunk_warnings(chunk: dict) -> list[str]:
    """적재는 막지 않지만 작성자가 확인해야 할 것 (머리 주석 [7]).

    Args:
        chunk: build_chunks() 의 청크
    Returns:
        경고 문구 목록 (모르는 태그, LONG_CHUNK 초과, 표 안 여러 날짜)
    """
    cid, warnings = chunk["id"], []
    if chunk["unknown_tags"]:
        warnings.append(f"{cid}: 신뢰도를 알 수 없는 태그 {chunk['unknown_tags']}")
    if len(chunk["text"]) > LONG_CHUNK:
        warnings.append(f"{cid}: {len(chunk['text'])}자 — 길면 검색 정확도가 떨어질 수 있음 (섹션 나누기 검토)")
    table = "\n".join(l for l in chunk["text"].splitlines() if is_table_line(l))
    dates = sorted(set(TABLE_DATE_RE.findall(table)))
    if len(dates) >= 2:
        warnings.append(f"{cid}: 표 안에 날짜가 여러 개 {dates} — 시간표는 날짜별 섹션으로 작성")
    return warnings


# ---------- 출력 ----------

def print_summary(chunks: list[dict]) -> None:
    """카테고리별 청크 수, 청크마다 메타데이터 한 줄, 경고 목록을 출력."""
    counts = Counter(c["meta"]["category"] for c in chunks)
    print(f"청크 {len(chunks)}개")
    for category in CATEGORIES:
        print(f"  {category}: {counts.get(category, 0)}")
    print()
    for c in chunks:
        m = c["meta"]
        print(f"{c['id']}  [{m['category']}] {m['title']}")
        print(f"    일자={m['date'] or '-'}  장소={m['place'] or '-'}  출처={m['pages'] or '-'}  "
              f"신뢰도={m['confidence'] or '-'}  ({len(c['text'])}자)")
        if m["page_url"]:
            print(f"    페이지={m['page_label'] or '(글자 없음)'} → {m['page_url']}")

    warnings = [w for c in chunks for w in chunk_warnings(c)]
    print()
    print("경고 없음" if not warnings else "\n".join(f"[경고] {w}" for w in warnings))


def print_chunk(chunk: dict) -> None:
    """청크 하나의 메타데이터와 본문 전체를 출력 (--show)."""
    print(f"\n===== {chunk['id']} =====")
    for key, value in chunk["meta"].items():
        print(f"  {key}: {value}")
    print("-----")
    print(chunk["text"])


# ---------- 적재 ----------

def chroma_client():
    """db/chroma/ 의 Chroma 클라이언트. rag.py 도 이 함수를 써서 적재·검색이 같은 위치를 봄."""
    # 텔레메트리 끔: 외부로 사용 통계를 보내지 않음
    return chromadb.PersistentClient(path=str(CHROMA_DIR),
                                     settings=Settings(anonymized_telemetry=False))


def drop_collection(client, name: str) -> None:
    """컬렉션이 있으면 지움 (없으면 그냥 넘어감)."""
    if name in [c.name for c in client.list_collections()]:
        client.delete_collection(name)


def new_collection(client, name: str):
    """빈 컬렉션을 만듦 (코사인 거리).

    어떤 임베딩으로 적재했는지 메타데이터 embed_model 에 기록해 두고, 서버 시작 때
    rag._check_embed_model 이 지금 설정과 같은지 확인함.
    embedding_function=None: 벡터는 직접 넣음 (Chroma 기본 영어 모델을 내려받지 않게).

    Args:
        client: chroma_client() 결과
        name: 컬렉션 이름 (= 축제 ID)
    Returns:
        만든 Chroma 컬렉션
    """
    return client.create_collection(
        name,
        metadata={"embed_model": llm.embed_model_name()},
        configuration={"hnsw": {"space": "cosine"}},
        embedding_function=None,
    )


def load_kb(festival_id: str, chunks: list[dict]) -> None:
    """청크를 임베딩해 축제 컬렉션을 새로 만들고 넣음 (기존 컬렉션은 지움).

    Args:
        festival_id: 축제 ID (= 컬렉션 이름)
        chunks: build_chunks() 결과
    Raises:
        llm.LLMError: 임베딩 서버 호출이 실패했을 때 (이때는 기존 컬렉션을 지우지 않음)
    """
    texts = [c["text"] for c in chunks]
    embeddings = llm.embed(texts, document=True)    # 임베딩이 실패하면 기존 컬렉션을 지우기 전에 멈춤

    client = chroma_client()
    drop_collection(client, festival_id)
    collection = new_collection(client, festival_id)
    collection.add(ids=[c["id"] for c in chunks], documents=texts,
                   metadatas=[c["meta"] for c in chunks], embeddings=embeddings)
    print(f"\n적재 완료: 컬렉션 '{festival_id}' {collection.count()}개 "
          f"(임베딩: {llm.embed_model_name()}, 위치: {CHROMA_DIR})")


def main() -> None:
    """명령행 진입점. 사용법은 머리 주석 [1]."""
    parser = argparse.ArgumentParser(description="표준 마크다운 지식베이스를 ChromaDB 에 적재")
    parser.add_argument("festival_id", help="예: spring-fest")
    parser.add_argument("--dry-run", action="store_true", help="청크 목록만 출력 (임베딩·DB 쓰기 없음)")
    parser.add_argument("--show", nargs="+", metavar="CHUNK_ID", help="청크 본문·메타데이터 출력 (적재하지 않음)")
    args = parser.parse_args()

    chunks = build_chunks(args.festival_id)
    print_summary(chunks)

    if args.show:
        by_id = {c["id"]: c for c in chunks}
        for cid in args.show:
            if cid in by_id:
                print_chunk(by_id[cid])
            else:
                print(f"\n[경고] 없는 청크: {cid}")
    if args.dry_run or args.show:
        return
    load_kb(args.festival_id, chunks)


if __name__ == "__main__":
    main()
