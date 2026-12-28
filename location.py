"""위치 응대: 위치 되묻기, 사용자가 말한 위치 알아듣기, 경로 행 고르기, 프롬프트에 넣을 위치 규칙.

챗봇은 GPS 를 받지 않음. 방문객이 말한 기준점(무대, 본부, 입구 등)으로 위치를 판단함.
축제마다 다른 내용은 코드가 아니라 설정에 두고, 이 파일에는 축제와 무관한 규칙만 둠.
    festivals/{id}.json 의 location   되묻기 문구·칩(1단계 대답 판정 포함), 기준점(landmarks),
                                      경로 표 읽는 법(default_origin, route_anywhere, route_ignore_words).
                                      키 설명은 app.py 머리 주석 [7]
    festivals/{id}_location.md        LLM 에 보낼 위치 규칙과 경로 표 ([2]·[3])
이 파일은 DB 를 모름. 위치 저장(sessions.current_location)은 chat.py 가 함.

[1] 위치 응대 흐름 (chat.py 가 부르는 순서)
    1. 위치 질문인지·종류(길찾기/주차/프로그램)는 router.location_intent 가 정함 (router.py 머리 주석 [2-3])
       - 프로그램 장소 질문("보물찾기 어디예요?")은 되묻지 않고 지식베이스의 장소로 바로 답함
    2. 직전 답변이 되묻기였는지, 이번 입력이 그 대답인지: asked_back, second_ask, answers_ask, mentions_landmark
       - 대답으로 보는 것: 되묻기 칩을 눌렀거나, 기준점(location.landmarks)을 말했거나, "모르겠어요/몰라요"
       - 대답이면 원래 질문과 합쳐 분류·검색하고 LLM 에도 합친 질문을 보냄. 대답이 아니면 새 질문으로 봄
       - 기준점을 말했으면 sessions.current_location 에 저장 (앞 40자). 위치가 아닌 대답
         (주차 칩 "교통약자·어르신 동행" 등)은 저장하지 않음
    3. 질문에 지금 있는 곳이 들어 있는지: where_i_am
       - 있으면 되묻지 않고 그곳을 현재 위치로 저장. 이미 아는 위치가 있어도 새로 말한 곳으로 바꿈
         ("무대 앞인데 화장실 어디예요?" → 무대앞, "2주차장에 세웠는데 행사장 어떻게 가요?" → 제2주차장)
       - 기준점 바로 뒤에 '앞인데·근처에 있는데·에서·에 댔는데' 같은 말이 붙은 경우만 봄
         ("무대 어디예요?"의 무대는 가려는 곳)
    4. 길찾기·주차 질문인데 위치를 모르면 LLM 없이 한 번만 되물음: first_ask
       - 되물은 뒤에는 대답을 못 들어도 UNKNOWN("모름")을 저장해 같은 세션에서 다시 묻지 않음
       - 한 단계(ask_first 가 없는 축제): 주차 질문은 ask_parking(예: 동행·목적), 길찾기는 ask_where
       - 두 단계(ask_first 가 있는 축제): "지금 차로 오시는 중이에요, 행사장 근처에 계세요?" →
         차로 오는 중이면 ask_parking(오는 방향 칩), 행사장 근처면 ask_where(기준점 칩).
         1단계 대답에 장소가 있으면("본부 앞이에요") 2단계는 건너뜀. 1단계 대답 판정은 first_choices 의 정규식
    5. 프롬프트에 위치 규칙 + 이번 질문에 맞는 경로 행: prompt_part (rag.build_messages 가 부름)
       - 길찾기·주차 질문: location.md 의 [공통] + 질문 종류 섹션 + 고른 경로 행 (LOCATION_PROMPT)
       - 위치를 묻지 않는 교통·주차 질문(셔틀 시간, 주차 대수): [주차] 섹션 + 고른 경로 행 (PARKING_PROMPT)
       - 위치를 모르면 축제별 기본 안내를 따름 (location.md 의 [공통]. 예: 정문 교차로 기준 경로 문장,
         구역별 전체 목록)
    - 거리·도보 시간은 말하지 않음 (rag.py 머리 주석 [2] 규칙 5)

[2] 위치 규칙 파일 형식 (festivals/{id}_location.md)
    - 섹션 제목은 '## [태그] 제목'. 태그로 LLM 에 보낼 때를 정함 (프롬프트 길이를 줄이려고)
        태그       LLM 에 보내는 때
        [공통]     길찾기·주차 질문마다
        [길찾기]   길찾기 질문에만 (예: 위치 기준점 표)
        [주차]     주차 질문에만 (예: 오는 방향별 주차장). 위치를 묻지 않는 교통·주차 질문에는 이 섹션만 보냄
        [참고]     보내지 않음 (사람이 읽는 설명. 되묻기 흐름처럼 코드가 처리하는 내용)
    - HTML 주석은 보내지 않음. TAGS 밖의 태그를 쓰면 서버가 시작하지 않음 (load_rules)
    - 위치를 모를 때 무엇을 기준으로 안내할지, 위치가 없는 시설을 어디로 보낼지는 축제마다 달라서 코드가 아니라
      [공통] 섹션에 씀 (예: "정문 교차로 기준 경로 문장", "구역별 전체 목록 + 가까운 진행요원")
    - 되묻기 문구·칩·기준점 낱말은 이 파일이 아니라 festivals/{id}.json 의 location
    - 고친 뒤에는 서버를 재시작해야 반영됨 (시작할 때 읽음)
          (근거는 그 파일 머리 주석과 [참고] 6장 대응표)

[3] 경로 표
    - 머리글이 '| 출발 | 목적지 | 경로 문장 |' 인 표(선택)는 섹션 글에서 떼어 festival["route_rows"] 로 두고,
      질문마다 맞는 행만 최대 ROUTE_ROWS(3)개 보냄
    - 통째로 보내면 프롬프트 상한(rag.PROMPT_MAX_CHARS)을 넘고, 맞지 않는 경로를 섞어 쓰는 원인이 됨
    - 고르는 순서 (pick_routes)
        1. 목적지 칸의 장소가 질문에 나온 행. 출발 칸까지 질문·현재 위치에 맞으면 앞으로.
           사용자가 '있는 곳'으로 말한 장소("본부 앞인데", "행사장에서", "3주차장에 댔는데")는 목적지로 보지 않음.
           질문에서 있는 곳을 말했으면 그곳에서 출발하는 행과, 출발 칸이 route_anywhere(예: 행사장 안)로
           시작하는 행만 보냄 ("2주차장에 세웠는데 행사장 어떻게 가요?"에 정문 교차로에서 가는 길을 주지 않으려고)
        2. 목적지가 질문에 없고 주차 질문이면 출발 칸이 질문·현재 위치에 맞는 행 ("호수삼거리 쪽인데 어디 대요?")
        3. 그래도 없으면 표 대신 "맞는 경로 문장 없음"을 알림 → LLM 은 목적지와 가까운 기준점만 말함
    - 칸은 띄어쓰기·가운뎃점·괄호·쉼표·빗금·별표로 나눠 2글자 이상 장소 낱말로 맞춤 (route_ignore_words 는 뺌).
      목적지 칸에는 방문객이 쓰는 말을 넣음 (예: 정문 교차로·버스 정류장(귀가·버스 타는 곳))
    - "3주차장·3번 주차장"은 "제3주차장"으로, "축제장"은 "행사장"으로 맞춤. 위치를 모르면 default_origin 을 출발지로 봄
    - LLM 은 경로 문장과 [근거] 에 있는 동선만 씀. 주차장에서 행사장으로 걸어가는 길처럼 경로 문장이 없는 길은
      지어내기 쉬우므로 자주 묻는 길은 경로 문장으로 넣음
    - 경로 표가 없는 축제는 표 없이 섹션 규칙만 보냄
"""
import re
import sys
from pathlib import Path

UNKNOWN = "모름"    # 위치를 되물었지만 듣지 못함 (sessions.current_location 에 저장, 다시 묻지 않음)
TAGS = ("공통", "길찾기", "주차", "참고")      # location.md 섹션 태그
NEXT_ASK = ("parking", "where")              # first_choices 의 then: 2단계로 ask_parking / ask_where 를 물음


# ---------- 설정 읽기·검사 (서버 시작 때 app.load_festivals 가 부름) ----------

def check_config(festival: dict, name: str) -> None:
    """festivals/{id}.json 의 location 중 틀리기 쉬운 것을 서버 시작 때 검사함.

    ask_first 가 있으면 first_choices(항목마다 chip, then, patterns)가 있어야 하고 정규식이 맞아야 함.

    Args:
        festival: 축제 설정 (json 을 읽은 것)
        name: 오류 메시지에 쓸 파일 이름
    Raises:
        SystemExit: 설정이 틀리면 오류를 출력하고 멈춤
    """
    loc = festival["location"]
    if "ask_first" not in loc:
        return
    choices = loc.get("first_choices")
    if not choices:
        sys.exit(f"[오류] {name}: location.ask_first 가 있으면 first_choices 도 있어야 합니다")
    for c in choices:
        if not c.get("chip") or c.get("then") not in NEXT_ASK or not c.get("patterns"):
            sys.exit(f"[오류] {name}: first_choices 항목에는 chip, then({'/'.join(NEXT_ASK)}), patterns 가 필요합니다 → {c}")
        for pattern in c["patterns"]:
            try:
                re.compile(pattern)
            except re.error as e:
                sys.exit(f"[오류] {name}: first_choices 의 정규식 '{pattern}' 이 잘못됐습니다: {e}")


def load_rules(path: Path) -> tuple[list[tuple[str, str]], list[dict]]:
    """위치 규칙 파일을 '## [태그] 제목' 섹션으로 나눔 (형식은 머리 주석 [2]).

    [참고] 섹션과 HTML 주석은 버리고, 섹션 글에서 태그는 뺌. 경로 표는 섹션 글에서 떼어 따로 돌려줌
    (질문마다 맞는 행만 골라 보내려고, 머리 주석 [3]).

    Args:
        path: festivals/{id}_location.md 경로
    Returns:
        ([(태그, 섹션 글)], [경로 행 {"from", "to", "text"}])
    Raises:
        SystemExit: 파일이 없거나 모르는 섹션 태그가 있을 때
    """
    if not path.exists():
        sys.exit(f"[오류] {path.name} 이 없습니다 (위치 응대 규칙)")
    text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S)
    sections, routes = [], []
    for block in re.split(r"\n(?=## )", text):
        m = re.match(r"## \[(.+?)\]\s*", block)
        if not m:
            continue
        if m.group(1) not in TAGS:
            sys.exit(f"[오류] {path.name}: 모르는 섹션 태그 [{m.group(1)}] (가능: {', '.join(TAGS)})")
        if m.group(1) != "참고":
            body, rows = _split_route_table(block[m.end():])
            sections.append((m.group(1), "## " + body.strip()))
            routes += rows
    return sections, routes


def _split_route_table(text: str) -> tuple[str, list[dict]]:
    """섹션 글에서 경로 표를 떼어 냄 → (표를 뺀 글, [{"from": 출발, "to": 목적지, "text": 경로 문장}])."""
    kept, rows, in_table = [], [], False
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else None
        if cells == ["출발", "목적지", "경로 문장"]:
            in_table = True
        elif in_table and cells:
            if len(cells) == 3 and not set(cells[0]) <= set("-: "):     # 구분선(|---|)은 건너뜀
                rows.append({"from": cells[0], "to": cells[1], "text": cells[2]})
        else:
            in_table = False
            kept.append(line)
    return "\n".join(kept), rows


# ---------- 되묻기 ----------

def first_ask(festival: dict, intent: str) -> tuple[str, list[str]]:
    """처음 되물을 문구와 칩.

    두 단계로 묻는 축제(ask_first 가 있는 축제)는 "차로 오는 중 / 행사장 근처"를 먼저 물음 (2단계는 second_ask).
    아니면 주차 질문은 ask_parking, 길찾기 질문은 ask_where.

    Args:
        festival: 응대용 축제 설정
        intent: 위치 질문 종류 ("길찾기" 또는 "주차")
    Returns:
        (되묻기 문구, 칩 글자 목록)
    """
    loc = festival["location"]
    if "ask_first" in loc:
        return loc["ask_first"], [c["chip"] for c in loc["first_choices"]]
    if intent == "주차":
        return loc["ask_parking"], loc["parking_chips"]
    return loc["ask_where"], loc["where_chips"]


def asked_back(festival: dict, history: list[dict]) -> int:
    """직전 답변이 위치 되묻기였는지 (되묻기 문구와 글자가 같은지로 판단).

    Args:
        festival: 응대용 축제 설정
        history: 직전 대화 (chat.HISTORY_TURNS 턴)
    Returns:
        원래 질문이 history 에서 몇 칸 앞인지. 되묻기가 아니면 0
            1단계 되묻기 → 2 (원래 질문, 되묻기)
            2단계 되묻기 → 4 (원래 질문, 1단계 되묻기, 1단계 대답, 2단계 되묻기).
            chat.HISTORY_TURNS=2 면 딱 4칸이 들어옴 (history 가 짧으면 0)
    """
    if not history or history[-1]["role"] != "assistant":
        return 0
    loc = festival["location"]
    last = history[-1]["content"]
    if last == loc.get("ask_first"):
        back = 2
    elif last in (loc["ask_where"], loc["ask_parking"]):
        back = 4 if "ask_first" in loc else 2       # ask_first 가 있는 축제에서는 이 둘이 2단계 되묻기
    else:
        return 0
    return back if len(history) >= back else 0


def second_ask(festival: dict, text: str) -> tuple[str, list[str]] | None:
    """1단계 되묻기에 대한 대답이면 2단계 되묻기.

    대답은 축제 설정 first_choices 의 patterns(띄어쓰기를 지운 대답과 비교하는 정규식)로 가림. 위에 있는 항목이 먼저.
    then 이 parking 이면 ask_parking(예: 차로 오는 중 → 오는 방향), where 면 ask_where(예: 행사장 근처 → 기준점).

    Args:
        festival: 응대용 축제 설정
        text: 방문객 대답
    Returns:
        (2단계 되묻기 문구, 칩). 1단계가 없는 축제, 장소를 바로 말한 대답, 어디에도 안 걸리는 대답("모르겠어요")이면
        None (원래 질문에 바로 답함)
    """
    loc = festival["location"]
    if "ask_first" not in loc or mentions_landmark(festival, text):
        return None
    compact = "".join(text.split())
    for choice in loc["first_choices"]:
        if any(re.search(p, compact) for p in choice["patterns"]):
            if choice["then"] == "parking":
                return loc["ask_parking"], loc["parking_chips"]
            return loc["ask_where"], loc["where_chips"]
    return None


def answers_ask(festival: dict, text: str) -> bool:
    """되묻기에 대한 대답인지: 칩을 눌렀거나, 기준점을 말했거나, 모른다고 했거나 ("모르", "몰라")."""
    loc = festival["location"]
    return (text in loc["where_chips"] + loc["parking_chips"] or mentions_landmark(festival, text)
            or "모르" in text or "몰라" in text)


def mentions_landmark(festival: dict, text: str) -> bool:
    """위치 기준점(festivals/{id}.json 의 location.landmarks)을 말했는지. 띄어쓰기는 무시함."""
    compact = "".join(text.split())
    return any(word in compact for word in festival["location"]["landmarks"])


# 장소 뒤에 이 말이 오면 목적지가 아니라 사용자가 있는 곳: "본부 앞인데", "행사장에서", "3주차장에 차 댔는데"
PARKED_AFTER = r"에차?(댔|대놨|세웠|세워놨|주차했|주차해놨)"
_HERE_AFTER = rf"(인데|에서|이에요|에있|{PARKED_AFTER})"
# 장소와 위 말 사이에 낄 수 있는 글자. "안내소 어디에 있어요?"의 안내소는 찾는 곳이므로 '어디·어느'가 끼면 있는 곳으로 보지 않음
_BETWEEN = r"(?:(?!어디|어느)\w)"


def where_i_am(festival: dict, text: str) -> str | None:
    """질문에 들어 있는 '지금 있는 곳'.

    기준점 바로 뒤에 '앞인데·근처에 있는데·에서·에 댔는데' 같은 말이 붙은 경우만 봄 ("무대 어디예요?"의 무대는 가려는 곳).

    Args:
        festival: 응대용 축제 설정
        text: 질문
    Returns:
        띄어쓰기를 지운 장소 ("무대 앞인데 …" → "무대앞", "본부에서 체험장 어떻게 가요?" → "본부",
        "2주차장에 세웠는데 …" → "제2주차장"). 없으면 None
    """
    compact = _place_text(text)            # 띄어쓰기 없애고 "2주차장" → "제2주차장"
    landmarks = "|".join(map(re.escape, festival["location"]["landmarks"]))
    m = re.search(rf"((제\d)?({landmarks}){_BETWEEN}{{0,6}}?(앞|옆|뒤|근처|쪽)?)(인데|에있는데|에있어요|이에요|에서|{PARKED_AFTER})",
                  compact)
    return m.group(1) if m else None


# ---------- 경로 표에서 이번 질문에 맞는 행 고르기 ----------
# 경로 표는 통째로 보내면 프롬프트 상한을 넘음. 맞는 행만 보내면 길이도 줄고, LLM 이 엉뚱한 경로를 섞어 쓰는 일도 줄어듦
# 고르는 순서: 머리 주석 [3]
ROUTE_ROWS = 3


def pick_routes(festival: dict, question: str, current: str, parking: bool) -> list[dict]:
    """경로 행(festival["route_rows"]) 중 이번 질문에 맞는 것 (고르는 순서는 머리 주석 [3]).

    질문에서 있는 곳을 말했으면 그곳이 출발지임 (저장된 위치·기본 출발지보다 우선).
    그때는 그곳에서 출발하는 행과, 출발 칸이 축제 설정 route_anywhere(예: "행사장 안")로 시작하는 행
    (시설 위치처럼 어디서든 맞는 행)만 보냄.
    예) "2주차장에 세웠는데 행사장 어떻게 가요?" → 다른 곳(예: 정문 교차로)에서 가는 행은 보내지 않음.

    Args:
        festival: 응대용 축제 설정 (route_rows, location 사용)
        question: 질문
        current: 현재 위치 (저장된 위치, 모르면 default_origin)
        parking: 주차 질문이면 True (목적지가 질문에 없을 때 출발 칸으로 고름)
    Returns:
        경로 행 목록 (많아야 ROUTE_ROWS 개). 맞는 행이 없으면 빈 목록
    """
    loc = festival["location"]
    rows, anywhere = festival["route_rows"], loc.get("route_anywhere")
    ignore = set(loc.get("route_ignore_words", []))     # 표 칸에 있지만 장소를 가리지 못하는 말 (예: 양방향, 귀가)

    def places(cell):
        return _place_words(cell, ignore)

    q, here = _place_text(question), _place_text(current)
    words = {w for r in rows for w in places(r["from"]) | places(r["to"])}
    said = {w for w in words if re.search(rf"{re.escape(w)}{_BETWEEN}{{0,4}}?{_HERE_AFTER}", q)}
    if said:
        here = " ".join(said)
    mine = said | {w for w in words if w in here}

    def to_score(r):
        return sum(w in q for w in places(r["to"]) - mine)

    def from_score(r):
        return sum(w in q + here for w in places(r["from"]))

    def fits(r):
        return not said or from_score(r) or (anywhere and r["from"].startswith(anywhere))

    by_to = [r for r in rows if to_score(r)]
    if by_to:
        return sorted(filter(fits, by_to), key=lambda r: (-to_score(r), -from_score(r)))[:ROUTE_ROWS]
    if parking:
        return sorted((r for r in rows if from_score(r)), key=from_score, reverse=True)[:ROUTE_ROWS]
    return []


def _place_words(cell: str, ignore: set[str]) -> set[str]:
    """표 칸 → 장소 낱말 (2글자 이상, ignore 에 있는 말은 뺌). "정문교차로(편의점·약국)" → {정문교차로, 편의점, 약국}."""
    return {w for w in re.split(r"[\s·/(),*]+", cell) if len(w) >= 2 and w not in ignore}


def _place_text(text: str) -> str:
    """장소 낱말과 맞춰 보기 좋게 고침: 띄어쓰기를 없애고 "3주차장·3번 주차장"을 "제3주차장"으로, "축제장"을 "행사장"으로."""
    text = "".join(text.split()).replace("축제장", "행사장")
    return re.sub(r"(?<!제)(\d)번?주차장", r"제\1주차장", text)


def _route_table(festival: dict, question: str, current: str | None, parking: bool) -> str:
    """이번 질문에 맞는 경로 행만 마크다운 표로 만듦. 경로 표가 없는 축제는 빈 글.

    위치를 모르면 축제 설정의 default_origin(예: 정문 교차로)을 출발지로 봄 (location.md 1장 원칙과 같게).
    맞는 행이 없으면 "맞는 경로 문장 없음" 안내를 넣음.
    """
    rows = festival.get("route_rows")
    if not rows:
        return ""
    if current in (None, UNKNOWN):
        current = festival["location"].get("default_origin", "")
    picked = pick_routes(festival, question, current, parking)
    title = "## 이번 질문에 맞는 경로 문장 (여기와 [근거]에 없는 길은 만들지 않는다)"
    if not picked:
        return f"{title}\n(맞는 경로 문장 없음. 목적지와 가까운 기준점만 말한다)"
    return "\n".join([title, "| 출발 | 목적지 | 경로 문장 |", "|---|---|---|",
                      *(f"| {r['from']} | {r['to']} | {r['text']} |" for r in picked)])


# ---------- 프롬프트에 넣을 위치 규칙 ----------

# 위치 되묻기는 chat.py 가 이미 했으므로 LLM 은 다시 묻지 않게 함
# 축제마다 다른 내용(무엇을 기준으로 안내할지, 위치가 없는 시설은 어디로 보낼지)은 festivals/{id}_location.md 에 씀
LOCATION_PROMPT = """[위치 안내]
사용자가 말한 현재 위치: {location}
- 현재 위치는 이미 물어봤으니 다시 묻지 않는다.
- 현재 위치를 알면 아래 위치 규칙의 표에서 그 위치에 맞는 줄을 찾아 방향을 함께 안내한다.
- 위치가 "모름"이면 아래 위치 규칙에서 위치를 모를 때의 안내를 따른다.
- 물은 시설의 위치가 근거나 아래 규칙에 없거나 [기획안에 없음]이면, 현재 위치와 상관없이 위치를 지어내지 말고 {contact}에 문의하도록 한다.
  이때 다른 시설(예: 화장실)의 위치로 대신 답하지 않는다.

{rules}"""

# 위치를 묻지 않는 교통·주차 질문("셔틀 몇 시예요?", "주차장 몇 대 들어가요?")에는 location.md 의 [주차] 섹션만 넣음
PARKING_PROMPT = """[주차·교통 안내 규칙]
- 아래 규칙 중 이번 질문에 맞는 것만 쓴다. 사용자에게 되묻지 않는다.

{rules}"""


def prompt_part(festival: dict, question: str, *, intent: str | None, current: str | None,
                parking_rules: bool, contact: str) -> str | None:
    """시스템 프롬프트에 넣을 위치 규칙 (머리 주석 [1] 의 5).

    Args:
        festival: 응대용 축제 설정 (location_rules, route_rows 사용)
        question: 질문
        intent: 위치 질문 종류 (router.location_intent). 길찾기·주차면 [공통] + 해당 섹션 + 고른 경로 행
        current: 현재 위치 (모르면 None 또는 UNKNOWN)
        parking_rules: 위치를 묻지 않는 교통·주차 질문이면 True ([주차] 섹션 + 고른 경로 행만)
        contact: 위치가 없는 시설을 물었을 때 안내할 문의처 (rag.contact_text)
    Returns:
        LOCATION_PROMPT 또는 PARKING_PROMPT 를 채운 글. 넣을 것이 없으면 None
    """
    if intent in ("길찾기", "주차"):
        rules = [text for tag, text in festival["location_rules"] if tag in ("공통", intent)]
        rules.append(_route_table(festival, question, current, parking=intent == "주차"))
        return LOCATION_PROMPT.format(location=current or UNKNOWN, contact=contact,
                                      rules="\n\n".join(filter(None, rules)))
    if parking_rules:
        rules = [text for tag, text in festival["location_rules"] if tag == "주차"]
        rules.append(_route_table(festival, question, current, parking=True))
        return PARKING_PROMPT.format(rules="\n\n".join(filter(None, rules)))
    return None
