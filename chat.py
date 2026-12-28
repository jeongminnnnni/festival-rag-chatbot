"""질문 1개 처리 흐름 (/api/chat): 안전 라우터 → FAQ 캐시 → 검색 → 위치 되묻기 → LLM 생성 → 로그.

app.py 의 /api/chat 라우트가 answer() 를 부르고, answer() 가 내보내는 SSE 이벤트 문자열을 그대로 흘려보냄.
어떻게 답할지는 _plan() 이 정하고(LLM 은 부르지 않음), LLM 호출·스트리밍·로그 저장은 answer() 가 함.
규칙 분류는 router.py, 검색·프롬프트는 rag.py, 위치 판단은 location.py, LLM 호출은 llm.py, 저장은 db.py.

[1] 처리 흐름
    0. 가드 (app.api_chat): 빈 질문·300자 초과·없는 세션이면 400 (app.py 머리 주석 [5])
    1. answer(): 직전 대화(HISTORY_TURNS 턴)를 읽은 뒤 이번 질문을 저장
    2. answer(): 직전 답변이 위치 되묻기였고 이번 입력이 그 대답이면 원래 질문과 합쳐 아래 단계를 진행
       ("화장실 어디예요?" + "무대 앞"). LLM 에도 합친 질문을 보냄 (대답만 보내면 무엇을 찾는지 놓침)
       - 대답이 아니면 되묻기를 건너뛴 새 질문으로 봄 ("보물찾기 체험 몇 시에 해요?")
       - 두 단계로 묻는 축제의 1단계 대답("차로 오는 중이에요")이면 LLM 없이 2단계 되묻기로 답하고 끝
       - 대답 판정 규칙: location.py 머리 주석 [1]
    3. _plan() 1번 안전 라우터: 미아·응급·화재·다툼이면 LLM 없이 고정 문구, handling_type=현장조치,
       연결 페이지 없음 (router.py 머리 주석 [1])
    4. 질문 임베딩 (rag.embed_query). FAQ 조회와 검색에 같은 벡터를 씀
    5. _plan() 2번 FAQ 캐시: 어드민이 등록한 FAQ 와 유사도가 FAQ_THRESHOLD(기본 0.85) 이상이면 그 답변 그대로
       (cache_hit=1, 근거 id "{축제}_faq-{id}"). 실시간 정보 질문은 건너뜀. '테스트만' FAQ 는 테스트 대화에서만 걸림
    6. _plan() 3번 검색: 활성 축제 컬렉션에서 상위 4개 (rag.py 머리 주석 [1]). 키워드로 못 정한 값은 검색으로 정함
       - 카테고리: 검색 1위 청크의 category (1위 동점이면 행사기본정보가 아닌 쪽, _top_chunk)
       - 위치 질문 종류: 그 카테고리로 다시 정함 ("보물찾기 어디예요?" → 부스·존 → 프로그램 장소라 되묻지 않음)
       - 문의 유형: router.type_from_search (router.py 머리 주석 [2-2])
       - 연결 페이지: 아래 [1-1]
    7. _plan() 4번 위치 되묻기: 길찾기·주차 질문인데 이 세션의 위치를 모르면 LLM 없이 한 번만 되물음.
       질문에 지금 있는 곳이 들어 있으면 묻지 않고 그곳을 현재 위치로 저장 (location.py 머리 주석 [1])
    8. _plan() 5번 프롬프트: 규칙 + 위치 규칙 + 근거(걸린 운영 공지가 맨 앞) + 직전 대화 (rag.build_messages,
       rag.py 머리 주석 [2])
    9. answer(): llm.chat() 스트리밍. 답변 맨 앞의 처리 유형 표시를 떼어 handling_type 으로 씀
       (rag.py 머리 주석 [3-1]). 실패하면 [3]
    10. answer(): 개인정보를 가린 뒤 로그 저장 (db.add_message → db.mask_pii), 마지막에 done 이벤트 ([2])

[1-1] 연결 페이지(linked_page) 정하는 순서
    출처(참고 자료)와 연결 페이지는 LLM 이 쓰지 않고 서버가 붙임. 위에 있는 것이 먼저임.
    1. 혼잡도 질문이고 축제 설정 page_links["혼잡도"] 가 있으면 실시간 혼잡도 페이지
       (질문 키워드로 카테고리가 교통·주차로 정해졌으면 쓰지 않음. router.py 머리 주석 [3])
    2. 운영 공지(notices) 의 link: 이번 질문에 걸렸거나, 직전 질문에 걸렸고 이번 질문이 주제를 새로 정하지 않는
       후속 질문일 때 (_follow_up). 목록 앞쪽 공지가 먼저
    3. 검색 1위 근거 섹션의 '페이지:' 줄 (카테고리가 같고 질문과 낱말이 겹칠 때, _chunk_page)
    4. 카테고리별 page_links. 그 키가 없으면 home.
       축제와 관계없어 보이는 질문(키워드도 없고 근거와 낱말도 거의 안 겹침)은 검색 1위가 우연이라 home
    - 안전 라우터 답변: 연결 페이지 없음
    - FAQ 캐시 답변: FAQ 에 적은 연결 페이지, 없으면 4 (키워드로 정한 카테고리 기준)
    - 링크 글자(linked_label)는 축제 설정 link_labels 에 적은 것만. 없으면 null (화면 기본 글자)

[2] SSE 이벤트 형식
    event: token  data: {"text": 답변 조각}   여러 번. 고정 문구(안전·FAQ·되묻기·대체 문구)는 한 번에 통째로
    event: done   data: {...}                 마지막에 1번
    done 의 키
        message_id        /api/feedback 에 보낼 답변 id
        handling_type     즉시답변 / 페이지연결 / 현장조치 / null (되묻기·대체 문구)
        inquiry_type      문의 유형 10종 또는 기타 (router.INQUIRY_TYPES). 검색 전에 끝난 답변은 null 일 수 있음
        category          지식베이스 카테고리 6종 (못 정하면 null)
        linked_page       연결 페이지 주소 (없으면 null)
        linked_label      그 링크의 글자 (null 이면 화면 기본 글자)
        sources           참고한 근거 [{"title", "pages"}]
        chips             답변 아래 선택 버튼 (위치 되묻기 칩, 대체 문구 때 빠른 질문)
        cache_hit         FAQ 캐시 답변이면 true
        realtime_request  실시간 정보 요청이면 true
        failed            LLM·임베딩 실패로 끝났으면 true (화면이 "다시 시도" 버튼을 붙임)

[3] 장애·지연 대비
    - LLM 동시 호출은 LLM_MAX_CONCURRENCY(기본 2)건까지. 자리 대기 포함 20초 안에 첫 글자가 안 오거나 도중에
      멈추면 실패로 봄 (llm.py 머리 주석 [3])
    - 첫 글자 전에 실패: FALLBACK_TEXT + 빠른 질문 칩(축제 설정 quick_questions). 연결 페이지·출처는 비움
    - 답변 도중 실패: 이미 보낸 글자 뒤에 CUT_OFF_TEXT 를 덧붙임
    - 질문 임베딩 실패(임베딩 서버 장애): 검색·FAQ 모두 못 하므로 바로 FALLBACK_TEXT + 빠른 질문 칩
    - 안전 라우터는 임베딩·LLM 을 쓰지 않으므로 서버 장애 중에도 동작함
    - 빠른 질문을 어드민 FAQ 캐시에도 등록해 두면 LLM 이 느리거나 멈췄을 때 칩을 눌러도 FAQ 로 바로 답함
      (질문 임베딩이 필요하므로 임베딩 서버는 살아 있어야 함)
    - 위 세 경우 모두 done 의 failed=true → 화면에 "다시 시도" 버튼. 누르면 같은 질문을 새 질문처럼 다시 보냄
      (횟수 제한에도 셈). 서버는 저절로 다시 부르지 않음: 한도 초과(429)일 때 요청만 늘어남
    - 실패한 답변과 그 질문은 다음 질문의 직전 대화에서 뺌 (_history)
    - 대체 문구로 끝난 답변은 handling_type=null 로 로그에 남음
    - 프롬프트 길이 상한(문맥 길이 대비): llm.py 머리 주석 [3-1]

참고:
    - 문의 유형·카테고리·실시간 판정: router.py 머리 주석 [2]·[3]
    - 로그 칸과 KPI 집계: db.py 머리 주석 [1]·[3]
"""
import json
import logging
import re
import time
from datetime import date
from typing import Iterator

import db
import llm
import location
import rag
import router

# LLM 에 넘길 직전 대화 턴 수 (질문+답변 = 1턴). 프롬프트 상한(llm.py 머리 주석 [3-1]) 때문에 짧게
# NOTE: 2 보다 줄이면 두 단계 위치 되묻기 뒤 원래 질문(4칸 앞)을 못 찾음 (location.asked_back)
HISTORY_TURNS = 2
FALLBACK_TEXT = "답변을 가져오지 못했어요. 잠시 후 다시 시도해 주세요."
CUT_OFF_TEXT = "\n\n(답변이 중간에 끊겼어요. 다시 시도해 주세요.)"

log = logging.getLogger(__name__)


def answer(session: dict, festival: dict, question: str) -> Iterator[str]:
    """질문 하나에 답하고 SSE 이벤트 문자열을 차례로 내보냄.

    끝나면 질문·답변을 대화 로그에 남김. 흐름은 머리 주석 [1], 이벤트 형식은 [2].

    Args:
        session: sessions 행 (session_uuid, is_test, current_location 사용)
        festival: 응대용 축제 설정 (app.festival_config 결과. 어드민이 바꾼 연락처 반영)
        question: 방문객 질문 (app 에서 빈 값·300자 검사를 마친 것)
    Yields:
        SSE 이벤트 문자열 (token 여러 번, 마지막에 done 1번)
    """
    started = time.monotonic()
    sid, fid = session["session_uuid"], festival["id"]
    history = _history(sid)       # 이번 질문을 저장하기 전에 읽음
    db.add_message(sid, fid, "user", question)

    # 위치 되묻기 직후의 대답이면 원래 질문과 합쳐 분류·검색·생성 ("화장실 어디예요?" + "무대 앞")
    # 두 단계로 묻는 축제(location.ask_first 설정)는 1단계 대답("차로 오는 중이에요")에 LLM 없이 2단계 되묻기로 답함
    current_location = session["current_location"]
    query = question
    back = location.asked_back(festival, history)
    second = location.second_ask(festival, question) if back == 2 else None
    if second:
        r = router.route(history[-2]["content"])        # 로그의 분류·연결 페이지는 원래 질문 기준
        plan = {**_empty_plan(r), **_link(festival, r["category"]), "text": second[0], "chips": second[1]}
    else:
        if back and location.answers_ask(festival, question):
            query = f"{history[-back]['content']} {question}"
            history = history[:-back]       # 원래 질문·되묻기는 합친 질문이 대신함
            if location.mentions_landmark(festival, question):     # 위치를 말했을 때만 저장 ("교통약자 동행"은 위치가 아님)
                current_location = question[:40]
                db.set_current_location(sid, current_location)
        plan = _plan(sid, festival, query, history, current_location, _today(session),
                     is_test=bool(session["is_test"]))

    # 답변 글자 내보내기: 고정 문구는 한 번에, LLM 답변은 조각마다
    if "messages" in plan:
        text, handling_type = "", None
        try:
            handling_type, pieces = rag.split_handling_tag(llm.chat(plan["messages"]))
            for piece in rag.strip_source_tags(pieces):
                if not text:
                    piece = piece.lstrip()      # 처리 유형 표시 뒤 공백
                if piece:
                    text += piece
                    yield _sse("token", {"text": piece})
        except llm.LLMError as e:
            # 첫 글자 전이면 대체 문구, 도중이면 끊김 안내 (머리 주석 [3])
            log.warning("LLM 실패 → 대체 문구 (%s: %s)", type(e).__name__, e)
            notice = CUT_OFF_TEXT if text else FALLBACK_TEXT
            text += notice
            yield _sse("token", {"text": notice})
            handling_type = None
            plan.update(linked_page=None, linked_label=None, sources=[], chips=festival["quick_questions"])
    else:
        text, handling_type = plan["text"], plan["handling_type"]
        yield _sse("token", {"text": text})

    message_id = db.add_message(
        sid, fid, "assistant", text,
        inquiry_type=plan["inquiry_type"], category=plan["category"], keywords=plan["keywords"],
        linked_page=plan["linked_page"],
        handling_type=handling_type, realtime_request=plan["realtime_request"],
        cache_hit=plan["cache_hit"], latency_ms=int((time.monotonic() - started) * 1000),
        source_doc_ids=plan["doc_ids"], model=llm.model_name() if "messages" in plan else None)

    # 키 설명: 머리 주석 [2]
    yield _sse("done", {
        "message_id": message_id,
        "handling_type": handling_type,
        "inquiry_type": plan["inquiry_type"],
        "category": plan["category"],
        "linked_page": plan["linked_page"],
        "linked_label": plan["linked_label"],
        "sources": plan["sources"],
        "chips": plan["chips"],
        "cache_hit": plan["cache_hit"],
        "realtime_request": plan["realtime_request"],
        "failed": _failed(text),
    })


def _failed(text: str) -> bool:
    """LLM·임베딩 실패로 끝난 답변인지 (로그에 남은 글로도 판단할 수 있게 문구로 가림)."""
    return text == FALLBACK_TEXT or text.endswith(CUT_OFF_TEXT)


def _history(sid: str) -> list[dict]:
    """LLM 에 넘기고 위치 되묻기를 판단할 직전 대화 (HISTORY_TURNS 턴).

    실패한 답변과 그 질문, 연결이 끊겨 답변이 없는 질문은 뺌. 그대로 두면 다시 시도할 때 실패 문구가 직전 답변이 되어
    위치 되묻기의 대답("호수무대")이 원래 질문과 이어지지 않음.
    """
    rows = db.recent_turns(sid, HISTORY_TURNS + 5)      # 실패가 이어져도 그 앞의 대화를 찾을 만큼
    turns = [(q, a) for q, a in zip(rows, rows[1:])
             if q["role"] == "user" and a["role"] == "assistant" and not _failed(a["content"])]
    return [m for turn in turns[-HISTORY_TURNS:] for m in turn]


def shown_history(sid: str, turns: int) -> list[dict]:
    """새로고침 때 화면에 다시 그릴 대화. 다시 시도한 실패 답변은 화면에서처럼 빼고, 남은 실패 답변에는 failed 를 붙임.

    Args:
        sid: 세션 UUID
        turns: 읽을 턴 수
    Returns:
        [{"role", "content", "failed"}], 오래된 것부터
    """
    shown = []
    for row in db.recent_turns(sid, turns):
        if (row["role"] == "user" and len(shown) >= 2 and shown[-1]["failed"]
                and shown[-2]["content"] == row["content"]):
            del shown[-2:]
        shown.append({**row, "failed": row["role"] == "assistant" and _failed(row["content"])})
    return shown


def _plan(sid: str, festival: dict, query: str, history: list[dict], current_location: str | None,
          today: date, is_test: bool = False) -> dict:
    """어떻게 답할지 정함 (LLM 은 부르지 않음).

    순서는 머리 주석 [1] 의 3~8. 사용자가 말한 위치는 여기서 저장함 (db.set_current_location).

    Args:
        sid: 세션 UUID
        festival: 응대용 축제 설정
        query: 질문 (위치 되묻기 대답이면 원래 질문과 합친 것)
        history: LLM 에 넘길 직전 대화 (합친 경우 원래 질문·되묻기는 뺀 것)
        current_location: 세션에 저장된 현재 위치 (모르면 None, 되물었지만 못 들었으면 location.UNKNOWN)
        today: '오늘'로 볼 날짜 (_today)
        is_test: 테스트 대화 여부 ('테스트만' FAQ 사용)
    Returns:
        고정 답변이면 "text" + "handling_type", LLM 으로 답하면 "messages"(LLM 에 보낼 메시지).
        공통 키는 _empty_plan 과 같음 (inquiry_type, category, linked_page, sources, chips 등)
    """
    fid = festival["id"]
    r = router.route(query)
    plan = _empty_plan(r)

    # 1. 안전 라우터: 미아·응급·화재·다툼은 LLM 없이 고정 문구
    if r["safety"]:
        return {**plan, "text": router.safety_reply(r["safety"], festival["help_desk"], festival["staff_phone"]),
                "handling_type": "현장조치"}

    try:
        query_vec = rag.embed_query(query)
    except llm.LLMError as e:
        log.warning("임베딩 실패 → 대체 문구 (%s)", e)
        return {**plan, "text": FALLBACK_TEXT, "chips": festival["quick_questions"]}

    # 2. FAQ 캐시: 어드민이 등록한 검증 답변을 그대로 씀. 실시간 질문은 고정 답변이 맞지 않아 건너뜀
    #    '테스트만' 표시한 FAQ 는 테스트 대화에서만 걸림 (확인한 뒤 표시를 끄면 공개)
    faq = None if r["realtime_request"] else rag.faq_lookup(fid, query_vec, include_test=is_test)
    if faq and faq["hit"]:
        link = {"linked_page": faq["linked_page"], "linked_label": None} if faq["linked_page"] else _link(festival, r["category"])
        return {**plan, **link, "text": faq["answer"], "handling_type": faq["handling_type"],
                "inquiry_type": faq["inquiry_type"] or r["inquiry_type"] or router.OTHER_TYPE,
                "cache_hit": True, "doc_ids": [faq["id"]], "sources": [{"title": "자주 묻는 질문", "pages": ""}]}

    # 3. 검색. 키워드로 카테고리가 안 정해졌으면 검색 1위 청크의 카테고리를 쓰고, 위치 질문 종류도 그 카테고리로 다시 정함
    #    ("보물찾기 어디예요?" → 부스·존 → 프로그램 장소라 되묻지 않음)
    chunks = rag.search(fid, query, query_vec)
    top = _top_chunk(chunks)
    category = r["category"] or (top["meta"]["category"] if top else None)
    intent = r["location"] if r["category"] else router.location_intent(query, category)
    # 문의 유형도 키워드로 안 정해졌으면 검색 결과로 정함 (router.type_from_search)
    # 질문과 낱말이 겹치는 근거가 2개 미만이면 축제와 관계없는 질문("안녕하세요", "주식 추천해줘")으로 봄
    inquiry_type = r["inquiry_type"]
    related = sum(1 for c in chunks if c["bm25_rank"]) >= 2
    if not inquiry_type:
        inquiry_type = router.type_from_search(query, category, related)
    # 연결 페이지 순서는 머리 주석 [1-1]
    # 혼잡도 페이지는 질문 키워드로 정한 카테고리가 교통·주차면 쓰지 않음 (검색으로 정한 카테고리는 보지 않음)
    congestion_page = r["congestion"] and r["category"] != "교통·주차" and rag.CONGESTION_LINK in festival["page_links"]
    link = _link(festival, rag.CONGESTION_LINK if congestion_page else category if r["category"] or related else "home")
    # 검색 1위 근거 섹션에 연결 페이지(kb.md 의 '페이지:' 줄)가 있으면 카테고리별 페이지 대신 그 페이지 (예: 체험 예약 페이지)
    page = None if congestion_page else _chunk_page(top, category)
    if page:
        link = page
    # 운영 공지(notices)의 link: 이번 질문에 걸렸거나, 직전 질문에 걸린 공지면 짧은 후속 질문("예약은 어떻게 해요?")에만
    notices = _notices(festival, query, history)
    for notice in notices:
        if notice["link"] and not congestion_page and (notice["hit_now"] or _follow_up(r)):
            link = {"linked_page": notice["link"], "linked_label": notice["link_label"]}
            break
    plan.update(category=category, inquiry_type=inquiry_type, **link)

    # 4. 위치 되묻기: 길찾기·주차 질문인데 이 세션에서 아직 안 물어봤으면 한 번만 물음
    #    질문에 지금 있는 곳이 들어 있으면("무대 앞인데 화장실 어디예요?") 묻지 않고 그곳을 현재 위치로 씀
    #    (이미 아는 위치가 있어도 새로 말한 곳으로 바꿈)
    #    위치를 말하고 주차장을 물으면("본부 앞인데 1주차장은요?") '어디' 같은 말이 없어도 주차 위치 질문으로 봄
    where = location.where_i_am(festival, query)
    if intent is None and category == "교통·주차" and where:
        intent = "주차"
    if intent in ("길찾기", "주차") and where:
        current_location = where
        db.set_current_location(sid, current_location)
    if intent in ("길찾기", "주차") and current_location is None:
        ask, chips = location.first_ask(festival, intent)
        db.set_current_location(sid, location.UNKNOWN)      # 대답을 못 들어도 다시 묻지 않음
        return {**plan, "text": ask, "chips": chips}

    # 5. 생성 준비 (LLM 호출은 answer() 에서 스트리밍하며 함)
    # 위치를 묻지 않는 교통·주차 질문("주차 자리 있어요?", "셔틀 몇 시예요?")에도 location.md 의 [주차] 규칙
    # (수용 대수·셔틀 안내)은 넣음. [공통] 위치 규칙(현재 위치·답변 형식)은 넣지 않음
    # 걸린 운영 공지는 [근거] 맨 앞
    chunks = notices + chunks
    messages, used = rag.build_messages(festival, query, chunks, history,
                                        location_intent=intent, current_location=current_location,
                                        parking_rules=intent is None and category == "교통·주차",
                                        realtime=r["realtime_request"], today=today,
                                        page_label=link["linked_label"], congestion_page=congestion_page)
    return {**plan, "messages": messages,
            "doc_ids": [c["id"] for c in used],
            "sources": [{"title": c["meta"]["title"], "pages": c["meta"]["pages"]} for c in used]}


def _today(session: dict) -> date:
    """'오늘'로 볼 날짜. 시연 기준일(어드민 설정)은 테스트 대화에만 쓰고 실제 방문객은 항상 진짜 오늘."""
    demo = db.get_demo_date()
    return demo if demo and session["is_test"] else date.today()


def _top_chunk(chunks: list[dict]) -> dict | None:
    """검색 1위 청크 (카테고리·연결 페이지를 정할 때 씀).

    1위가 동점이면 행사기본정보가 아닌 쪽을 씀. 축제 개요는 프로그램 이름을 모두 나열한 요약이라
    "보물찾기"처럼 이름만 물어도 상세 섹션과 RRF 점수가 같게 나옴 (한쪽은 BM25 1위·벡터 2위, 다른 쪽은 그 반대).
    """
    if not chunks:
        return None
    tied = [c for c in chunks if c["rrf"] == chunks[0]["rrf"]]
    return next((c for c in tied if c["meta"]["category"] != "행사기본정보"), tied[0])


def _chunk_page(top: dict | None, category: str | None) -> dict | None:
    """검색 1위 청크의 섹션에 적힌 연결 페이지 (ingest 가 '페이지:' 줄을 page_url·page_label 메타데이터로 넣음).

    그 청크가 이번 질문의 카테고리와 같고 질문과 낱말이 겹칠 때(BM25 순위 있음)만 씀.
    예) "보물찾기 주차장 어디예요?" → 카테고리가 교통·주차라 1위가 보물찾기 섹션이어도 예약 페이지를 붙이지 않음.
    """
    meta = top["meta"] if top else {}
    if not meta.get("page_url") or meta["category"] != category or not top["bm25_rank"]:
        return None
    return {"linked_page": meta["page_url"], "linked_label": meta.get("page_label") or None}


def _empty_plan(r: dict) -> dict:
    """규칙 분류 결과(router.route)로 채운 기본 plan. 답변 방법은 호출부가 덧붙임."""
    return {"inquiry_type": r["inquiry_type"], "category": r["category"], "keywords": r["keywords"],
            "realtime_request": r["realtime_request"], "handling_type": None,
            "linked_page": None, "linked_label": None, "cache_hit": False, "doc_ids": [], "sources": [], "chips": []}


def _link(festival: dict, key: str | None) -> dict:
    """답변 아래에 붙일 연결 페이지(linked_page)와 링크 글자(linked_label).

    key 는 지식베이스 카테고리 또는 rag.CONGESTION_LINK("혼잡도"). page_links 에 그 키가 없으면 축제 메인(home).
    링크 글자는 축제 설정 link_labels 에 적은 것만 (없으면 None → 화면 기본 글자).
    """
    links = festival["page_links"]
    if key not in links:
        return {"linked_page": links.get("home"), "linked_label": None}
    return {"linked_page": links[key], "linked_label": festival.get("link_labels", {}).get(key)}


def _notices(festival: dict, query: str, history: list[dict]) -> list[dict]:
    """축제 설정의 운영 공지(notices) 중 이번 질문에 걸리는 것을 근거 청크 모양으로 만듦 ([근거] 맨 앞에 넣음).

    지식베이스를 다시 적재할 틈이 없을 때 운영 기준(예: 체험 시작 조건·참가 인원)을 답변에 넣는 용도.
    patterns 는 띄어쓰기를 지운 질문과 비교하는 정규식이고, 비어 있으면 모든 질문에 넣음.
    직전 질문에 걸렸으면 후속 질문("예약은 어떻게 해요?")에도 넣음. exclude 에 걸리는 질문은 뺌
    (예: 일정 공지에서 주차 질문 제외). 설정 형식은 app.py 머리 주석 [7].

    Args:
        festival: 응대용 축제 설정
        query: 이번 질문
        history: 직전 대화 (질문, 답변, … 순서)
    Returns:
        청크 목록. 청크마다 id·text·meta 와 link·link_label(공지의 연결 페이지, _plan 이 씀),
        hit_now(이번 질문에 직접 걸렸는지)
    """
    now = "".join(query.split())
    previous = "".join(history[-2]["content"].split()) if len(history) >= 2 else ""    # 직전 턴의 질문
    chunks = []
    for n, notice in enumerate(festival.get("notices", []), 1):
        hit_now = _matches(notice, now)
        if hit_now or _matches(notice, previous):
            chunks.append({"id": f"{festival['id']}_notice-{n}", "text": notice["text"],
                           "meta": {"category": "", "title": "운영 안내", "pages": ""},
                           "link": notice.get("link"), "link_label": notice.get("link_label"), "hit_now": hit_now})
    return chunks


def _matches(notice: dict, compact: str) -> bool:
    """patterns 중 하나에 걸리고(비어 있으면 항상) exclude 에는 걸리지 않으면 True."""
    hit = not notice["patterns"] or any(re.search(p, compact) for p in notice["patterns"])
    return hit and not any(re.search(p, compact) for p in notice.get("exclude", []))


def _follow_up(r: dict) -> bool:
    """주제를 새로 정하는 말(카테고리 키워드, 실시간·혼잡도, 위치 질문)이 없는 후속 질문인지 ("예약은 어떻게 해요?", "몇 마리까지요?")."""
    return r["category"] is None and not r["realtime_request"] and r["location"] is None


def _sse(event: str, data: dict) -> str:
    """SSE 이벤트 한 개 (event 줄 + data 줄 + 빈 줄)."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
