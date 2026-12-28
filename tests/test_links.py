"""답변 아래 연결 페이지(chat.py 머리 주석 [1-1]) 확인. LLM·임베딩은 가짜라 키가 필요 없음.

    .venv/bin/python tests/test_links.py

확인하는 것: 이 서버의 페이지로 가는 주소(/...)가 실제로 열리고 #id 가 있는지, 질문에 맞는 페이지가 붙는지.
"""
import os
import tempfile
from pathlib import Path

# ingest 를 불러오면 .env 를 읽으므로 그 전에 정해 둠 (늦으면 진짜 API 를 부름)
os.environ["EMBED_MODE"] = os.environ["LLM_MODE"] = "mock"

from common import ROOT, ask, check, finish, new_session, section, start_app

import ingest

_chroma = tempfile.TemporaryDirectory(prefix="chatbot-chroma-", ignore_cleanup_errors=True)
ingest.CHROMA_DIR = Path(_chroma.name)
chunks = {p.stem: ingest.build_chunks(p.stem) for p in (ROOT / "festivals").glob("*.json")}
for fid, items in chunks.items():
    ingest.load_kb(fid, items)
client = start_app()

import app
import db

section("주소가 열리는지")
for fid, festival in app.FESTIVALS.items():
    urls = set(festival["page_links"].values()) | {c["meta"]["page_url"] for c in chunks[fid]} - {""}
    for url in sorted(u for u in urls if u.startswith("/")):
        path, _, anchor = url.partition("#")
        r = client.get(path)
        check(url, r.status_code == 200 and (not anchor or f'id="{anchor}"' in r.get_data(as_text=True)), r.status_code)

section("질문에 맞는 페이지")
db.set_festival_id("spring-fest")
for question, anchor in [
    ("그날 저녁 7시에 차 가져가도 돼요?", "#parking"),      # 보물찾기("가져갈 수 있는 보물")로 가던 사례
    ("셔틀버스 있나요?", "#parking"),
    ("보물찾기 현장 접수는 언제부터예요?", "#treasure"),    # 가짜 임베딩에서도 1위가 분명한 질문
    ("유모차 빌릴 수 있어요?", "#facility"),
    ("토요일 공연 뭐 있어요?", "#program"),
    ("주식 추천해줘", ".html"),                             # 축제와 관계없으면 축제 메인
    ("안녕하세요", ".html"),
]:
    _, done = ask(client, new_session(client), question)
    check(question, (done["linked_page"] or "").endswith(anchor), done["linked_page"])
_, done = ask(client, new_session(client), "아이를 잃어버렸어요")
check("안전 답변에는 링크 없음", done["linked_page"] is None)

finish()
