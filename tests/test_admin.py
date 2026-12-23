"""어드민(/admin, /api/admin/*) 확인: 로그인·보안, 설정 변경, 로그 조회·마스킹, 연락처 변경, FAQ 캐시.

    .venv/bin/python tests/test_admin.py

LLM 은 가짜(mock), 임베딩은 실제 → 임베딩 서버 연결과 적재가 필요함 (tests/common.py 머리 주석 [2]).
비밀번호는 실행할 때마다 무작위로 만들고 출력하지 않음 (.env 의 실제 비밀번호는 쓰지 않음).
확인하는 것 (section 순서):
    - 로그인: 인증 없음·틀린 아이디/비밀번호는 화면·API 모두 401, ADMIN_PASSWORD 를 안 정하면 503
    - 보안: Cache-Control no-store, X-Frame-Options DENY, /static 경로로 admin.html 우회 불가,
      JSON 이 아닌 설정 변경 요청은 400 (CSRF 차단)
    - 테스트 모드, 활성 축제 전환, 시연 기준일
    - 로그 조회: 필터(테스트 포함·실시간·아니요·처리 유형·세션), 더 보기(before_id), 집계, 전화번호 가림
    - 연락처 변경: 저장·입력 검증(400)·기본값으로 되돌리기, 방문객 화면·안전 답변에 반영, 축제별로 따로 저장
    - FAQ 캐시: 추가·수정·삭제가 재시작 없이 반영, 비슷한 질문 적중(cache_hit), '테스트만' FAQ, 질문 테스트, 입력 검증
보안 기준은 app.py 머리 주석 [6], 어드민 화면은 private/admin.html 머리 주석.
"""
import base64
import secrets

from common import ask, check, finish, new_session, section, start_app

PASSWORD = secrets.token_urlsafe(16)        # 이번 실행에만 쓰는 어드민 비밀번호
client = start_app(admin_password=PASSWORD)

import app
import db

db.set_festival_id("spring-fest")


def auth(user: str = "admin", password: str = PASSWORD) -> dict:
    """Basic Auth 헤더 (기본은 맞는 아이디·비밀번호)."""
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


OK = auth()


def logs(**query) -> dict:
    """/api/admin/logs 응답 JSON. query 는 필터 쿼리 문자열."""
    return client.get("/api/admin/logs", query_string=query, headers=OK).get_json()


section("로그인")
r = client.get("/admin")
check("인증 없으면 401 + 로그인 창", r.status_code == 401 and "Basic" in r.headers.get("WWW-Authenticate", ""))
check("틀린 비밀번호 401", client.get("/admin", headers=auth(password="wrong")).status_code == 401)
check("틀린 아이디 401", client.get("/admin", headers=auth(user="root")).status_code == 401)
check("한글 비밀번호도 오류 없이 401", client.get("/admin", headers=auth(password="비밀")).status_code == 401)
check("API 도 인증 없으면 401", client.get("/api/admin/logs").status_code == 401
      and client.post("/api/admin/test-mode", json={"on": True}).status_code == 401)
r = client.get("/admin", headers=OK)
check("맞으면 어드민 화면", r.status_code == 200 and r.content_type.startswith("text/html"))
check("브라우저에 저장하지 않음 (no-store)", r.headers.get("Cache-Control") == "no-store")
check("다른 사이트에 끼워 넣기 금지", r.headers.get("X-Frame-Options") == "DENY")
check("공개 경로로 우회 불가", client.get("/static/admin.html").status_code == 404
      and client.get("/static/../private/admin.html").status_code == 404)
app.ADMIN_PASSWORD = ""
check("비밀번호를 안 정하면 어드민은 503", client.get("/admin", headers=OK).status_code == 503)
app.ADMIN_PASSWORD = PASSWORD

section("대화 만들기")
s1 = new_session(client)
_, d1 = ask(client, s1, "토요일 공연 뭐 있어요?")
ask(client, s1, "주차장 지금 자리 있어요? 제 번호는 010-1234-5678")
_, d3 = ask(client, s1, "입장료 있어요?")
client.post("/api/feedback", json={"session_uuid": s1, "message_id": d1["message_id"], "resolved": True})
client.post("/api/feedback", json={"session_uuid": s1, "message_id": d3["message_id"], "resolved": False})
print("  일반 대화 3개 (실시간 1, 피드백 해결 1·아니요 1)")

section("테스트 모드")
status = client.post("/api/admin/test-mode", json={"on": True}, headers=OK).get_json()
s2 = new_session(client)
ask(client, s2, "아이를 잃어버렸어요")
check("켜면 새 대화는 테스트로 기록", status["test_mode"] is True and db.get_session(s2)["is_test"] == 1)
check("켜기 전 대화는 그대로", db.get_session(s1)["is_test"] == 0)
client.post("/api/admin/test-mode", json={"on": False}, headers=OK)

section("CSRF: JSON 이 아닌 요청은 설정을 못 바꾼다")
r = client.post("/api/admin/test-mode", data={"on": "true"}, headers=OK)
check("폼 전송 400, 테스트 모드 그대로", r.status_code == 400 and not db.is_test_mode())
r = client.post("/api/admin/festival", data="festival_id=harbor-fest", content_type="text/plain", headers=OK)
check("text/plain 400, 활성 축제 그대로", r.status_code == 400 and db.get_festival_id() == "spring-fest")

section("축제 전환")
check("없는 축제 400", client.post("/api/admin/festival", json={"festival_id": "nope"}, headers=OK).status_code == 400)
r = client.post("/api/admin/festival", json={"festival_id": "harbor-fest"}, headers=OK).get_json()
check("두 번째 축제로 전환", r["active_festival"] == "harbor-fest" and db.get_festival_id() == "harbor-fest")
client.post("/api/admin/festival", json={"festival_id": "spring-fest"}, headers=OK)

section("시연 기준일")
r = client.post("/api/admin/demo-date", json={"date": "2026-05-03"}, headers=OK)
check("날짜 적용", r.status_code == 200 and r.get_json()["demo_date"] == "2026-05-03")
check("형식이 틀리면 400", client.post("/api/admin/demo-date", json={"date": "5월 3일"}, headers=OK).status_code == 400)
check("폼 전송 400, 기준일 그대로",
      client.post("/api/admin/demo-date", data={"date": ""}, headers=OK).status_code == 400
      and db.get_demo_date() is not None)
r = client.post("/api/admin/demo-date", json={"date": None}, headers=OK)
check("해제", r.status_code == 200 and r.get_json()["demo_date"] is None)

section("로그 조회")
first = logs()
items = first["items"]
check("기본은 테스트 대화 제외", len(items) == 3, len(items))
check("테스트 포함", len(logs(include_test="1")["items"]) == 4)
check("실시간만", [i["realtime_request"] for i in logs(realtime_only="1")["items"]] == [1])
check("'아니요'만", [i["question"] for i in logs(unresolved_only="1")["items"]] == ["입장료 있어요?"])
check("처리 유형 현장조치만", [i["question"] for i in logs(handling_type="현장조치", include_test="1")["items"]]
      == ["아이를 잃어버렸어요"])
check("세션 하나만", {i["session_uuid"] for i in logs(session_uuid=s2, include_test="1")["items"]} == {s2})
more = logs(before_id=str(items[0]["id"]))
check("더 보기 (before_id)", len(more["items"]) == 2 and more["summary"] is None)
summary = first["summary"]
check("집계: 답변 3, 실시간 1, 해결 1, 아니요 1",
      (summary["answers"], summary["realtime"], summary["resolved"], summary["unresolved"]) == (3, 1, 1, 1),
      {k: v for k, v in summary.items() if k != "by_inquiry_type"})
masked = [i["question"] for i in items if i["realtime_request"]][0]
check("전화번호는 가려서 저장", "010-1234-5678" not in masked and "[전화번호]" in masked, masked)
check("로그 응답도 no-store", client.get("/api/admin/logs", headers=OK).headers.get("Cache-Control") == "no-store")

section("연락처 변경")
DEFAULT = app.FESTIVALS["spring-fest"]


def contacts(body):
    """연락처 변경 요청 (/api/admin/contacts)."""
    return client.post("/api/admin/contacts", json=body, headers=OK)


def screen_contacts() -> tuple:
    """방문객 화면이 받는 (안내팀 연락처, 비상 연락처 목록)."""
    f = client.post("/api/session", json={}).get_json()["festival"]
    return f["staff_contact"], f["emergency_contacts"]


c = client.get("/api/admin/status", headers=OK).get_json()["contacts"]
check("처음엔 json 기본값", c["is_default"] and c["staff_contact"] == DEFAULT["staff_contact"]
      and c["emergency_contacts"] == DEFAULT["emergency_contacts"], c)
new_contacts = {"staff_contact": {"label": "운영본부", "phone": "064-000-0000"},
                "emergency_contacts": [{"label": "응급", "phone": "119"}, {"label": "해양경찰", "phone": "122"}]}
r = contacts(new_contacts)
c = r.get_json().get("contacts", {})
check("저장 → 상태에 반영, 기본값 아님", r.status_code == 200 and not c["is_default"]
      and c["staff_contact"] == new_contacts["staff_contact"] and c["emergency_contacts"] == new_contacts["emergency_contacts"], c)
check("방문객 화면 설정에도 반영", screen_contacts() == (new_contacts["staff_contact"], new_contacts["emergency_contacts"]))
text, _ = ask(client, new_session(client), "아이를 잃어버렸어요")
check("안전 답변의 안내팀 번호도 바뀜", "운영본부(064-000-0000)" in text and DEFAULT["staff_phone"] not in text, text)
check("json 파일의 기본값은 그대로", DEFAULT["staff_contact"]["label"] == "안내팀")
check("번호에 글자가 있으면 400", contacts({"staff_contact": {"label": "안내팀", "phone": "010-abcd"},
                                            "emergency_contacts": []}).status_code == 400)
check("이름이 비면 400", contacts({"staff_contact": None,
                                   "emergency_contacts": [{"label": "", "phone": "119"}]}).status_code == 400)
check("비상 연락처 6개면 400", contacts({"staff_contact": None,
                                         "emergency_contacts": [{"label": "a", "phone": "119"}] * 6}).status_code == 400)
check("폼 전송 400", client.post("/api/admin/contacts", data={"reset": "true"}, headers=OK).status_code == 400)
check("틀린 요청 뒤에도 저장값 유지", screen_contacts()[0] == new_contacts["staff_contact"])
r = contacts({"staff_contact": None, "emergency_contacts": []})
check("안내팀 없음 저장 가능", r.status_code == 200 and screen_contacts() == (None, []))
text, _ = ask(client, new_session(client), "아이를 잃어버렸어요")
check("안내팀이 없으면 답변에 전화 안내 없음", "전화로는" not in text, text)
r = contacts({"reset": True})
check("기본값으로 되돌리기", r.status_code == 200 and r.get_json()["contacts"]["is_default"]
      and screen_contacts() == (DEFAULT["staff_contact"], DEFAULT["emergency_contacts"]))
db.set_festival_id("harbor-fest")
check("연락처는 축제별 (다른 축제는 영향 없음)", client.get("/api/admin/status", headers=OK).get_json()["contacts"]["is_default"])
db.set_festival_id("spring-fest")

section("FAQ 캐시 (어드민 등록 → 저장 즉시 반영)")
Q = "보물찾기 보물 몇 개까지 가져갈 수 있어요?"       # 등록한 질문과 조금 다른 말


def faq_api(method: str, path: str = "/api/admin/faq", body=None):
    """인증 헤더를 붙인 FAQ API 요청."""
    return client.open(path, method=method, json=body, headers=OK)


check("처음엔 비어 있음", faq_api("GET").get_json()["items"] == [])
r = faq_api("POST", body={"question": "보물찾기 보물 몇 개까지 가져가요?", "answer": "최대 2개까지 가져갈 수 있어요.",
                           "inquiry_type": "푸드존·체험존", "handling_type": "즉시답변", "linked_page": ""})
f1 = r.get_json()
check("추가 → 벡터는 빼고 돌려줌, 지금 임베딩 모델", r.status_code == 200 and f1.get("id") and "embedding" not in f1
      and f1["stale"] is False, f1)
text, done = ask(client, new_session(client), Q)
check("비슷한 질문에 LLM 없이 그 답 (cache_hit)", done["cache_hit"] is True and text == "최대 2개까지 가져갈 수 있어요."
      and done["inquiry_type"] == "푸드존·체험존" and done["handling_type"] == "즉시답변", (text, done["cache_hit"]))
check("근거 표시와 로그의 근거 id", done["sources"] == [{"title": "자주 묻는 질문", "pages": ""}]
      and logs()["items"][0]["source_doc_ids"] == f"spring-fest_faq-{f1['id']}", logs()["items"][0]["source_doc_ids"])
check("적중 횟수 집계", faq_api("GET").get_json()["items"][0]["hits"] == 1)
text, done = ask(client, new_session(client), "토요일 공연 뭐 있어요?")
check("다른 질문은 안 걸림", done["cache_hit"] is False)
best = faq_api("GET", "/api/admin/faq/test?q=보물 몇 개 가져가도 돼요?").get_json()["best"]
check("질문 테스트: 가장 가까운 FAQ 와 유사도", best["id"] == f"spring-fest_faq-{f1['id']}" and 0 < best["similarity"] <= 1, best)
r = faq_api("PUT", f"/api/admin/faq/{f1['id']}", body={**f1, "answer": "최대 3개까지 가져갈 수 있어요."})
check("수정 저장", r.status_code == 200 and r.get_json()["answer"].startswith("최대 3개"))
text, done = ask(client, new_session(client), Q)
check("고친 답이 바로 나감 (재시작 없음)", done["cache_hit"] is True and text.startswith("최대 3개"), text)
faq_api("PUT", f"/api/admin/faq/{f1['id']}", body={**f1, "test_only": True})
text, done = ask(client, new_session(client), Q)
check("'테스트만' FAQ 는 일반 대화에 안 걸림", done["cache_hit"] is False)
client.post("/api/admin/test-mode", json={"on": True}, headers=OK)
text, done = ask(client, new_session(client), Q)
client.post("/api/admin/test-mode", json={"on": False}, headers=OK)
check("테스트 대화에는 걸림", done["cache_hit"] is True)
check("질문이 비면 400", faq_api("POST", body={"question": "", "answer": "a"}).status_code == 400)
check("모르는 문의 유형 400", faq_api("POST", body={"question": "q", "answer": "a", "inquiry_type": "없는유형"}).status_code == 400)
check("처리 유형 틀리면 400", faq_api("POST", body={"question": "q", "answer": "a", "handling_type": "보류"}).status_code == 400)
check("연결 페이지가 주소가 아니면 400", faq_api("POST", body={"question": "q", "answer": "a", "linked_page": "www"}).status_code == 400)
check("폼 전송 400", client.post("/api/admin/faq", data={"question": "q", "answer": "a"}, headers=OK).status_code == 400)
check("없는 id 수정 404", faq_api("PUT", "/api/admin/faq/99999", body={"question": "q", "answer": "a"}).status_code == 404)
check("인증 없이 삭제 401", client.delete(f"/api/admin/faq/{f1['id']}").status_code == 401)
check("삭제", faq_api("DELETE", f"/api/admin/faq/{f1['id']}").status_code == 200 and faq_api("GET").get_json()["items"] == [])
text, done = ask(client, new_session(client), Q)
check("지우면 더 안 걸림", done["cache_hit"] is False)
check("없는 id 삭제 404", faq_api("DELETE", f"/api/admin/faq/{f1['id']}").status_code == 404)

finish()
