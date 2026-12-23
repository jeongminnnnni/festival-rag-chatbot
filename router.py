"""질문을 LLM 없이 규칙으로 분류함: 안전 라우터, 지식베이스 카테고리, 문의 유형, 실시간 정보 요청, 위치 질문.

키워드는 정규식이고, 띄어쓰기를 지우고 소문자로 바꾼 질문과 비교함 ("불이 났어요"와 "불이났어요"를 같게 보려고).
그래서 키워드도 띄어쓰기 없이 적음. 대부분은 글자 그대로임.
키워드 목록은 모든 축제가 같이 씀. 새 축제를 넣어도 이 파일은 고치지 않음.

    python router.py "아이를 잃어버렸어요"     분류 결과 출력 (안전에 걸리면 고정 답변도)

[1] 안전 라우터
    - 미아·응급·화재·다툼 키워드(SAFETY_PATTERNS)면 LLM 없이 고정 문구(SAFETY_REPLIES)로 답함
      (handling_type=현장조치, category=운영·안전, 연결 페이지 없음)
    - 종류 순서대로 검사해 처음 걸린 것을 씀. 걸리면 나머지 분류는 쓰지 않음
    - 문구의 {help_desk} 는 축제 설정 help_desk 로 바꾸고, 끝에 안내팀 번호(축제 설정 staff_contact 로 만든
      staff_phone)를 덧붙임
    - 문의 유형: 미아 → 미아, 응급·화재·다툼 → 혼잡·안전 (SAFETY_TYPES)
    - 긴급 상황에서 LLM 지연·오답 위험을 없애려고 규칙으로 처리함. 임베딩·LLM 서버가 멈춰도 동작함

[2] 문의 유형 분류 규칙
    질문 하나를 두 가지로 따로 분류함 (목적이 다름).
        분류                       로그 칸         쓰는 곳
        지식베이스 카테고리 6종    category        검색·연결 페이지·위치 질문 판단
        문의 유형 10종             inquiry_type    로그·KPI(유형 분류 정확도). 수행계획서의 문의·민원 유형 체계
    예) "지갑을 잃어버렸어요" → 문의 유형 분실물 / 카테고리 편의시설
[2-1] 지식베이스 카테고리 (CATEGORY_PATTERNS)
    - 행사기본정보, 프로그램·공연, 부스·존, 편의시설, 교통·주차, 운영·안전
    - 여러 개가 걸리면 표에서 위에 있는 것
    - 안 걸리면 None → chat.py 가 검색 1위 청크의 카테고리를 씀 (1위 동점이면 행사기본정보가 아닌 쪽)
[2-2] 문의 유형 (INQUIRY_TYPES, INQUIRY_TYPE_PATTERNS)
    - 일정·프로그램, 줄서기·예약, 푸드존·체험존, 주차, 교통·이동, 편의시설, 미아, 분실물, 고장·불편 신고, 혼잡·안전.
      축제와 관계없는 질문·인사는 기타(OTHER_TYPE)
    - 여러 개가 걸리면 표에서 위에 있는 것 ("화장실 휴지가 없어요" → 고장·불편 신고, "체험 줄 길어요?" → 줄서기·예약)
    - 미아는 안전 라우터가 정함
    - 키워드로 못 정하면 type_from_search: 질문과 낱말이 겹치는(BM25 순위가 있는) 근거가 2개 이상이면 검색 1위
      카테고리의 기본 유형(CATEGORY_TYPES), 아니면 축제와 관계없는 질문("안녕하세요", "주식 추천해줘")으로 보고 기타.
      단 "언제 해요?"처럼 시간을 물으면 일정·프로그램
    - 기간·장소·입장료 같은 기본 정보 문의는 일정·프로그램으로 셈
[2-3] 위치 질문 종류 (location_intent)
    - 주차: 위치 질문 + 주차 키워드. 주차 되묻기(축제 설정 ask_parking)를 한 번 물음
    - 프로그램: 카테고리가 프로그램·공연, 부스·존. 모두 행사장 안이라 되묻지 않고 기획안의 장소로 답함
    - 길찾기: 그 밖의 위치 질문. 현재 위치를 모르면 "지금 어디 계세요?"를 한 번 물음
    - 행사기본정보("축제 어디서 해요?")는 위치 질문이 아님 (None)
    - 키워드로 카테고리가 안 정해지면 chat.py 가 검색 1위 카테고리로 다시 정함. 되묻기·경로 안내는 location.py
[2-4] 키워드 고칠 때
    - 어느 축제에나 통하는 낱말만 넣음 (화장실·주차·예약·체험·공연 등). 프로그램·부스 이름(예: 보물찾기 체험,
      기념품 만들기)은 넣지 않음. 그 이름이 어느 카테고리인지는 그 축제 지식베이스 검색이 정함
    - "언제·몇 시" 같은 의문사는 넣지 않음. 무엇의 시간인지가 유형을 정함
      ("보물찾기 몇 시에 해요?"는 검색 결과로 푸드존·체험존)
    - 짧은 키워드는 비슷한 말이 잘못 걸리지 않는지 확인 ("불이" → 불이익, "놀이" → 불꽃놀이)
    - 카테고리 표와 문의 유형 표는 목적이 달라 따로 있음. 새 키워드는 두 표를 모두 확인
    - 고친 뒤 tests/test_router.py 를 돌림

[3] 실시간·혼잡도 질문
    - 대기 시간·혼잡도·주차 여유·매진 여부 같은 실시간 정보(REALTIME_PATTERNS)는 답할 수 없음
      - 로그에 realtime_request=1 (향후 실시간 연계 수요 근거)
      - FAQ 캐시는 건너뜀 (고정 답변이 맞지 않음)
      - 프롬프트에 "실시간 정보는 아직 제공하지 않아요"를 먼저 밝히라는 지시를 넣음 (rag.REALTIME_PROMPT)
    - 혼잡도 질문(CONGESTION_PATTERNS: 혼잡·붐비·사람 많아요 등. 대기 시간·매진은 제외)은 축제 설정
      page_links["혼잡도"](실시간 혼잡도 페이지)가 있으면 그 페이지로 연결하고 거기서 보라고 안내함
      (rag.CONGESTION_PROMPT. 처리 유형은 페이지연결로 쓰라고 지시)
    - 단 질문 키워드로 카테고리가 교통·주차로 정해지면("주차장 붐벼요?", "셔틀 사람 많아요?") 혼잡도 페이지 대신
      교통·주차 페이지로 연결하고 실시간 미제공 안내를 함
    - 연결 페이지 순서: chat.py 머리 주석 [1-1]
"""
import re
import sys

# ---------- 안전 라우터: 걸리면 LLM 없이 고정 문구로 답함 (handling_type=현장조치) ----------

# 순서대로 검사해 처음 걸린 것을 씀
# "불이"처럼 짧게 쓰면 "불이익"도 걸리므로 구체적으로 적음 ("불이?났" = 불났·불이났)
SAFETY_PATTERNS = {
    "미아": [r"미아",
             r"(아이|애기|아기|아들|딸|자녀|애)(를|을|가|이)?(잃|없어|안보|못찾|찾|사라)",
             r"잃어버린(아이|애기|아기|아들|딸|애)"],
    "응급": [r"다쳤", r"다쳐", r"다친사람", r"쓰러", r"피가?나", r"의식이?없", r"숨을?(안|못)쉬",
             r"구급차", r"응급"],
    "화재": [r"불이?났", r"불이?나요", r"불이야", r"불이?붙", r"화재", r"연기가?나", r"타는냄새"],
    "다툼": [r"싸움", r"싸워", r"싸우", r"싸웠", r"폭행", r"때려", r"때렸", r"행패", r"난동", r"흉기"],
}

# {help_desk} 에는 축제 설정의 안내처가 들어감 (예: 가까운 안전요원이나 행사장 본부)
SAFETY_REPLIES = {
    "미아": "아이를 찾고 계시다면 지금 바로 {help_desk}에 알려주세요. "
            "아이의 이름, 옷 색깔, 키를 함께 말씀해 주시면 더 빨리 찾을 수 있어요. 경찰 신고는 112예요.",
    "응급": "다치거나 쓰러진 분이 있다면 지금 바로 {help_desk}에 알려주세요. "
            "위급하면 먼저 119에 전화해 주세요.",
    "화재": "불이나 연기를 보셨다면 그 자리에서 벗어나 119에 신고하고 {help_desk}에 알려주세요.",
    "다툼": "다툼이나 위험한 상황이라면 가까이 가지 마시고 {help_desk}에 알려주세요. "
            "위급하면 112에 신고해 주세요.",
}
DEFAULT_HELP_DESK = "가까운 안전요원이나 행사장 본부(종합상황실)"


def check_safety(text: str) -> tuple[str | None, list[str]]:
    """안전 라우터 검사.

    Args:
        text: 질문
    Returns:
        미아·응급·화재·다툼이면 (종류, 걸린 키워드), 아니면 (None, [])
    """
    compact = _compact(text)
    for kind, patterns in SAFETY_PATTERNS.items():
        hits = _hits(patterns, compact)
        if hits:
            return kind, hits
    return None, []


def safety_reply(kind: str, help_desk: str = DEFAULT_HELP_DESK, staff_phone: str = "") -> str:
    """안전 라우터 고정 문구.

    Args:
        kind: 안전 종류 (SAFETY_PATTERNS 의 키)
        help_desk: 안내처 (축제 설정 help_desk)
        staff_phone: 안내팀 번호 글 (예: "안내팀(02-0000-0000)"). 있으면 전화 안내를 덧붙임
    Returns:
        방문객에게 보낼 답변 글
    """
    reply = SAFETY_REPLIES[kind].format(help_desk=help_desk)
    return f"{reply} 전화로는 {staff_phone}에 알려주세요." if staff_phone else reply


# ---------- 지식베이스 카테고리 (검색·연결 페이지·위치 판단용 6개) ----------

# "차 어디에 대요"처럼 '차'와 '대다' 사이에 다른 말이 끼는 경우까지 잡음
# 사이에는 한글만 오게 하고 교차로·유모차의 차는 뺌 ("○○교차로 대정농협"을 띄어쓰기 없이 보면 "차로대"가 걸림)
PARKING_PATTERNS = [r"주차", r"차량", r"(?<!교)(?<!유모)차[가-힣]{0,4}(대|댈|세우|세워|세울)",   # 교차로·유모차의 차는 빼고
                    # '차' 없이 "어디 대요?", "댈 데 있어요?" ('대여·대피·대기'는 걸리지 않게 낱말을 정해 둠)
                    r"(?<!차)어디에?(댈|대요|대면|대야|세우|세워|세울)", r"(?<!차)댈(데|곳|만한)"]

# 축제 자체가 어디서 하는지. "축제·행사"가 있어야 함 ("보물찾기 어디서 해요?"는 프로그램 장소를 묻는 것)
FESTIVAL_WHERE = r"(축제|행사)(는|가)?어디서"

# 여러 개가 걸리면 위에 있는 것을 씀. "언제·몇 시" 같은 의문사는 카테고리를 가르지 못해 넣지 않음
# 아무것도 안 걸리면 None → 호출부가 검색 1위 청크의 category 를 씀
# 어느 축제에나 통하는 낱말만 넣음 (머리 주석 [2-4])
CATEGORY_PATTERNS = {
    "교통·주차": PARKING_PATTERNS + ["셔틀", "버스", "택시", "교통", "통제", "내비", "네비", "운전", "열차"],
    "편의시설": ["화장실", "분실", "잃어버", "잃었", "의무실", "약국", "흡연", "담배", "수유", "휠체어",
               "유모차", "안내소", "와이파이", "충전", "쓰레기", "보관함", "편의점", "atm", "현금"],
    "부스·존": ["체험", "부스", "낚시", "시식", "포토존", "먹거리", "장터", "특산물",
              "향토음식", "음식", "먹을", "사먹", "파는", "판매", "전시", "만들기",
              "놀이존", "놀이터", "놀이기구", "놀이시설"],      # '놀이'만 쓰면 '불꽃놀이'가 걸림
    "프로그램·공연": ["공연", "무대", "가요제", "개막", "폐막", "불꽃", "시간표", "프로그램", "초청", "가수",
                 "길놀이", "노래자랑", "대회", "공모전"],
    "운영·안전": ["안전", "요원", "종합상황실", "운영본부", "연락처", "전화번호", "신고"],
    "행사기본정보": ["기간", "며칠", "언제까지", "입장료", "요금", "무료", "홈페이지", "주최", "주관",
                "축제장소", FESTIVAL_WHERE, "테마"],
}


def classify_category(text: str) -> tuple[str | None, list[str]]:
    """지식베이스 카테고리 키워드 분류.

    Args:
        text: 질문
    Returns:
        (카테고리, 걸린 키워드). 안 걸리면 (None, [])
    """
    return _first_match(CATEGORY_PATTERNS, _compact(text))


# ---------- 문의 유형 (로그·KPI 용 10종) ----------

INQUIRY_TYPES = ["일정·프로그램", "줄서기·예약", "푸드존·체험존", "주차", "교통·이동",
                 "편의시설", "미아", "분실물", "고장·불편 신고", "혼잡·안전"]
OTHER_TYPE = "기타"         # 축제와 관계없는 질문, 인사

# 안전 라우터 종류 → 문의 유형
SAFETY_TYPES = {"미아": "미아", "응급": "혼잡·안전", "화재": "혼잡·안전", "다툼": "혼잡·안전"}

# 키워드로 유형을 못 정했을 때 지식베이스 카테고리(검색 1위 청크)로 정하는 기본 유형
# 기간·장소·입장료 같은 기본 정보 문의는 일정·프로그램으로 셈
CATEGORY_TYPES = {"행사기본정보": "일정·프로그램", "프로그램·공연": "일정·프로그램", "부스·존": "푸드존·체험존",
                  "편의시설": "편의시설", "교통·주차": "교통·이동", "운영·안전": "혼잡·안전"}

# 위에 있는 것이 먼저 ("화장실 휴지가 없어요" → 편의시설이 아니라 고장·불편 신고,
# "체험 줄 길어요?" → 푸드존·체험존이 아니라 줄서기·예약). 미아는 안전 라우터가 정함
# 카테고리처럼 어느 축제에나 통하는 낱말만 넣음 (안 걸리면 검색 1위 청크의 카테고리로 정함)
# "언제·몇 시"도 넣지 않음: "보물찾기 몇 시에 해요?"는 체험, "공연 몇 시예요?"는 공연을 묻는 것이라 무엇의 시간인지가 유형을 정함
INQUIRY_TYPE_PATTERNS = {
    "분실물": ["분실", "잃어버", "잃었", "두고왔", "놓고왔", "놓고내", "흘렸", "습득"],
    "고장·불편 신고": ["고장", "망가", "부서졌", "깨졌", r"휴지가?없", "더러", "지저분", "악취", r"냄새가?나",
                  "시끄러", "막혔", "넘쳐", "안나와", "안켜", r"작동이?안", r"불편(해|하|합|했)", "민원",
                  "항의", "불친절"],
    "주차": PARKING_PATTERNS + ["만차"],
    "줄서기·예약": ["예약", "줄서", r"줄이?길", r"줄이?얼마", "대기", "기다려", "기다리", "웨이팅", "번호표",
                "선착순", "접수", "신청", "사전등록"],
    "혼잡·안전": ["혼잡", "붐비", "붐벼", r"사람이?많", "복잡해", "안전", "위험", "요원", "상황실", "다치",
              "조심", "미끄러"],
    "편의시설": ["화장실", "의무실", "약국", "흡연", "담배", "수유", "휠체어", "유모차", "안내소", "본부",
             "와이파이", "충전", "쓰레기", "보관함", "편의점", "atm", "현금", "쉼터", "그늘"],
    "푸드존·체험존": ["체험", "부스", "낚시", "시식", "포토존", "먹거리", "장터", "특산물",
                "향토음식", "음식", "먹을", "사먹", "파는", "판매", "전시", "만들기", "푸드", "식당",
                "놀이존", "놀이터", "놀이기구", "놀이시설"],      # '놀이'만 쓰면 '불꽃놀이'가 걸림
    "교통·이동": ["셔틀", "버스", "택시", "교통", "통제", "내비", "네비", "운전", "열차", "지하철", "기차",
              "ktx", "전동카트", "오는길", "가는길", "오시는길", "찾아가"],
    "일정·프로그램": ["공연", "무대", "가요제", "개막", "폐막", "불꽃", "시간표", "프로그램", "초청", "가수",
                "길놀이", "노래자랑", "대회", "공모전", "일정",
                "기간", "며칠", "언제까지", "입장료", "요금", "무료", "홈페이지", "주최", "주관",
                "축제장소", FESTIVAL_WHERE, "테마"],
}


# 시간을 묻는 말. 유형을 가르지는 못하고, 근거도 키워드도 없을 때만 일정·프로그램으로 셈 ("언제 하냐고")
TIME_PATTERNS = ["언제", "몇시"]


def classify_type(text: str) -> tuple[str | None, list[str]]:
    """문의 유형 키워드 분류.

    Args:
        text: 질문
    Returns:
        (문의 유형, 걸린 키워드). 안 걸리면 (None, []) → 호출부가 type_from_search 로 정함
    """
    return _first_match(INQUIRY_TYPE_PATTERNS, _compact(text))


def type_from_search(text: str, category: str | None, related: bool) -> str:
    """키워드로 문의 유형을 못 정했을 때 검색 결과로 정함.

    Args:
        text: 질문
        category: 지식베이스 카테고리 (검색 1위 청크)
        related: 질문과 낱말이 겹치는 근거가 있는지 (호출부가 검색 결과로 판단)
    Returns:
        근거가 있으면 그 카테고리의 기본 유형(CATEGORY_TYPES), 없으면 시간을 묻는 질문은 일정·프로그램, 그 밖에는 기타
    """
    if related:
        return CATEGORY_TYPES.get(category, OTHER_TYPE)
    return "일정·프로그램" if _hits(TIME_PATTERNS, _compact(text)) else OTHER_TYPE


# ---------- 실시간 정보 요청: 답할 수 없음을 밝히고 로그에 realtime_request=1 ----------

REALTIME_PATTERNS = ["실시간", "대기", "기다려", "얼마나기다", "웨이팅", "줄이?길", "혼잡", "붐비", "붐벼",
                     "사람이?많", "복잡해", "북적", "만차", "빈자리", "자리있", "자리남", "여유",
                     "매진", "품절", "남았", "남아있"]

# 실시간 요청 중에서도 '붐비는지'를 묻는 혼잡도 질문. 대기 시간·매진은 들지 않음
# 실시간 혼잡도 페이지(page_links["혼잡도"])가 있는 축제는 그 페이지로 연결함 (머리 주석 [3])
CONGESTION_PATTERNS = ["혼잡", "붐비", "붐벼", r"사람이?많", "복잡해", "북적"]


def check_realtime(text: str) -> list[str]:
    """대기 시간·혼잡도·주차 여유·매진 여부 같은 실시간 정보를 묻는지.

    Args:
        text: 질문
    Returns:
        걸린 키워드 목록 (안 걸리면 빈 목록)
    """
    return _hits(REALTIME_PATTERNS, _compact(text))


def check_congestion(text: str) -> bool:
    """행사장·장소가 붐비는지(혼잡도)를 묻는지."""
    return bool(_hits(CONGESTION_PATTERNS, _compact(text)))


# ---------- 위치 질문인지·종류 (되묻기·경로 안내 등 응대는 location.py) ----------

WHERE_PATTERNS = ["어디", "어떻게가", "가는길", "오는길", "찾아가", "가까운", "근처", "위치", "곳"]


def location_intent(text: str, category: str | None) -> str | None:
    """위치 질문의 종류 (머리 주석 [2-3]).

    Args:
        text: 질문
        category: 지식베이스 카테고리 (classify_category 결과, 없으면 검색 1위 청크의 카테고리)
    Returns:
        "주차" (주차 되묻기), "프로그램" (되묻지 않고 행사장 장소로 답함), "길찾기" (현재 위치를 모르면 되묻기).
        위치 질문이 아니거나 축제 장소 자체를 묻는 질문("축제 어디서 해요?")이면 None
    """
    compact = _compact(text)
    if not _hits(WHERE_PATTERNS, compact) or category == "행사기본정보":
        return None
    if _hits(PARKING_PATTERNS, compact):
        return "주차"
    if category in ("프로그램·공연", "부스·존"):
        return "프로그램"
    return "길찾기"


# ---------- 한 번에 ----------

def route(text: str) -> dict:
    """질문 하나의 규칙 분류 결과.

    안전에 걸리면 나머지 분류는 하지 않음 (호출부가 고정 문구로 답함).

    Args:
        text: 질문
    Returns:
        dict. 주요 키
            safety            안전 종류 (미아·응급·화재·다툼) 또는 None
            category          지식베이스 카테고리. None 이면 호출부가 검색 결과로 정함
            inquiry_type      문의 유형. None 이면 호출부가 type_from_search 로 정함
            keywords          걸린 키워드 (로그용, 순서 유지·중복 제거)
            realtime_request  실시간 정보 요청인지
            congestion        혼잡도 질문인지
            location          위치 질문 종류 (location_intent)
    """
    safety, safety_hits = check_safety(text)
    if safety:
        return {"safety": safety, "category": "운영·안전", "inquiry_type": SAFETY_TYPES[safety],
                "keywords": safety_hits, "realtime_request": False, "congestion": False, "location": None}
    category, category_hits = classify_category(text)
    inquiry_type, type_hits = classify_type(text)
    realtime_hits = check_realtime(text)
    return {
        "safety": None,
        "category": category,
        "inquiry_type": inquiry_type,
        "keywords": list(dict.fromkeys(category_hits + type_hits + realtime_hits)),     # 순서 유지, 중복 제거
        "realtime_request": bool(realtime_hits),
        "congestion": check_congestion(text),
        "location": location_intent(text, category),
    }


def _compact(text: str) -> str:
    """띄어쓰기를 모두 지우고 소문자로 (키워드 비교용)."""
    return re.sub(r"\s+", "", text).lower()


def _first_match(table: dict[str, list[str]], compact: str) -> tuple[str | None, list[str]]:
    """표에서 위에서부터 처음 걸린 (이름, 걸린 키워드). 없으면 (None, [])."""
    for name, patterns in table.items():
        hits = _hits(patterns, compact)
        if hits:
            return name, hits
    return None, []


def _hits(patterns: list[str], compact: str) -> list[str]:
    """패턴마다 처음 걸린 글자 (키워드 로그용)."""
    return [m.group() for p in patterns if (m := re.search(p, compact))]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('사용법: python router.py "질문"')
    result = route(sys.argv[1])
    print(result)
    if result["safety"]:
        print("고정 답변:", safety_reply(result["safety"]))
