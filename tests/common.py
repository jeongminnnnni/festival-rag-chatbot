"""시험 공통 도구: 임시 DB 로 앱 불러오기, 질문 보내기, 통과/실패 집계.

tests/ 의 모든 시험 파일이 이 모듈을 불러 씀.
앱은 Flask test client 로 부르므로 포트를 열지 않고, DB 는 임시 파일을 써서
실제 db/chatbot.db 에 시험 로그를 남기지 않음.

[1] 시험 파일 목록·실행 명령
    파일            확인하는 것                               LLM               임베딩·적재
    test_router.py  규칙 분류 (router.py)                     안 씀             필요 없음
    test_location.py  있는 곳 알아듣기 (location.py)          안 씀             필요 없음
    test_llm.py     API 키·오류 처리·전송 전 개인정보 가림    가짜 서버          필요 없음 (임시로 적재)
    test_limits.py  요청 횟수 제한                            가짜              필요 없음 (임시로 적재)
    test_links.py   답변 아래 연결 페이지                     가짜              필요 없음 (임시로 적재)
    test_admin.py   어드민 로그인·보안·로그 조회·연락처·FAQ   가짜              필요

    .venv/bin/python tests/test_router.py
    .venv/bin/python tests/test_location.py
    .venv/bin/python tests/test_llm.py
    .venv/bin/python tests/test_limits.py
    .venv/bin/python tests/test_links.py
    .venv/bin/python tests/test_admin.py

    - 자동 시험(test_*.py)은 끝에 "n/n 통과" 를 출력하고, 하나라도 실패하면 종료 코드 1
    - 각 파일이 무엇을 확인하는지는 그 파일의 머리 docstring
    - test_admin.py 는 LLM 대신 가짜 답변을 씀 → 답변 내용이 아니라 "언제 LLM 을 안 불렀는지"를 확인함
    - 방문객·어드민 화면은 브라우저로 직접 확인. 브라우저 자동 시험은 Node·브라우저 실행 파일이 따로 필요해서 넣지 않음
    - 고친 곳별로 돌릴 것
        고친 곳                     돌릴 것
        router.py 키워드·패턴       test_router.py
        location.py                 test_location.py
        app.py 어드민·db.py         test_admin.py
        llm.py·rag.py·db.mask_pii   test_llm.py
        limits.py·app.chat_limit    test_limits.py
        page_links·static/site/     test_links.py

[2] 임시 DB·필요 조건
    - DB: tempfile 임시 폴더의 test.db. start_app() 이 db.DB_PATH 를 바꾼 뒤 app 을 불러옴. 프로세스가 끝나면 지워짐
    - LLM: start_app(mock_llm=True)(기본)면 LLM_MODE=mock 으로 고정. .env 보다 먼저 환경변수를 정해 두면
      load_dotenv 가 덮어쓰지 않음
    - 임베딩: .env 의 EMBED_MODE·EMBED_MODEL 을 그대로 씀. db/chroma/ 의 컬렉션과 같은 임베딩이어야 app 을 불러올 수 있음
    - festivals/*.json 의 모든 축제가 적재돼 있어야 함 (app 을 불러올 때 전부 올림)
    - test_router.py 는 router.py 만 불러서 LLM·임베딩·DB 가 모두 필요 없음
    - 어드민 비밀번호는 start_app(admin_password=...) 로 정함. .env 의 실제 비밀번호는 쓰지 않음
    - 작업 폴더를 프로젝트 루트로 바꾸고 sys.path 에 넣음 → 어느 폴더에서 실행해도 됨
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

_tmp = tempfile.TemporaryDirectory(prefix="chatbot-test-")     # 시험이 끝나면 지워짐
_results = []                                                  # check() 결과 (True/False)


def start_app(admin_password: str = "", mock_llm: bool = True):
    """임시 DB 로 app 을 불러와 test client 를 돌려줌. 프로세스마다 한 번만 부름.

    Args:
        admin_password: 어드민 비밀번호 (빈 글이면 어드민은 503)
        mock_llm: True 면 가짜 답변. False 면 .env 의 LLM 설정을 그대로 씀 (실제 답변)
    Returns:
        Flask test client
    """
    if mock_llm:
        os.environ["LLM_MODE"] = "mock"     # .env 보다 먼저 정해 두면 .env 값이 덮어쓰지 않음
    os.environ["ADMIN_PASSWORD"] = admin_password
    for key in ("RATE_SESSION_PER_MIN", "RATE_IP_PER_MIN", "RATE_DAILY_TOTAL"):
        os.environ[key] = "0"               # 시험이 횟수 제한에 걸리지 않게 끔 (test_limits.py 는 직접 켬)
    import db
    db.DB_PATH = Path(_tmp.name) / "test.db"
    import app                              # app 을 불러오는 순간 DB 를 만들고 축제 컬렉션을 메모리에 올림
    return app.app.test_client()


def new_session(client) -> str:
    """/api/session 으로 새 세션 UUID 를 받음."""
    return client.post("/api/session", json={}).get_json()["session_uuid"]


def ask(client, session_uuid: str, message: str):
    """/api/chat 에 질문 하나를 보내고 SSE 응답을 모음.

    Args:
        client: start_app() 의 test client
        session_uuid: new_session() 결과
        message: 질문
    Returns:
        (답변 글, done 이벤트 dict). 400 같은 오류면 (None, (상태 코드, 응답 JSON))
    """
    resp = client.post("/api/chat", json={"session_uuid": session_uuid, "message": message})
    if resp.status_code != 200:
        return None, (resp.status_code, resp.get_json())
    text, done = "", None
    for block in resp.get_data(as_text=True).strip().split("\n\n"):
        event, data = (line.split(": ", 1)[1] for line in block.splitlines())
        if event == "token":
            text += json.loads(data)["text"]
        else:
            done = json.loads(data)
    return text, done


def check(name: str, ok: bool, detail="") -> None:
    """확인 하나를 기록하고 출력. 실패하면 detail 을 같이 보여 줌.

    Args:
        name: 화면에 보일 확인 이름
        ok: 통과 여부
        detail: 실패 때만 보일 값 (기대·결과 등)
    """
    _results.append(ok)
    print(f"  {'통과' if ok else '실패'}  {name}" + ("" if ok or detail == "" else f"  → {detail}"))


def section(title: str) -> None:
    """출력에 구역 제목을 찍음."""
    print(f"\n[{title}]")


def finish() -> None:
    """통과 수를 출력하고 끝냄. 하나라도 실패하면 종료 코드 1."""
    failed = _results.count(False)
    print(f"\n{len(_results) - failed}/{len(_results)} 통과")
    sys.exit(1 if failed else 0)
