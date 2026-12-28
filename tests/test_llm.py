"""외부 LLM 연동(llm.py)과 전송 전 개인정보 가림 확인. 진짜 API 대신 이 파일이 띄우는 가짜 서버를 부름.

    .venv/bin/python tests/test_llm.py

API 키·네트워크가 필요 없음. festivals/ 의 축제를 임시 폴더에 적재하므로 실제 db/ 도 건드리지 않음.
확인하는 것:
    - 개인정보: /api/chat 으로 보낸 질문·직전 대화·현재 위치가 서버로 나갈 때 가려지는지, 안내팀 번호는 남는지
    - 요청 형식: 인증 헤더, 추론 수준, 답변 길이, gemini-embedding-2 의 용도 표시와 하나씩 보내기
    - 오류: 목록 모양 오류, 깨진 응답, 벡터 수가 다른 응답, 적재 때 429 다시 시도
    - 다시 시도: 실패한 답변이 직전 대화에 끼지 않는지, 새로고침 화면
    - 다른 서버로 API 키가 나가지 않는지
진짜 API 확인은 python llm.py.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

seen = []           # 가짜 서버가 받은 요청 (경로, 인증 헤더, 본문)
ports = set()       # 요청이 온 연결 (연결마다 포트가 다름)
replies = []        # 다음 응답을 바꿀 때 (상태 코드, 본문 bytes). 비면 정상 응답


class FakeAPI(BaseHTTPRequestHandler):
    """OpenAI 호환 서버 흉내."""
    protocol_version = "HTTP/1.1"       # 연결 재사용

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ports.add(self.client_address[1])
        seen.append((self.path, self.headers.get("Authorization"), body))
        if replies:
            status, data = replies.pop(0)
        elif self.path.endswith("/embeddings"):
            # index 없이 줌 (호환 서버마다 있고 없고가 다름)
            status, data = 200, json.dumps({"data": [{"embedding": vector(t)} for t in body["input"]]}).encode()
        else:
            parts = ["[즉시", "답변] ", "안녕", "하세요"]
            data = b"".join(b"data: " + json.dumps({"choices": [{"delta": {"content": p}}]}).encode() + b"\n\n" for p in parts)
            status, data = 200, data + b"data: [DONE]\n\n"
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def vector(text: str) -> list[float]:
    return llm._mock_vector(text)


server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAPI)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}/v1"

# .env 보다 먼저 정해 두면 load_dotenv 가 덮어쓰지 않음
ENV = {"LLM_MODE": "openai", "LLM_BASE_URL": URL, "LLM_API_KEY": "test-key", "LLM_MODEL": "gemini-3.5-flash-lite",
       "LLM_URLS": "", "LLM_THINK": "low", "LLM_MAX_TOKENS": "2048", "EMBED_MODE": "openai",
       "EMBED_MODEL": "gemini-embedding-2", "EMBED_BASE_URL": "", "EMBED_API_KEY": "", "NO_PROXY": "127.0.0.1"}
os.environ.update(ENV)

from common import ROOT, ask, check, finish, new_session, section, start_app

import chat
import db
import ingest
import llm
import rag

# ChromaDB 가 파일을 잡고 있어 윈도에서는 바로 못 지울 수 있음
_chroma = tempfile.TemporaryDirectory(prefix="chatbot-chroma-", ignore_cleanup_errors=True)
ingest.CHROMA_DIR = Path(_chroma.name)
for path in (ROOT / "festivals").glob("*.json"):
    ingest.load_kb(path.stem, ingest.build_chunks(path.stem))
ingest_requests = list(seen)
client = start_app(mock_llm=False)
db.set_festival_id("spring-fest")


def sent(message: str, session_uuid: str | None = None) -> tuple[str, dict, list]:
    """질문 하나를 보내고 (답변, done, 서버로 나간 요청들)."""
    seen.clear()
    text, done = ask(client, session_uuid or new_session(client), message)
    return text, done, list(seen)


def fails(call) -> str | None:
    """LLMError 가 나면 그 메시지, 아니면 None."""
    try:
        call()
    except llm.LLMError as e:
        return str(e)
    return None


section("개인정보 표시 바꾸기 (db.mask_pii)")
for text, expected in [
    ("010-1234-5678", "[전화번호]"), ("01012345678", "[전화번호]"), ("010 - 1234 - 5678", "[전화번호]"),
    ("02)123-4567", "[전화번호]"), ("+82 10-1234-5678", "[전화번호]"),
    ("900101-1234567", "[주민번호]"), ("900101-5234567", "[주민번호]"), ("1234-5678-9012-3456", "[카드번호]"),
    ("me@test.com", "[이메일]"), ("12가 3456", "[차량번호]"),
    ("4월 10일 14:00 ~ 16:00", "4월 10일 14:00 ~ 16:00"), ("참가비 5,000원, 회당 50명", "참가비 5,000원, 회당 50명"),
]:
    check(text, db.mask_pii(text) == expected, db.mask_pii(text))

section("서버로 나가는 글에 개인정보가 없는지")
SECRETS = ["010-1234-5678", "me@test.com", "12가 3456", "12가3456"]
text, done, reqs = sent("입장료 있어요? 제 번호는 010-1234-5678, 메일은 me@test.com 이에요")
dump = json.dumps(reqs, ensure_ascii=False)
check("임베딩 1번 + 답변 1번", [r[0] for r in reqs] == ["/v1/embeddings", "/v1/chat/completions"], [r[0] for r in reqs])
check("질문이 가려져 나감", not any(s in dump for s in SECRETS) and "[전화번호]" in dump and "[이메일]" in dump)
check("안내팀 번호는 프롬프트에 그대로", "02-000-0000" in reqs[1][2]["messages"][0]["content"])
check("답변: 처리 유형 표시를 떼고 보여 줌", (text, done["handling_type"]) == ("안녕하세요", "즉시답변"), (text, done["handling_type"]))
_, done, reqs = sent("입장료 있어요? 차 번호 12가 3456")
check("표시 글자('차량번호')가 분류를 바꾸지 않음", done["inquiry_type"] != "교통·이동" and "12가" not in json.dumps(reqs, ensure_ascii=False), done["inquiry_type"])

s = new_session(client)
sent("화장실 어디 있어요?", s)
_, _, reqs = sent("정문이요 010-1234-5678", s)
dump = json.dumps(reqs, ensure_ascii=False)
check("되묻기 대답의 현재 위치도 가려짐", len(reqs) == 2 and "현재 위치: 정문" in dump and "010-1234" not in dump)
_, _, reqs = sent("입장료 있어요?", s)
check("직전 대화도 가려짐", "정문이요" in json.dumps(reqs, ensure_ascii=False) and "010-1234" not in json.dumps(reqs, ensure_ascii=False))

section("요청 형식")
chat_body = reqs[1][2]
check("API 키를 인증 헤더로", {r[1] for r in reqs + ingest_requests} == {"Bearer test-key"})
check("추론 수준·답변 길이", (chat_body.get("reasoning_effort"), chat_body["max_tokens"]) == ("low", 2048))
check("질문 임베딩의 용도 표시", reqs[0][2]["input"] == ["task: search result | query: 입장료 있어요?"], reqs[0][2]["input"])
check("적재는 문서로, 한 번에 하나씩", all(len(r[2]["input"]) == 1 and r[2]["input"][0].startswith("title: none | text: ")
                                 for r in ingest_requests))

check("연결을 재사용", len(ports) == 1, len(ports))

section("답변에 섞인 신뢰도 태그 빼기")
for pieces, expected in [
    (["[불일", "치] 조명은 ", "바뀔 수 있어요."], "조명은 바뀔 수 있어요."),
    (["매일 10시", " [원문, p2]", " 시작해요."], "매일 10시 시작해요."),
    (["번호는 [전화", "번호] 예요."], "번호는 [전화번호] 예요."),
    (["괄호가 [안 닫힘"], "괄호가 [안 닫힘"),
]:
    got = "".join(rag.strip_source_tags(iter(pieces)))
    check("".join(pieces), got == expected, got)

section("오류 처리")
quota = json.dumps([{"error": {"code": 429, "message": "quota exceeded"}}]).encode()
replies.append((429, quota))
text, done, reqs = sent("입장료 있어요?")
check("임베딩 한도 초과 → 대체 문구, 다시 부르지 않음", len(reqs) == 1 and text == chat.FALLBACK_TEXT and done["failed"] and done["chips"], text)
replies.append((429, quota))
message = fails(lambda: list(llm.chat([{"role": "user", "content": "a"}])))
check("목록 모양 오류도 읽음", message is not None and "quota exceeded" in message, message)
replies.append((200, b"data: {broken\n\n"))
check("깨진 답변 조각 → LLMError", fails(lambda: list(llm.chat([{"role": "user", "content": "a"}]))) is not None)
replies.append((200, b"{}"))
check("임베딩 응답 형식이 다름 → LLMError", fails(lambda: llm.embed(["a"])) is not None)
llm.EMBED_BATCH = 32
replies.append((200, json.dumps({"data": [{"embedding": [1.0]}]}).encode()))
check("두 글을 벡터 하나로 합쳐 주면 멈춤", fails(lambda: llm.embed(["a", "b"])) is not None)
llm.EMBED_BATCH = 1
llm.EMBED_RETRY_WAITS = (0, 0)
replies.append((429, quota))
check("적재 때는 한도 초과면 다시 시도", len(llm.embed(["a"], document=True)) == 1)

section("실패한 뒤 다시 시도")
s = new_session(client)
sent("화장실 어디 있어요?", s)
for _ in range(3):
    replies.append((429, quota))
    _, done, _ = sent("호수무대", s)
check("여러 번 실패", done["failed"])
text, done, reqs = sent("호수무대", s)
dump = json.dumps(reqs, ensure_ascii=False)
check("되묻기 대답을 다시 보내도 원래 질문과 이어짐", not done["failed"] and "화장실 어디 있어요? 호수무대" in dump, dump[-300:])
check("실패 문구는 LLM 에 보내지 않음", chat.FALLBACK_TEXT not in dump)
shown = client.post("/api/session", json={"session_uuid": s}).get_json()["history"]
check("새로고침하면 다시 시도한 실패는 안 보임",
      [m["content"] for m in shown][-2:] == ["호수무대", "안녕하세요"] and len(shown) == 4 and not any(m["failed"] for m in shown), shown)
replies.append((429, quota))
sent("입장료 있어요?", s)
shown = client.post("/api/session", json={"session_uuid": s}).get_json()["history"]
check("마지막이 실패면 표시가 남음", shown[-1]["failed"] and len(shown) == 6, shown)
s = new_session(client)
cut = b"data: " + json.dumps({"choices": [{"delta": {"content": "[즉시답변] 입장료는"}}]}).encode() + b"\n\ndata: {broken\n\n"
replies += [(200, json.dumps({"data": [{"embedding": vector("a")}]}).encode()), (200, cut)]
text, done, _ = sent("입장료 있어요?", s)
check("도중에 끊겨도 failed", done["failed"] and text == "입장료는" + chat.CUT_OFF_TEXT, text)
_, _, reqs = sent("입장료 있어요?", s)
check("끊긴 답변은 LLM 에 보내지 않음", "끊겼어요" not in json.dumps(reqs, ensure_ascii=False))

section("API 키가 다른 서버로 나가지 않는지")
code = "import llm; print(repr(llm.EMBED_API_KEY))"


def embed_key(**env) -> str:
    """다른 환경변수로 llm 을 새로 불러왔을 때의 EMBED_API_KEY."""
    return subprocess.run([sys.executable, "-c", code], env={**os.environ, **env}, cwd=ROOT,
                          capture_output=True, text=True).stdout.strip()


check("임베딩 주소가 다르면 답변용 키를 쓰지 않음", embed_key(EMBED_BASE_URL="http://other.example/v1") == "''")
check("같은 주소면 같이 씀", embed_key() == "'test-key'")

server.shutdown()
finish()
