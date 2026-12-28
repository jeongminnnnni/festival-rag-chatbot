"""방문객이 말한 '지금 있는 곳' 알아듣기(location.py) 확인. LLM·임베딩·DB·축제 데이터 없이 돎.

    .venv/bin/python tests/test_location.py

확인하는 것:
    - where_i_am: 질문 속 장소가 있는 곳인지, 찾는 곳인지
    - pick_routes: 찾는 곳을 있는 곳으로 잘못 보고 경로를 빼지 않는지
규칙은 location.py 머리 주석 [1]·[3].
"""
from common import check, finish, section

import location

FESTIVAL = {
    "location": {"landmarks": ["정문", "무대", "안내소", "본부", "벚꽃길", "주차장"], "default_origin": "정문"},
    "route_rows": [{"from": "정문", "to": "안내소 본부", "text": "정문에서 곧장 가요."},
                   {"from": "무대", "to": "안내소 본부", "text": "무대에서 남쪽으로 가요."}],
}

# (질문, 있는 곳). None = 있는 곳을 말하지 않음
WHERE_CASES = [
    # 있는 곳
    ("무대 앞인데 화장실 어디예요?", "무대앞"),
    ("본부에서 체험장 어떻게 가요?", "본부"),
    ("지금 안내소 근처에 있는데 화장실 어디에 있어요?", "안내소근처"),
    ("2주차장에 세웠는데 행사장 어떻게 가요?", "제2주차장"),
    # 찾는 곳
    ("무대 어디예요?", None),
    ("안내소 어디에 있어요?", None),
    ("본부가 어디에 있어요?", None),
    ("주차장은 어디에 있어요?", None),
    ("벚꽃길 어디에서 봐요?", None),
    ("안내소 어느 쪽에 있어요?", None),
]

# (질문, 현재 위치, 고른 행의 출발지 순서)
ROUTE_CASES = [
    ("안내소 어디에 있어요?", "정문", ["정문", "무대"]),
    ("안내소 어디에 있어요?", "무대", ["무대", "정문"]),
    ("무대 앞인데 안내소 어디에 있어요?", "정문", ["무대"]),
]

section("있는 곳 알아듣기")
for question, expected in WHERE_CASES:
    got = location.where_i_am(FESTIVAL, question)
    check(question, got == expected, f"결과 {got} / 기대 {expected}")

section("경로 고르기")
for question, current, expected in ROUTE_CASES:
    got = [r["from"] for r in location.pick_routes(FESTIVAL, question, current, parking=False)]
    check(f"{question} (현재 위치 {current})", got == expected, f"결과 {got} / 기대 {expected}")

finish()
