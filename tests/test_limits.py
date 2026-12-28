"""요청 횟수 제한(limits.py, app.py 머리 주석 [6-1]) 확인. LLM·임베딩은 가짜라 키가 필요 없음.

    .venv/bin/python tests/test_limits.py

festivals/ 의 축제를 임시 폴더에 적재하므로 실제 db/ 는 건드리지 않음.
"""
import base64
import os
import tempfile
from pathlib import Path

# ingest 를 불러오면 .env 를 읽으므로 그 전에 정해 둠 (늦으면 진짜 API 를 부름)
os.environ["EMBED_MODE"] = os.environ["LLM_MODE"] = "mock"

from common import ROOT, ask, check, finish, new_session, section, start_app

import ingest
import limits

_chroma = tempfile.TemporaryDirectory(prefix="chatbot-chroma-", ignore_cleanup_errors=True)
ingest.CHROMA_DIR = Path(_chroma.name)
for path in (ROOT / "festivals").glob("*.json"):
    ingest.load_kb(path.stem, ingest.build_chunks(path.stem))
client = start_app(admin_password="right")

import app
import db

db.set_festival_id("spring-fest")
clock = [1000.0]
limits.time.monotonic = lambda: clock[0]        # 기다리지 않고 시간을 넘김. chat.py 의 시간 재기도 같이 멈추지만 결과에 영향 없음

section("Limiter")
lim = limits.Limiter(2, 60)
check("한도까지 허용", [lim.hit("a"), lim.hit("a")] == [0, 0])
clock[0] += 10
check("넘으면 남은 초", lim.hit("a") == 50, lim.wait("a"))
check("다른 키는 따로", lim.hit("b") == 0)
clock[0] += 50
check("시간이 지나면 풀림", lim.hit("a") == 0)
check("0 이면 제한 없음", not any(limits.Limiter(0, 60).hit("a") for _ in range(100)))
check("IPv6 는 /64 로 묶음", limits.ip_key("2001:db8::1") == limits.ip_key("2001:db8::2") != limits.ip_key("2001:db8:0:1::1"))
check("IPv4", limits.ip_key("1.2.3.4") == "1.2.3.4" == limits.ip_key("::ffff:1.2.3.4"))

section("대화별 한도")
app.chat_by_session = limits.Limiter(2, 60)
s = new_session(client)
ok = [ask(client, s, "입장료 있어요?")[0] is not None for _ in range(2)]
r = client.post("/api/chat", json={"session_uuid": s, "message": "입장료 있어요?"})
check("한도까지 답하고 그다음은 429", ok == [True, True] and r.status_code == 429, r.status_code)
check("안내 문구와 Retry-After", "60초" in r.get_json()["error"] and r.headers["Retry-After"] == "60", r.get_json())
check("막힌 질문은 로그에 남지 않음", db.questions_today() == 2, db.questions_today())
text, done = ask(client, s, "아이를 잃어버렸어요")
check("막힌 대화도 안전 질문에는 답함", text is not None and done["handling_type"] == "현장조치", done)
check("다른 대화는 됨", ask(client, new_session(client), "입장료 있어요?")[0] is not None)
clock[0] += 60
check("1분 뒤 다시 됨", ask(client, s, "입장료 있어요?")[0] is not None)

section("IP별 한도")
app.chat_by_ip = limits.Limiter(2, 60)
got = [ask(client, new_session(client), "입장료 있어요?")[0] is not None for _ in range(3)]
check("대화를 새로 만들어도 IP 로 막음", got == [True, True, False], got)
r = client.post("/api/chat", json={"session_uuid": new_session(client), "message": "입장료 있어요?"},
                environ_base={"REMOTE_ADDR": "9.9.9.9"})
check("다른 IP 는 됨", r.status_code == 200)
r = client.post("/api/chat", json={"session_uuid": new_session(client), "message": "입장료 있어요?"},
                headers={"X-Forwarded-For": "8.8.8.8"})
check("X-Forwarded-For 로 속일 수 없음", r.status_code == 429)
app.chat_by_ip = limits.Limiter(0, 60)
app.session_by_ip = limits.Limiter(1, 60)
s = new_session(client)
check("새 대화 만들기도 막음", client.post("/api/session", json={}).status_code == 429)
check("쓰던 대화 이어 쓰기는 됨", client.post("/api/session", json={"session_uuid": s}).status_code == 200)

section("하루 전체 한도")
app.RATE_DAILY_TOTAL = db.questions_today() + 1
check("한도까지 됨", ask(client, s, "입장료 있어요?")[0] is not None)
_, (status, body) = ask(client, s, "입장료 있어요?")
check("넘으면 문의처 안내", status == 429 and "중앙광장 종합안내소" in body["error"], body)
check("안전 질문에는 답함", ask(client, s, "사람이 쓰러졌어요")[0] is not None)
app.RATE_DAILY_TOTAL = 0

section("어드민 로그인")


def admin(password: str | None, ip: str = "1.1.1.1") -> int:
    """/admin 을 불렀을 때의 상태 코드 (password 가 None 이면 로그인 정보 없이)."""
    headers = {} if password is None else {"Authorization": "Basic " + base64.b64encode(f"admin:{password}".encode()).decode()}
    return client.get("/admin", headers=headers, environ_base={"REMOTE_ADDR": ip}).status_code


check("로그인 정보가 없는 요청은 세지 않음", {admin(None) for _ in range(20)} == {401} and admin("right") == 200)
check("10번 틀리면 막음", [admin("wrong") for _ in range(11)] == [401] * 10 + [429])
check("막힌 동안은 맞는 비밀번호도 안 됨", admin("right") == 429)
check("다른 IP 는 됨", admin("right", "2.2.2.2") == 200)
clock[0] += 300
check("5분 뒤 풀림", admin("right") == 200)

finish()
