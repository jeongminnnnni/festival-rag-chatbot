"""규칙 분류(router.py) 확인. LLM·임베딩·DB 없이 돎.

    .venv/bin/python tests/test_router.py

키워드·패턴을 고친 뒤 돌려서 다른 질문이 틀어지지 않았는지 봄.
키워드를 보강할 때는 실제 로그·새 질문을 사례로 넣음 (검증 질문에 맞춰 고치지 않음).
확인하는 것:
    - 분류 (CASES): 안전 종류, 지식베이스 카테고리, 문의 유형 10종, 실시간 요청, 위치 질문 종류
    - 인식 키워드 (KEYWORD_CASES): 로그 keywords 칸에 남는 글자
    - 혼잡도 질문 (CONGESTION_CASES)
    - 키워드로 유형을 못 정했을 때 검색 결과로 정하기 (FALLBACK_CASES, router.type_from_search)
    - 알려진 한계 (KNOWN_MISSES): 실패로 세지 않고 결과만 보여 줌
분류 규칙은 router.py 머리 주석 [1]~[3].
"""
from common import check, finish, section

import router

# (질문, 안전 종류, 지식베이스 카테고리, 문의 유형, 실시간 요청, 위치 질문 종류)
# 카테고리·문의 유형이 None 이면 앱에서는 검색 결과로 정해짐 (chat._plan)
CASES = [
    # 안전: LLM 없이 고정 문구
    ("아이를 잃어버렸어요", "미아", "운영·안전", "미아", False, None),
    ("잃어버린 아이 찾아요", "미아", "운영·안전", "미아", False, None),
    ("애가 안 보여요 ㅠㅠ", "미아", "운영·안전", "미아", False, None),
    ("미아보호소 어디예요?", "미아", "운영·안전", "미아", False, None),
    ("사람이 쓰러졌어요", "응급", "운영·안전", "혼잡·안전", False, None),
    ("아이가 다쳤는데 의무실 어디예요?", "응급", "운영·안전", "혼잡·안전", False, None),
    ("저기 불났어요!!", "화재", "운영·안전", "혼잡·안전", False, None),
    ("불이 붙었어요", "화재", "운영·안전", "혼잡·안전", False, None),
    ("저쪽에서 싸움 났어요", "다툼", "운영·안전", "혼잡·안전", False, None),
    # 오탐을 줄이면서 놓치면 안 되는 것
    ("아이 무릎에서 피나요", "응급", "운영·안전", "혼잡·안전", False, None),
    ("코피가 나요", "응급", "운영·안전", "혼잡·안전", False, None),
    ("할머니가 쓰러지셨어요", "응급", "운영·안전", "혼잡·안전", False, None),
    ("사람이 넘어져서 못 일어나요", "응급", "운영·안전", "혼잡·안전", False, None),
    ("무대 뒤에서 연기나요", "화재", "운영·안전", "혼잡·안전", False, None),
    ("공연장에 연기가 나요", "화재", "운영·안전", "혼잡·안전", False, None),
    ("화재 신고요", "화재", "운영·안전", "혼잡·안전", False, None),
    ("아이가 없어졌어요", "미아", "운영·안전", "미아", False, None),
    ("우리 애 찾아주세요", "미아", "운영·안전", "미아", False, None),
    ("건물 앞 싸움 났어요", "다툼", "운영·안전", "혼잡·안전", False, None),
    ("아이가 없어 도와주세요", "미아", "운영·안전", "미아", False, None),          # 붙이면 "없어도"
    ("광장 애가 안 보여요", "미아", "운영·안전", "미아", False, None),             # 붙이면 "장애"
    ("정문 화재 났어요", "화재", "운영·안전", "혼잡·안전", False, None),           # 붙이면 "문화재"
    ("동문 화재예요", "화재", "운영·안전", "혼잡·안전", False, None),
    ("사람이 쓰러저 있어요", "응급", "운영·안전", "혼잡·안전", False, None),       # 오타
    ("건물 싸움해요", "다툼", "운영·안전", "혼잡·안전", False, None),
    ("옆 건물 싸움 났어요", "다툼", "운영·안전", "혼잡·안전", False, None),
    # 안전 키워드와 글자가 겹치지만 안전 상황이 아닌 것
    ("불이익 있나요?", None, None, None, False, None),
    ("불꽃놀이 언제 해요?", None, "프로그램·공연", "일정·프로그램", False, None),
    ("불꽃놀이 한대요?", None, "프로그램·공연", "일정·프로그램", False, None),
    ("아이스크림 파는 곳 찾아요", None, "부스·존", "푸드존·체험존", False, "프로그램"),
    ("아이랑 할 만한 체험 있어요?", None, "부스·존", "푸드존·체험존", False, None),
    ("커피나 음료 파는 곳 있어요?", None, "부스·존", "푸드존·체험존", False, "프로그램"),
    ("비 오면 공연 연기나 취소되나요?", None, "프로그램·공연", "일정·프로그램", False, None),
    ("우천 시 연기 나나요?", None, None, None, False, None),
    ("문화재 전시 있어요?", None, "부스·존", "푸드존·체험존", False, None),
    ("국가지정문화재 볼 수 있어요?", None, None, None, False, None),
    ("소원지 쓰러 왔어요", None, None, None, False, None),
    ("아이 찾아가는 체험 있어요?", None, "부스·존", "푸드존·체험존", False, "프로그램"),
    ("애 없어도 입장돼요?", None, None, None, False, None),
    ("닭싸움 대회 몇 시예요?", None, "프로그램·공연", "일정·프로그램", False, None),
    ("가위바위보 싸움 대회 언제 해요?", None, "프로그램·공연", "일정·프로그램", False, None),
    # 문의 유형 10종
    ("토요일 공연 몇 시예요?", None, "프로그램·공연", "일정·프로그램", False, None),
    ("입장료 있어요?", None, "행사기본정보", "일정·프로그램", False, None),
    ("축제 언제까지 해요?", None, "행사기본정보", "일정·프로그램", False, None),
    ("봄밤가요제 참가 신청 어떻게 해요?", None, "프로그램·공연", "줄서기·예약", False, None),
    ("체험 예약해야 돼요?", None, "부스·존", "줄서기·예약", False, None),
    ("딸기 체험 있어요?", None, "부스·존", "푸드존·체험존", False, None),
    ("셔틀버스 있나요?", None, "교통·주차", "교통·이동", False, None),
    ("와이파이 비밀번호 알려주세요", None, "편의시설", "편의시설", False, None),
    ("지갑을 잃어버렸어요", None, "편의시설", "분실물", False, None),
    ("휴대폰 두고 왔는데 어디서 찾아요?", None, None, "분실물", False, "길찾기"),
    ("화장실 휴지가 없어요", None, "편의시설", "고장·불편 신고", False, None),
    ("음악이 너무 시끄러워요", None, None, "고장·불편 신고", False, None),
    ("안녕하세요", None, None, None, False, None),
    # 실시간 요청
    ("주차장 지금 자리 있어요?", None, "교통·주차", "주차", True, None),
    ("체험 줄 길어요?", None, "부스·존", "줄서기·예약", True, None),
    ("시식 아직 남았어요?", None, "부스·존", "푸드존·체험존", True, None),
    ("지금 사람 많아요?", None, None, "혼잡·안전", True, None),
    ("지금 셔틀 기다리는 사람 많아요?", None, "교통·주차", "줄서기·예약", True, None),
    # 위치 질문: 길찾기·주차는 위치를 되묻고, 프로그램 장소는 되묻지 않음
    ("화장실 어디 있어요?", None, "편의시설", "편의시설", False, "길찾기"),
    ("본부 가는 길 알려주세요", None, None, "편의시설", False, "길찾기"),
    ("경기도에서 가는 길 알려주세요", None, None, "교통·이동", False, "길찾기"),
    ("주차장 어디예요?", None, "교통·주차", "주차", False, "주차"),
    ("차 어디에 대요?", None, "교통·주차", "주차", False, "주차"),
    ("호수삼거리 쪽에서 가요, 어디 대요?", None, "교통·주차", "주차", False, "주차"),   # '차' 없이 "어디 대요"
    ("그날 저녁 7시에 차 가져가도 돼요?", None, "교통·주차", "주차", False, None),
    ("차를 몰고 가려는데요", None, "교통·주차", "주차", False, None),
    ("꽃차 가져가도 돼요?", None, None, None, False, None),                            # 꽃차·유모차의 '차'는 주차가 아님
    ("어디 댈 데 있어요?", None, "교통·주차", "주차", False, "주차"),
    ("유모차 어디 대여해요?", None, "편의시설", "편의시설", False, "길찾기"),          # 유모차의 '차'·'대여'는 주차가 아님
    ("어디서 대기해요?", None, None, "줄서기·예약", True, "길찾기"),                  # '대기'도 주차가 아님
    ("체험 어디서 해요?", None, "부스·존", "푸드존·체험존", False, "프로그램"),
    # 프로그램·부스 이름은 키워드에 없음 → 앱이 검색 1위 청크의 카테고리로 정함 (부스·존 → 되묻지 않음)
    ("보물찾기 어디서 해요?", None, None, None, False, "길찾기"),
    ("보물찾기 몇 시에 해요?", None, None, None, False, None),        # '몇 시'는 무엇의 시간인지 모르니 유형을 정하지 않음
    # 축제 자체의 장소·기간
    ("봄꽃축제 어디서 해요?", None, "행사기본정보", "일정·프로그램", False, None),
    ("축제 어디서 해요?", None, "행사기본정보", "일정·프로그램", False, None),
    ("공연 어디서 봐요?", None, "프로그램·공연", "일정·프로그램", False, "프로그램"),
    ("녹차 파는 곳 어디예요?", None, "부스·존", "푸드존·체험존", False, "프로그램"),
]

# 알려진 한계: 지금 규칙으로는 틀림. 실패로 세지 않고 결과만 보여 줌
KNOWN_MISSES = [
    # 카테고리 키워드에 안 걸림 (앱에서는 검색 1위 청크의 카테고리로 정해짐)
    ("다치지 않게 조심할 점 있나요?", None, "운영·안전", "혼잡·안전", False, None),
]


# 로그에 남는 인식 키워드: 규칙에 걸린 글자 그대로
KEYWORD_CASES = [
    ("주차장 어디예요? 정문교차로(대형마트 앞) 쪽", ["주차"]),        # '교차로(대'가 걸리지 않아야 함 (주차 키워드로 잘못 잡혔던 사례)
    ("호수삼거리 쪽에서 가는데 차 어디 대요?", ["차어디대"]),
    ("차 댈 곳 있어요?", ["차댈"]),
    ("고마워요", []),                                                   # 규칙에 안 걸리면 빈 값
]


# 혼잡도 질문: 실시간 혼잡도 페이지가 있는 축제는 그 페이지로 연결함 (대기 시간·매진·주차 여유는 혼잡도가 아님)
CONGESTION_CASES = [
    ("지금 사람 많아요?", True),
    ("행사장 혼잡한가요?", True),
    ("무대 앞 많이 붐벼요?", True),
    ("주차장 지금 자리 있어요?", False),
    ("체험 줄 길어요?", False),
    ("시식 아직 남았어요?", False),
]


# 키워드로 유형을 못 정했을 때 검색 결과로 (질문, 검색 1위 카테고리, 질문과 낱말이 겹치는 근거가 있는지, 기대 유형)
FALLBACK_CASES = [
    ("보물찾기", "부스·존", True, "푸드존·체험존"),
    ("보물찾기 언제 해요?", "프로그램·공연", True, "일정·프로그램"),
    ("언제 하냐고", "편의시설", False, "일정·프로그램"),       # 근거가 없어도 시간을 물으면 일정
    ("몇 시에 열리나요", None, False, "일정·프로그램"),
    ("안녕하세요", "부스·존", False, "기타"),
    ("주식 추천해줘", None, False, "기타"),
]


def result(question: str) -> tuple:
    """router.route() 결과에서 CASES 와 비교할 값 5개 (안전, 카테고리, 문의 유형, 실시간, 위치)."""
    r = router.route(question)
    return r["safety"], r["category"], r["inquiry_type"], r["realtime_request"], r["location"]


section("분류")
for question, *expected in CASES:
    got = result(question)
    check(question, got == tuple(expected), f"결과 {got} / 기대 {tuple(expected)}")

section("인식 키워드")
for question, expected in KEYWORD_CASES:
    got = router.route(question)["keywords"]
    check(question, got == expected, f"결과 {got} / 기대 {expected}")

section("혼잡도 질문")
for question, expected in CONGESTION_CASES:
    got = router.route(question)["congestion"]
    check(question, got == expected, f"결과 {got} / 기대 {expected}")

section("유형을 검색 결과로 정하기")
for question, category, related, expected in FALLBACK_CASES:
    got = router.type_from_search(question, category, related)
    check(f"{question} ({category}, 근거 {'있음' if related else '없음'})", got == expected, f"결과 {got} / 기대 {expected}")

section("알려진 한계 (실패로 세지 않음)")
for question, *expected in KNOWN_MISSES:
    got = result(question)
    print(f"  {'이제 맞음' if got == tuple(expected) else '여전히 틀림'}  {question}  → 결과 {got}")

finish()
