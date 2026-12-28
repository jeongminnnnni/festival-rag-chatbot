"""SQLite 저장소: 설정·세션·대화 로그·피드백·FAQ 캐시, 개인정보 마스킹.

DB 는 db/chatbot.db 파일 하나 (WAL 모드라 -wal·-shm 파일이 함께 생김). 첫 실행 때 생김.
SQLite 접근은 이 모듈에서만 함. 연결은 쓸 때마다 짧게 열고 닫음 (waitress 스레드 여러 개가 함께 씀).
활성 축제 ID 는 get_festival_id() 한 곳에서만 읽음 (축제를 URL 로 고르게 바꿀 지점).

    .venv/bin/python db.py <축제 ID>  DB 를 만들고(처음이면 활성 축제 = 그 ID) 테이블별 행 수·설정을 출력

[1] 테이블
    열 정의와 열마다의 뜻은 아래 SCHEMA 의 SQL 주석.
        테이블    한 줄                         주요 열
        settings  설정 하나                     key, value ([2])
        sessions  대화 1개 (브라우저 UUID 1개)  festival_id, is_test, current_location
        messages  질문 또는 답변 1개            role, content, 분류·처리 값 (답변 줄만)
        feedback  답변 1개의 피드백             resolved (1 해결됐어요 / 0 아니요)
        faq       어드민이 등록한 FAQ 1건       question, answer, embedding, embed_model, test_only
    - messages: 질문 1개 = 두 줄 (role='user' 질문 줄, role='assistant' 답변 줄). 분류 결과는 답변 줄에만 채움
        - inquiry_type = 문의 유형 10종 + 기타 (router.INQUIRY_TYPES, 로그·KPI 용)
        - category = 지식베이스 카테고리 6종 (검색·연결 페이지용). 두 분류는 따로 둠
        - handling_type = 즉시답변 / 페이지연결 / 현장조치. 위치 되묻기·대체 문구는 NULL
        - FAQ 캐시로 답한 줄: cache_hit=1, source_doc_ids = "{축제 ID}_faq-{faq.id}" 하나 (faq 의 hits 집계에 씀)
        - model 은 LLM 을 부른 답변만 채움 (안전 고정 문구·FAQ·되묻기는 NULL)
        - created_at 은 DB 기본값 (서버 현지 시각)
    - 개인정보 가림(mask_pii)은 저장할 때 함: messages.content·keywords, sessions.current_location
    - sessions.is_test: 세션을 만들 때의 테스트 모드. 테스트 세션은 로그 조회·집계에서 기본으로 뺌
    - sessions.current_location: 위치 되묻기로 들은 위치 (같은 세션에서 다시 묻지 않음).
      못 들었으면 "모름"(location.UNKNOWN)
    - faq: 벡터 DB 를 쓰지 않고 질문 벡터를 JSON 글로 저장. 요청마다 읽어 코사인 유사도로 조회함
      (rag.faq_lookup, FAQ 는 많아야 수십 개) → 저장 즉시 반영. embed_model 이 지금 EMBED_MODEL 과 다르면 조회에서 빠짐
      (어드민 목록에 표시, '수정 저장'으로 다시 임베딩)
    - init_db 는 서버 시작 때마다 부름. 있는 테이블·데이터는 그대로 두고(CREATE TABLE IF NOT EXISTS)
      설정도 처음 한 번만 채움
    - WARNING: db/chatbot.db 를 지우면 대화 로그·피드백·FAQ 캐시가 사라지고 활성 축제·테스트 모드·바꾼 연락처가
      처음 값으로 돌아감. 백업할 때는 서버를 멈추고 -wal·-shm 까지 함께 복사하거나 sqlite3 의 .backup 을 씀

[2] settings 키
        키                  값                                   바꾸는 곳 (어드민)
        active_festival     활성 축제 ID                         POST /api/admin/festival
        test_mode           "1" 켜짐 / "0" 꺼짐                  POST /api/admin/test-mode
        demo_date           시연 기준일 "YYYY-MM-DD", 없으면 ""  POST /api/admin/demo-date
        contacts:{축제 ID}  어드민이 바꾼 연락처 (JSON)          POST /api/admin/contacts
    - 처음 init_db 때 채우는 값: active_festival = 인자로 받은 축제 (app.py 는 festivals/ 의 이름순 첫 축제),
      test_mode = "0", demo_date = ""
    - contacts:{축제 ID} 값: {"staff_contact": {"label", "phone"} | null, "emergency_contacts": [{"label", "phone"}, ...]}.
      키가 없으면 festivals/{id}.json 의 기본값을 씀 (app.festival_config). 기본값으로 되돌리기 = 키 삭제
    - 값은 요청마다 읽음 → 어드민에서 바꾸면 재시작 없이 바로 반영

[3] 로그 활용·KPI 집계
    어드민 '요약'·'대화 로그'는 list_logs·log_summary 를 씀 (GET /api/admin/logs). 테스트 세션은 기본으로 뺌.
    로그 한 건 = 답변 줄 하나, 질문은 같은 세션에서 바로 앞의 user 줄.
        로그                               알 수 있는 것                                  활용
        inquiry_type 별 건수               방문객이 무엇을 많이 묻는지                    빠른 질문 칩, FAQ 선정
        keywords                           유형을 정한 규칙 키워드 (비면 규칙에 안 걸림)  router.py 키워드 보강
        linked_page                        어느 페이지로 보냈는지                         연결 페이지 구성·우선순위  
        handling_type = 현장조치           안전 질문, 근거가 없어 문의처로만 안내한 질문  지식베이스·운영 기준 보완 목록
        feedback.resolved = 0              답은 했지만 불만족한 질문                      답변 품질 점검
        realtime_request = 1               대기 시간·혼잡·만차 등 실시간 정보 수요        실시간 연계 투자 근거
        cache_hit = 1                      FAQ 캐시로 답한 질문                           FAQ 효과 확인
        latency_ms, source_doc_ids, model  응답 시간, 근거 청크, 답변 모델                모델 교체 비교, 지식베이스 개선
    - log_summary 키: answers, sessions, instant(즉시답변), page(페이지연결), onsite(현장조치), no_type(처리 유형 없음),
      realtime, cache_hit, resolved, unresolved, avg_latency_ms,
      by_inquiry_type([{"inquiry_type", "n"}], 값 없음은 "미분류")
    - 1차 해소율 = resolved / (resolved + unresolved). 피드백 응답률 (resolved + unresolved) / answers 도 함께 봄
      (누른 사람이 적으면 한쪽으로 쏠림). 현장 테스트 뒤 측정 예정, 테스트 대화는 빼고 셈
    - 로그 6종의 열: 문의 내용·질문 시간 = 질문 줄의 content·created_at,
      인식 키워드·문의 유형·연결 페이지·처리 방식 = 답변 줄의 keywords·inquiry_type·linked_page·handling_type
    - 빈 값의 뜻
        - keywords: 규칙이 인식하지 못한 질문 → 키워드 사전 보강 대상.
          값은 규칙에 걸린 글자를 띄어쓰기 없이 씀 (예: "주차", "화장실")
        - linked_page: 안전 질문(링크 없음이 정답), LLM·임베딩 실패 대체 문구
        - handling_type: 위치 되묻기·대체 문구. 되물은 질문의 최종 처리 유형은 다음 답변 줄에 남음

참고:
    - 어드민 API 와 화면: app.py 머리 주석 [5], private/admin.html 머리 주석 [1]
    - 개인정보 처리 전체: app.py 머리 주석 [6]
"""
import json
import re
import sqlite3
import sys
import uuid
from contextlib import contextmanager
from datetime import date
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "db" / "chatbot.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,               -- active_festival, test_mode, demo_date, contacts:{축제 id}
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_uuid     TEXT PRIMARY KEY,
    festival_id      TEXT NOT NULL,
    is_test          INTEGER NOT NULL DEFAULT 0,
    current_location TEXT,                -- 사용자가 말해준 위치 기준점 (같은 세션에서 다시 묻지 않기)
    created_at       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS messages (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_uuid     TEXT NOT NULL REFERENCES sessions(session_uuid),
    festival_id      TEXT NOT NULL,
    role             TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content          TEXT NOT NULL,       -- 개인정보를 가린 뒤 저장
    created_at       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    -- 아래는 답변(assistant) 줄에만 채운다
    inquiry_type     TEXT,                -- 문의 유형 10종 + 기타 (router.INQUIRY_TYPES, KPI 용)
    category         TEXT,                -- 지식베이스 카테고리 6종 (검색·연결 페이지용)
    keywords         TEXT,                -- 쉼표로 구분
    linked_page      TEXT,
    handling_type    TEXT CHECK (handling_type IN ('즉시답변', '페이지연결', '현장조치')),
    realtime_request INTEGER NOT NULL DEFAULT 0,   -- 대기 시간·혼잡도 등 실시간 정보 요청
    cache_hit        INTEGER NOT NULL DEFAULT 0,   -- FAQ 캐시로 답함
    latency_ms       INTEGER,
    source_doc_ids   TEXT,                -- 근거 청크 id, 쉼표로 구분
    model            TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_uuid, id);
CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at);
CREATE TABLE IF NOT EXISTS feedback (
    message_id INTEGER PRIMARY KEY REFERENCES messages(id),
    resolved   INTEGER NOT NULL,          -- 1 해결됐어요 / 0 아니요
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
-- FAQ 캐시: 어드민이 등록한 검증 답변. 비슷한 질문(유사도 >= FAQ_THRESHOLD)이 오면 LLM 없이 answer 를 보낸다
CREATE TABLE IF NOT EXISTS faq (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    festival_id   TEXT NOT NULL,
    question      TEXT NOT NULL,
    answer        TEXT NOT NULL,
    inquiry_type  TEXT,                   -- 문의 유형 10종 + 기타. 비우면 규칙 분류 결과를 쓴다
    handling_type TEXT NOT NULL DEFAULT '즉시답변' CHECK (handling_type IN ('즉시답변', '페이지연결', '현장조치')),
    linked_page   TEXT,                   -- 비우면 카테고리별 연결 페이지
    test_only     INTEGER NOT NULL DEFAULT 0,   -- 1 이면 테스트 대화에만 적용 (확인한 뒤 끄면 공개)
    embedding     TEXT NOT NULL,          -- 질문 벡터 (JSON 배열). 저장할 때 임베딩 서버로 만든다
    embed_model   TEXT NOT NULL,          -- 벡터를 만든 임베딩 모델. 지금 설정과 다르면 조회에서 뺀다
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_faq_festival ON faq(festival_id);
"""


@contextmanager
def connect():
    """SQLite 연결을 열어 내주고 블록이 끝나면 닫음.

    쓸 때마다 짧게 열고 닫음 (waitress 스레드 여러 개가 함께 써도 안전). 외래 키 검사를 켜고,
    다른 쓰기로 잠겨 있으면 10초까지 기다림.

    Yields:
        sqlite3.Connection (행은 sqlite3.Row)
    """
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:          # 블록이 정상으로 끝나면 commit, 예외면 rollback
            yield conn
    finally:
        conn.close()


def init_db(default_festival: str) -> None:
    """테이블을 만들고 WAL 모드를 켬. 서버 시작 때마다 부름.

    이미 있는 테이블·데이터는 그대로 두고, 설정은 처음 한 번만 기본값으로 채움 (머리 주석 [2]).

    Args:
        default_festival: DB 를 처음 만들 때의 활성 축제 ID (예: "spring-fest")
    """
    DB_PATH.parent.mkdir(exist_ok=True)
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.executemany("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                         [("active_festival", default_festival), ("test_mode", "0"), ("demo_date", "")])


# ---------- 설정 ----------

def _get_setting(key: str) -> str:
    """settings 값 하나를 읽음. 키가 없으면 RuntimeError (init_db 를 먼저 불러야 함)."""
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise RuntimeError(f"설정 '{key}' 가 없습니다. db.init_db() 를 먼저 실행하세요")
    return row["value"]


def _set_setting(key: str, value: str) -> None:
    """settings 값 하나를 저장함 (있으면 덮어씀)."""
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))


def get_festival_id() -> str:
    """지금 응대할 축제 ID (settings 의 active_festival).

    축제 ID 는 반드시 이 함수로만 읽음. 축제를 URL 로 고르게 바꿀 때 이 함수만 고치면 됨.

    Returns:
        축제 ID (예: "spring-fest")
    """
    return _get_setting("active_festival")


def set_festival_id(festival_id: str) -> None:
    """활성 축제를 바꿈. 다른 축제의 진행 중 세션은 다음 질문 때 만료됨 (app.active_session)."""
    _set_setting("active_festival", festival_id)


def is_test_mode() -> bool:
    """테스트 모드가 켜져 있는지. 켜져 있는 동안 새로 만든 세션은 is_test=1."""
    return _get_setting("test_mode") == "1"


def set_test_mode(on: bool) -> None:
    """테스트 모드를 켜고 끔."""
    _set_setting("test_mode", "1" if on else "0")


def get_demo_date() -> date | None:
    """시연 기준일. 테스트 대화에서는 '오늘'을 이 날짜로 봄 (끝난 축제를 진행 중처럼 시연, chat._today).

    Returns:
        날짜. 정하지 않았으면 None
    """
    value = _get_setting("demo_date")
    return date.fromisoformat(value) if value else None


def set_demo_date(day: date | None) -> None:
    """시연 기준일을 저장함. None 이면 해제 (빈 글자로 저장)."""
    _set_setting("demo_date", day.isoformat() if day else "")


def get_contacts(festival_id: str) -> dict | None:
    """어드민이 바꾼 축제별 연락처를 읽음 (settings 의 contacts:{축제 ID}).

    Args:
        festival_id: 축제 ID
    Returns:
        {"staff_contact": {"label", "phone"} | None, "emergency_contacts": [{"label", "phone"}, ...]}.
        안 바꿨으면 None (이때는 festivals/{id}.json 의 기본값을 씀)
    """
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (f"contacts:{festival_id}",)).fetchone()
    return json.loads(row["value"]) if row else None


def set_contacts(festival_id: str, contacts: dict | None) -> None:
    """축제별 연락처를 저장함.

    Args:
        festival_id: 축제 ID
        contacts: get_contacts 와 같은 형식 (app.admin_contacts 가 검사한 값). None 이면 지워서 json 기본값으로 되돌림
    """
    with connect() as conn:
        if contacts is None:
            conn.execute("DELETE FROM settings WHERE key = ?", (f"contacts:{festival_id}",))
        else:
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                         (f"contacts:{festival_id}", json.dumps(contacts, ensure_ascii=False)))


# ---------- 세션 ----------

def create_session() -> str:
    """새 세션을 발급함. 지금 활성 축제와 테스트 모드 여부를 함께 기록함.

    Returns:
        세션 UUID (uuid4)
    """
    session_uuid = str(uuid.uuid4())
    festival_id, is_test = get_festival_id(), is_test_mode()
    with connect() as conn:
        conn.execute("INSERT INTO sessions (session_uuid, festival_id, is_test) VALUES (?, ?, ?)",
                     (session_uuid, festival_id, int(is_test)))
    return session_uuid


def get_session(session_uuid: str) -> dict | None:
    """세션 하나를 읽음.

    Returns:
        sessions 행 (session_uuid, festival_id, is_test, current_location, created_at). 없으면 None
    """
    with connect() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE session_uuid = ?", (session_uuid,)).fetchone()
    return dict(row) if row else None


def set_current_location(session_uuid: str, location: str) -> None:
    """사용자가 말한 위치를 저장함. 사용자가 직접 쓴 글이라 개인정보를 가림.

    Args:
        session_uuid: 세션 UUID
        location: 되묻기 대답, 질문에서 찾은 기준점, 또는 못 들었을 때의 location.UNKNOWN
    """
    with connect() as conn:
        conn.execute("UPDATE sessions SET current_location = ? WHERE session_uuid = ?",
                     (mask_pii(location), session_uuid))


# ---------- 대화 로그 ----------

def add_message(session_uuid: str, festival_id: str, role: str, content: str, *,
                inquiry_type: str | None = None, category: str | None = None, keywords: list[str] | None = None,
                linked_page: str | None = None, handling_type: str | None = None,
                realtime_request: bool = False, cache_hit: bool = False,
                latency_ms: int | None = None, source_doc_ids: list[str] | None = None,
                model: str | None = None) -> int:
    """대화 한 줄을 저장함. 본문·키워드는 개인정보를 가린 뒤 저장함.

    질문 줄은 role·content 만, 답변 줄은 분류·처리 값까지 넘김 (머리 주석 [1]).

    Args:
        session_uuid: 세션 UUID
        festival_id: 축제 ID
        role: "user" 또는 "assistant"
        content: 질문 또는 답변 글
        inquiry_type: 문의 유형 10종 + 기타
        category: 지식베이스 카테고리 6종
        keywords: 규칙 분류에 걸린 낱말 (쉼표로 이어 저장)
        linked_page: 답변 아래 연결 페이지 주소
        handling_type: 즉시답변 / 페이지연결 / 현장조치 (되묻기·대체 문구는 None)
        realtime_request: 실시간 정보 요청인지
        cache_hit: FAQ 캐시로 답했는지
        latency_ms: 질문 처리를 시작해 답변을 다 보낼 때까지 걸린 시간
        source_doc_ids: 근거 청크 id (쉼표로 이어 저장)
        model: 답변 모델 이름 (LLM 을 부르지 않았으면 None)
    Returns:
        저장한 줄의 id (답변 줄이면 done 이벤트의 message_id)
    """
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO messages (session_uuid, festival_id, role, content, inquiry_type, category, keywords,
                   linked_page, handling_type, realtime_request, cache_hit, latency_ms, source_doc_ids, model)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (session_uuid, festival_id, role, mask_pii(content), inquiry_type, category,
             mask_pii(_join(keywords)), linked_page, handling_type, int(realtime_request),
             int(cache_hit), latency_ms, _join(source_doc_ids), model))
    return cur.lastrowid


def questions_today() -> int:
    """오늘(서버 현지 날짜) 받은 질문 수. 모든 축제·테스트 대화 포함 (하루 한도용, app.chat_limit)."""
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM messages WHERE created_at >= date('now', 'localtime') AND role = 'user'"
                            ).fetchone()[0]


def recent_turns(session_uuid: str, turns: int = 3) -> list[dict]:
    """세션의 직전 대화를 읽음 (질문+답변 = 1턴).

    LLM 에 넘길 멀티턴(chat.HISTORY_TURNS)과 새로고침 때 화면 복원(app.SHOWN_TURNS)에 씀.

    Args:
        session_uuid: 세션 UUID
        turns: 가져올 턴 수 (최근 turns × 2 줄)
    Returns:
        [{"role", "content"}], 오래된 것부터 (content 는 가린 값)
    """
    with connect() as conn:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE session_uuid = ? ORDER BY id DESC LIMIT ?",
            (session_uuid, turns * 2)).fetchall()
    return [dict(r) for r in reversed(rows)]


def add_feedback(session_uuid: str, message_id: int, resolved: bool) -> bool:
    """답변에 해결됐어요/아니요를 남김. 다시 누르면 덮어씀.

    공개 API 라 자기 세션의 답변(assistant 줄)인지 확인함.

    Args:
        session_uuid: 세션 UUID
        message_id: 답변 줄 id
        resolved: True 해결됐어요 / False 아니요
    Returns:
        저장했으면 True, 이 세션의 답변이 아니면 False
    """
    with connect() as conn:
        owned = conn.execute(
            "SELECT 1 FROM messages WHERE id = ? AND session_uuid = ? AND role = 'assistant'",
            (message_id, session_uuid)).fetchone()
        if owned is None:
            return False
        conn.execute("INSERT OR REPLACE INTO feedback (message_id, resolved) VALUES (?, ?)",
                     (message_id, int(resolved)))
    return True


def _join(items: list[str] | None) -> str | None:
    """목록을 쉼표로 이은 글. 비었으면 None."""
    return ",".join(items) if items else None


# ---------- FAQ 캐시 (어드민이 등록·수정·삭제. 요청마다 읽으므로 저장 즉시 반영) ----------

# hits = 이 FAQ 로 답한 횟수 (FAQ 답변은 source_doc_ids 에 "{축제}_faq-{id}" 하나만 남음)
_FAQ_SELECT = """
    SELECT f.*, (SELECT COUNT(*) FROM messages m
                  WHERE m.cache_hit = 1 AND m.source_doc_ids = f.festival_id || '_faq-' || f.id) AS hits
    FROM faq f
"""


def list_faq(festival_id: str) -> list[dict]:
    """축제의 FAQ 를 모두 읽음 (최근 수정 순, '테스트만' FAQ 포함).

    Args:
        festival_id: 축제 ID
    Returns:
        faq 행 + hits(이 FAQ 로 답한 횟수). embedding 은 JSON 글을 숫자 목록으로 풀어 줌
    """
    with connect() as conn:
        rows = conn.execute(_FAQ_SELECT + "WHERE f.festival_id = ? ORDER BY f.updated_at DESC, f.id DESC",
                            (festival_id,)).fetchall()
    return [{**dict(r), "embedding": json.loads(r["embedding"])} for r in rows]


def get_faq(faq_id: int) -> dict | None:
    """FAQ 한 건 (list_faq 항목과 같은 형식). 없으면 None."""
    with connect() as conn:
        row = conn.execute(_FAQ_SELECT + "WHERE f.id = ?", (faq_id,)).fetchone()
    return {**dict(row), "embedding": json.loads(row["embedding"])} if row else None


def add_faq(festival_id: str, item: dict, embedding: list[float], embed_model: str) -> int:
    """FAQ 를 추가함.

    Args:
        festival_id: 축제 ID
        item: question, answer, inquiry_type, handling_type, linked_page, test_only (app._clean_faq 가 검사한 값)
        embedding: 질문 벡터
        embed_model: 벡터를 만든 임베딩 모델 (llm.embed_model_name())
    Returns:
        새 FAQ id
    """
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO faq (festival_id, question, answer, inquiry_type, handling_type, linked_page, test_only,
                                embedding, embed_model) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (festival_id, item["question"], item["answer"], item["inquiry_type"], item["handling_type"],
             item["linked_page"], int(item["test_only"]), json.dumps(embedding), embed_model))
    return cur.lastrowid


def update_faq(faq_id: int, item: dict, embedding: list[float] | None = None, embed_model: str | None = None) -> None:
    """FAQ 를 수정하고 updated_at 을 갱신함.

    Args:
        faq_id: FAQ id
        item: add_faq 와 같은 형식
        embedding: 다시 임베딩했으면 새 벡터. None 이면 벡터는 그대로 둠
        embed_model: embedding 을 만든 임베딩 모델
    """
    with connect() as conn:
        conn.execute(
            """UPDATE faq SET question = ?, answer = ?, inquiry_type = ?, handling_type = ?, linked_page = ?, test_only = ?,
                              updated_at = datetime('now', 'localtime') WHERE id = ?""",
            (item["question"], item["answer"], item["inquiry_type"], item["handling_type"], item["linked_page"],
             int(item["test_only"]), faq_id))
        if embedding is not None:
            conn.execute("UPDATE faq SET embedding = ?, embed_model = ? WHERE id = ?",
                         (json.dumps(embedding), embed_model, faq_id))


def delete_faq(faq_id: int) -> bool:
    """FAQ 를 지움. 지웠으면 True, 없는 id 면 False."""
    with connect() as conn:
        return conn.execute("DELETE FROM faq WHERE id = ?", (faq_id,)).rowcount > 0


# ---------- 어드민: 로그 조회 ----------

# 답변(assistant) 줄 하나 = 로그 한 건. 질문은 같은 세션에서 바로 앞의 user 줄
_LOG_FROM = """
    FROM messages a
    JOIN sessions s ON s.session_uuid = a.session_uuid
    LEFT JOIN feedback f ON f.message_id = a.id
"""


def _log_where(filters: dict) -> tuple[str, list]:
    """로그 조회 조건을 SQL 로 바꿈 → (WHERE 절, 값 목록).

    filters 키: festival_id(필수), include_test, inquiry_type("미분류" = 값 없음),
    handling_type("없음" = 되묻기·대체 문구), realtime_only, unresolved_only, session_uuid.
    """
    where, params = ["a.role = 'assistant'", "a.festival_id = ?"], [filters["festival_id"]]
    if not filters.get("include_test"):
        where.append("s.is_test = 0")
    if filters.get("inquiry_type") == "미분류":
        where.append("a.inquiry_type IS NULL")
    elif filters.get("inquiry_type"):
        where.append("a.inquiry_type = ?")
        params.append(filters["inquiry_type"])
    if filters.get("handling_type") == "없음":
        where.append("a.handling_type IS NULL")
    elif filters.get("handling_type"):
        where.append("a.handling_type = ?")
        params.append(filters["handling_type"])
    if filters.get("realtime_only"):
        where.append("a.realtime_request = 1")
    if filters.get("unresolved_only"):
        where.append("f.resolved = 0")
    if filters.get("session_uuid"):
        where.append("a.session_uuid = ?")
        params.append(filters["session_uuid"])
    return " AND ".join(where), params


def list_logs(filters: dict, before_id: int | None = None, limit: int = 50) -> list[dict]:
    """질문·답변 쌍을 최근 것부터 읽음. 더 보기는 앞서 받은 마지막 id 를 before_id 로 넘김.

    Args:
        filters: _log_where 의 조건 (app.admin_logs 가 쿼리에서 만듦)
        before_id: 이 id 보다 앞선 것만
        limit: 최대 건수
    Returns:
        [{id, session_uuid, created_at, is_test, question, answer, inquiry_type, category, keywords,
          handling_type, realtime_request, cache_hit, latency_ms, source_doc_ids, linked_page, model,
          resolved(1·0, 피드백 없으면 None)}]
    """
    where, params = _log_where(filters)
    if before_id:
        where += " AND a.id < ?"
        params.append(before_id)
    sql = f"""
        SELECT a.id, a.session_uuid, a.created_at, s.is_test,
               (SELECT u.content FROM messages u
                 WHERE u.session_uuid = a.session_uuid AND u.role = 'user' AND u.id < a.id
                 ORDER BY u.id DESC LIMIT 1) AS question,
               a.content AS answer, a.inquiry_type, a.category, a.keywords, a.handling_type, a.realtime_request,
               a.cache_hit, a.latency_ms, a.source_doc_ids, a.linked_page, a.model, f.resolved
        {_LOG_FROM} WHERE {where} ORDER BY a.id DESC LIMIT ?"""
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, params + [limit])]


def log_summary(filters: dict) -> dict:
    """같은 조건의 집계 (어드민 '요약'). 키별 뜻은 머리 주석 [3].

    Args:
        filters: list_logs 와 같은 조건
    Returns:
        answers, sessions, instant, page, onsite, no_type, realtime, cache_hit, resolved, unresolved,
        avg_latency_ms (값이 없으면 0), by_inquiry_type
    """
    where, params = _log_where(filters)
    with connect() as conn:
        row = conn.execute(f"""
            SELECT COUNT(*) AS answers, COUNT(DISTINCT a.session_uuid) AS sessions,
                   SUM(a.handling_type = '즉시답변') AS instant, SUM(a.handling_type = '페이지연결') AS page,
                   SUM(a.handling_type = '현장조치') AS onsite, SUM(a.handling_type IS NULL) AS no_type,
                   SUM(a.realtime_request) AS realtime, SUM(a.cache_hit) AS cache_hit,
                   SUM(f.resolved = 1) AS resolved, SUM(f.resolved = 0) AS unresolved,
                   CAST(AVG(a.latency_ms) AS INTEGER) AS avg_latency_ms
            {_LOG_FROM} WHERE {where}""", params).fetchone()
        by_type = conn.execute(f"""
            SELECT COALESCE(a.inquiry_type, '미분류') AS inquiry_type, COUNT(*) AS n
            {_LOG_FROM} WHERE {where} GROUP BY 1 ORDER BY n DESC""", params).fetchall()
    summary = {k: (v or 0) for k, v in dict(row).items()}       # 0건이면 SUM·AVG 가 NULL 이라 0 으로
    summary["by_inquiry_type"] = [dict(r) for r in by_type]
    return summary


# ---------- 개인정보 마스킹 ----------

# 위에서부터 차례로 바꿈 (긴 주민번호·카드번호를 전화번호보다 먼저)
# DB 저장과 외부 LLM·임베딩 전송(rag.py)에 함께 씀. 주민번호 뒷자리 5~8 은 외국인등록번호
# NOTE: 가릴 종류를 늘리면 tests/test_llm.py, tests/test_admin.py 로 확인
# _PLATE_CHARS: 차량번호 가운데 글자 (예: 12가 3456)
_PLATE_CHARS = "가나다라마거너더러머버서어저고노도로모보소오조구누두루무부수우주아바사자배하허호"
_PII_PATTERNS = [
    (re.compile(r"(?<!\d)\d{6}[-\s]?[1-8]\d{6}(?!\d)"), "[주민번호]"),
    (re.compile(r"(?<!\d)\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}(?!\d)"), "[카드번호]"),
    (re.compile(r"(?<!\d)(?:\+82[-.\s]?|0)\d{1,2}[-.\s)–—]{0,3}\d{3,4}[-.\s–—]{0,3}\d{4}(?!\d)"), "[전화번호]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[이메일]"),
    (re.compile(rf"(?<!\d)\d{{2,3}}\s?[{_PLATE_CHARS}]\s?\d{{4}}(?!\d)"), "[차량번호]"),
]


def mask_pii(text: str | None) -> str | None:
    """전화번호·주민번호·카드번호·이메일·차량번호를 [전화번호] 같은 표시로 바꿈.

    Args:
        text: 원문 (None·빈 글자면 그대로 돌려줌)
    Returns:
        가린 글
    """
    if not text:
        return text
    for pattern, label in _PII_PATTERNS:
        text = pattern.sub(label, text)
    return text


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("사용법: python db.py <기본 축제 ID>   (예: python db.py spring-fest)")
    init_db(sys.argv[1])
    with connect() as conn:
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
    print(f"DB: {DB_PATH}  (journal_mode={journal})")
    print("테이블: " + ", ".join(f"{t}({n}행)" for t, n in counts.items()))
    print(f"활성 축제: {get_festival_id()}  테스트 모드: {'켜짐' if is_test_mode() else '꺼짐'}")
