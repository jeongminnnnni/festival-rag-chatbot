"""검색·FAQ 캐시·프롬프트: 하이브리드 검색(BM25 + 벡터, RRF), FAQ 캐시 조회, LLM 에 보낼 메시지 만들기.

축제마다 ChromaDB 컬렉션 1개(이름 = 축제 ID)를 쓰고, 서버 시작 때 청크 목록과 BM25 인덱스를 메모리에 올림.
FAQ 캐시는 벡터 DB 가 아니라 SQLite faq 표(db.list_faq)에서 요청마다 읽음.

    python rag.py <축제 ID> "주차장 어디예요?"  FAQ 조회 + 검색 결과 출력 ([4])

[1] 하이브리드 검색 (BM25 + 벡터, RRF)
    - BM25: 한글은 2글자씩(bigram), 영문·숫자는 단어 그대로 자름 (tokenize). 형태소 분석기 없이 조사·띄어쓰기에
      덜 흔들림. "21일(토)" 의 "(토)" 는 "(토요일)" 로 늘려 "토요일 공연" 같은 질문과 겹치게 함
    - 벡터: 질문 임베딩(llm.embed)으로 컬렉션을 코사인 검색
    - 각각 후보 CANDIDATES(10)개 → RRF(순위표마다 1/(RRF_K + 순위) 를 더함, RRF_K=60)로 합쳐 상위 TOP_K(4)개
    - BM25 는 "보물찾기" 같은 고유명사에, 벡터는 "먹을 데"·"먹거리" 같은 표현 차이에 강함. 둘을 합쳐 놓치는 경우를 줄임
    - RRF 점수는 순위만 반영하므로 '근거가 있는지'는 bm25_rank·vector_sim 으로 판단
      (예: chat.py 는 BM25 순위가 있는 근거가 2개 미만이면 축제와 관계없는 질문으로 봄)
    - 지식베이스를 다시 적재하면 서버를 재시작해야 반영됨 (시작할 때 메모리에 올림)
    - 적재 때 임베딩 모델(컬렉션 메타데이터 embed_model)과 지금 설정이 다르면 서버가 시작하지 않음
      (mock 벡터와 실제 벡터를 섞어 쓰지 않게)
    - 적재 명령·청킹 규칙: ingest.py 머리 주석 [1]·[3]
[1-1] FAQ 캐시 조회 (faq_lookup)
    - 어드민이 등록한 FAQ 질문 벡터와 코사인 유사도를 그 자리에서 계산. FAQ_THRESHOLD(기본 0.85, 환경변수로 조정)
      이상이면 그 답변을 그대로 씀
    - 지금 임베딩 모델로 만든 벡터만 비교. '테스트만' FAQ 는 테스트 대화에서만 봄
    - FAQ 는 많아야 수십 개라 벡터 DB 없이 요청마다 읽음 → 저장 즉시 반영 (재시작 불필요)
    - 임계값은 어드민 '질문 테스트'로 유사도를 보고 조정

[2] 답변 규칙 (프롬프트 요약)
    메시지 = 시스템 → 직전 대화(chat.HISTORY_TURNS 턴) → 이번 질문. 시스템은 아래 순서로 이어 붙임.
        SYSTEM_PROMPT                  답변 규칙 8개 (아래)
        [이 축제의 추가 지시]          축제 설정 prompt_notes (있으면)
        위치 규칙                      location.prompt_part (location.py 머리 주석 [1])
        STAFF_PROMPT                   고장·불편 신고·분실물은 문의처로 연결 (안내팀 번호가 있을 때만)
        CONGESTION_PROMPT 또는         혼잡도 페이지로 안내 / 실시간 정보 미제공 안내
          REALTIME_PROMPT              (router.py 머리 주석 [3])
        PAGE_PROMPT                    링크 글자(link_labels)가 있으면 답변 끝에서 그 링크를 가리키게 함
        [답변 예시]                    공개 FAQ 중 최근 수정 PROMPT_EXAMPLES(2)개 (말투·길이 참고용)
        [근거]                         걸린 운영 공지 + 검색 근거
    SYSTEM_PROMPT 의 규칙
        1. [근거] 로만 답함. 꼭 맞는 내용이 없어도 관련 내용(예: 접수 방법)이 있으면 그것으로 답함.
           관련 내용도 없으면 지어내지 말고 아직 안내된 정보가 없다고 한 뒤 문의처(안내처 + 안내팀 번호)로 연결
        2. 근거 줄마다 붙은 신뢰도 태그대로 말함 ([3])
        3. 요일·"오늘·내일·주말"은 축제 날짜로 바꿔 답함. "언제"엔 날짜(요일)와 시간을 함께
        4. 실시간 정보는 "실시간 정보는 아직 제공하지 않아요"라고 먼저 밝히고 고정 정보·현장 안내 경로로 대신 안내
        5. 거리(m)·걸리는 시간(분)은 말하지 않음 (기획안 배치도에 축척이 없음).
           길 안내는 위치 규칙의 경로 문장과 [근거] 의 동선만 씀
        6. 해요체 2~4문장. 링크·출처는 쓰지 않음 (화면에 따로 나옴). 전화번호는 안내팀 번호만 (번호가 없으면 금지)
        7. 축제와 관계없는 질문은 짧게 거절. 행사장 고장·불편 신고와 분실물은 거절하지 않음
        8. 답변 맨 앞에 처리 유형 표시 ([3-1])
    - '오늘'과 축제 날짜는 코드가 요일까지 붙여 넣음 (_day, _festival_days). 모델이 요일을 계산하다 틀리지 않게
    - 근거는 순서대로 넣되 프롬프트 전체가 PROMPT_MAX_CHARS(4700자)를 넘게 하는 청크는 뺌 (첫 근거는 항상 넣음)

[3] 신뢰도 태그 처리
    지식베이스 항목 끝의 신뢰도 태그(형식은 ingest.py 머리 주석 [2])를 청크 본문에 그대로 두고, LLM 이 줄마다
    보고 말하는 수위를 정하게 함 (SYSTEM_PROMPT 규칙 2). 태그 글자와 "기획안"이라는 말은 답변에 쓰지 않게 함.
        태그                 뜻                                    답변 방식
        [원문, pN]           기획안에 그대로 있음                  그대로 안내
        [운영 기준, 날짜]    기획안에 없지만 운영 측이 정한 기준   그대로 안내. 다른 근거와 다르면 이것이 우선
        [추정, pN]           배치도·문맥으로 판단                  "~로 보여요" + 현장 확인 권함 ("판독 불확실"도 같음)
        [불일치]             기획안 안에서 서로 다르게 적힘        단정하지 않고 바뀔 수 있다고 알린 뒤 안내처 확인 권함
        [기획안에 없음]      정보 없음                             그 내용은 답하지 않고 문의처로 연결
    - 출처 페이지는 청크 메타데이터 pages 로 답변 아래 "참고 자료"에 나옴 (chat.py 머리 주석 [2] 의 sources)
[3-1] 처리 유형 표시
    - LLM 은 답변 맨 앞에 [즉시답변] [페이지연결] [현장조치] 중 하나를 씀
        즉시답변     근거로 답함 ([추정]·[불일치] 라서 확인을 권했어도 여기)
        페이지연결   일부만 답하고 자세한 내용은 축제 페이지로 안내
        현장조치     근거에 답이 없어 문의처로만 안내 (안전 라우터 고정 문구도 현장조치)
    - split_handling_tag 가 스트리밍 첫 조각들에서 떼어 내 handling_type 으로 로그에 남김. 표시가 없으면 즉시답변
    - 떼어 낸 표시는 방문객 화면에 나가지 않음

[4] 검색 확인 명령
    python rag.py <축제 ID> "주차장 어디예요?"
    - FAQ 캐시 조회 결과(가장 비슷한 질문·유사도·임계값 통과 여부)와 검색 상위 4개 청크를 출력
    - 청크마다 RRF 점수, BM25 순위, 벡터 순위(유사도), 출처 페이지를 함께 보여 줌
    - EMBED_MODE=mock 의 벡터는 의미를 반영하지 않으므로 벡터 순위는 참고하지 않음 (BM25 와 코드 연결 확인용)
    - 서버를 한 번도 띄우지 않았어도 됨 (faq 표가 없으면 db.init_db 가 만듦)
"""
import itertools
import math
import os
import re
import sys
from collections import Counter
from datetime import date
from typing import Iterator

from chromadb.errors import NotFoundError

import db
import llm
import location
from ingest import chroma_client, confidence_of

RRF_K = 60          # Reciprocal Rank Fusion 상수 (널리 쓰는 기본값)
CANDIDATES = 10     # BM25·벡터 각각에서 가져올 후보 수
TOP_K = 4           # 최종 근거 청크 수
FAQ_THRESHOLD = float(os.getenv("FAQ_THRESHOLD", "0.85"))   # 코사인 유사도. 어드민 '질문 테스트'로 보고 조정

_TOKEN_RE = re.compile(r"[a-z0-9]+|[가-힣]+")
_WEEKDAY_RE = re.compile(r"\(([월화수목금토일])\)")


def tokenize(text: str) -> list[str]:
    """BM25 용 토큰. 한글은 2글자씩(bigram), 영문·숫자는 단어 그대로 (형태소 분석기 없이 부분 일치를 잡음).

    '21일(토)' 의 '(토)' 는 '(토요일)' 로 바꿔 '토요일 공연' 같은 질문과 겹치게 함.

    Args:
        text: 청크 본문 또는 질문
    Returns:
        토큰 목록 (소문자)
    """
    text = _WEEKDAY_RE.sub(r"(\1요일)", text.lower())
    tokens = []
    for tok in _TOKEN_RE.findall(text):
        if re.match(r"[가-힣]", tok) and len(tok) > 1:
            tokens.extend(tok[i:i + 2] for i in range(len(tok) - 1))
        else:
            tokens.append(tok)
    return tokens


class BM25:
    """BM25 키워드 검색. 청크 수가 적어(축제당 수십~수백 개) 메모리에 통째로 올림."""

    def __init__(self, docs_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.doc_len = [len(d) for d in docs_tokens]
        self.avgdl = sum(self.doc_len) / max(len(docs_tokens), 1)
        self.tf = [Counter(d) for d in docs_tokens]
        self.df = Counter()
        for d in docs_tokens:
            self.df.update(set(d))
        self.n_docs = len(docs_tokens)

    def scores(self, query_tokens: list[str]) -> list[float]:
        """청크마다 BM25 점수 (청크 순서 그대로, 겹치는 토큰이 없으면 0)."""
        scores = [0.0] * self.n_docs
        for q in set(query_tokens):
            df = self.df.get(q)
            if not df:
                continue
            idf = math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))
            for i, tf in enumerate(self.tf):
                f = tf.get(q)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * self.doc_len[i] / self.avgdl)
                scores[i] += idf * f * (self.k1 + 1) / denom
        return scores


# ---------- 축제별 검색 재료 (메모리) ----------

_festivals: dict[str, dict] = {}


def load_festival(festival_id: str) -> None:
    """축제 컬렉션을 열고 청크 목록과 BM25 인덱스를 메모리에 올림.

    서버 시작 때 축제마다 한 번 부름. 지식베이스를 다시 적재했으면 이 함수를 다시 불러야(서버 재시작) 반영됨.

    Args:
        festival_id: 축제 ID = 컬렉션 이름 (예: "spring-fest")
    Raises:
        RuntimeError: 컬렉션이 없거나, 적재 때 임베딩 모델과 지금 설정이 다를 때
    """
    client = chroma_client()
    try:
        collection = client.get_collection(festival_id, embedding_function=None)
    except NotFoundError:
        raise RuntimeError(f"'{festival_id}' 컬렉션이 없습니다. 먼저 python ingest.py {festival_id} 실행")
    _check_embed_model(collection)

    data = collection.get(include=["documents", "metadatas"])
    _festivals[festival_id] = {
        "collection": collection,
        "ids": data["ids"],
        "docs": data["documents"],
        "metas": data["metadatas"],
        "bm25": BM25([tokenize(d) for d in data["documents"]]),
    }


def _check_embed_model(collection) -> None:
    """적재 때 임베딩 모델과 지금 설정이 다르면 RuntimeError (mock 벡터와 실제 벡터를 섞으면 검색 결과가 엉망이 됨)."""
    stored = (collection.metadata or {}).get("embed_model")
    if stored != llm.embed_model_name():
        raise RuntimeError(f"'{collection.name}' 은 '{stored}' 임베딩으로 적재됐는데 지금 설정은 "
                           f"'{llm.embed_model_name()}' 입니다. ingest.py 를 다시 실행하세요")


def _get(festival_id: str) -> dict:
    """메모리에 올린 축제 검색 재료. 없으면 load_festival 로 올림."""
    if festival_id not in _festivals:
        load_festival(festival_id)
    return _festivals[festival_id]


# ---------- 조회 ----------

def embed_query(query: str) -> list[float]:
    """질문 임베딩. FAQ 조회와 검색에 같은 벡터를 쓰도록 한 번만 계산함.

    임베딩 서버가 외부 API 일 수 있으므로 개인정보를 가린 글을 보냄 (db.mask_pii).

    Args:
        query: 질문
    Returns:
        벡터
    Raises:
        llm.LLMError: 임베딩 서버 호출 실패
    """
    return llm.embed([db.mask_pii(query)])[0]


def faq_lookup(festival_id: str, query_vec: list[float], include_test: bool = False) -> dict | None:
    """가장 비슷한 FAQ 한 건 (어드민이 등록한 faq 표, db.list_faq). 규칙은 머리 주석 [1-1].

    Args:
        festival_id: 축제 ID
        query_vec: 질문 벡터 (embed_query)
        include_test: '테스트만' FAQ 도 볼지 (테스트 대화일 때 True)
    Returns:
        볼 FAQ 가 없으면 None. 있으면 dict: id("{축제}_faq-{번호}"), question, answer, inquiry_type,
        handling_type, linked_page, test_only, similarity, hit(임계값 이상이면 True → 그 답변을 그대로 씀)
    """
    best = None
    for f in db.list_faq(festival_id):
        if f["embed_model"] != llm.embed_model_name() or (f["test_only"] and not include_test):
            continue
        similarity = _cosine(query_vec, f["embedding"])
        if best is None or similarity > best["similarity"]:
            best = {"id": f"{festival_id}_faq-{f['id']}", "question": f["question"], "answer": f["answer"],
                    "inquiry_type": f["inquiry_type"], "handling_type": f["handling_type"],
                    "linked_page": f["linked_page"], "test_only": bool(f["test_only"]), "similarity": similarity}
    if best:
        best["hit"] = best["similarity"] >= FAQ_THRESHOLD
    return best


def _cosine(a: list[float], b: list[float]) -> float:
    """코사인 유사도 (길이가 0 이면 0)."""
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def search(festival_id: str, query: str, query_vec: list[float], top_k: int = TOP_K) -> list[dict]:
    """BM25 순위와 벡터 순위를 RRF 로 합친 상위 청크 (머리 주석 [1]).

    RRF 점수는 순위만 반영하므로 '근거가 있는지'는 bm25_rank·vector_sim 을 보고 판단함.

    Args:
        festival_id: 축제 ID
        query: 질문 (BM25 용)
        query_vec: 질문 벡터 (embed_query)
        top_k: 돌려줄 청크 수
    Returns:
        RRF 점수 순 청크 목록. 청크마다 id, text, meta(category·title·pages 등 적재 메타데이터), rrf,
        bm25_rank·vector_rank(그 순위표에 없으면 None), vector_sim
    """
    f = _get(festival_id)

    # BM25: 질문 토큰이 하나라도 겹친 청크만 순위를 매김
    scores = f["bm25"].scores(tokenize(query))
    order = sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: -scores[i])
    bm25_rank = {f["ids"][i]: rank for rank, i in enumerate(order[:CANDIDATES], 1)}

    # 벡터: 코사인 거리 → 유사도(1 - 거리)
    res = f["collection"].query(query_embeddings=[query_vec],
                                n_results=min(CANDIDATES, len(f["ids"])))
    vector_rank = {cid: rank for rank, cid in enumerate(res["ids"][0], 1)}
    vector_sim = {cid: 1 - d for cid, d in zip(res["ids"][0], res["distances"][0])}

    # RRF: 각 순위표에서 1/(K + 순위) 를 더함
    fused = Counter()
    for ranks in (bm25_rank, vector_rank):
        for cid, rank in ranks.items():
            fused[cid] += 1 / (RRF_K + rank)

    position = {cid: i for i, cid in enumerate(f["ids"])}
    results = []
    for cid, score in fused.most_common(top_k):
        i = position[cid]
        results.append({"id": cid, "text": f["docs"][i], "meta": f["metas"][i], "rrf": score,
                        "bm25_rank": bm25_rank.get(cid), "vector_rank": vector_rank.get(cid),
                        "vector_sim": vector_sim.get(cid)})
    return results


# ---------- 생성: LLM 에 보낼 메시지 ----------

HANDLING_TYPES = ("즉시답변", "페이지연결", "현장조치")
PROMPT_EXAMPLES = 2         # 공개 FAQ 중 최근 몇 개를 답변 예시로 넣을지
# 프롬프트(시스템 + 직전 대화 + 질문) 글자 수 상한. 문맥 4096 토큰 서버 기준
# 답변 몫(llm.LLM_MAX_TOKENS=800)과 템플릿 몫을 빼면 약 3100 토큰 ≈ 한글 4700자 (약 1.5자/토큰)
# 바꾸는 기준: llm.py 머리 주석 [3-1]
PROMPT_MAX_CHARS = 4700
WEEKDAYS = "월화수목금토일"

SYSTEM_PROMPT = """너는 「{name}」 방문객의 문의에 답하는 안내 챗봇이다.
오늘은 {today}이다. 축제 날짜는 {days}이다.

[답변 규칙]
1. 아래 [근거]에 있는 내용으로만 답한다. 물은 것과 꼭 맞는 내용이 없어도 관련 내용이 근거에 있으면 그것으로 답한다
   (예: 접수 방법을 물었는데 근거에 접수 방식이 있으면 그것을 알려 주고, 간격을 물었는데 운영 시간만 있으면 운영 시간을 알려 준다).
   관련 내용도 없으면 지어내지 말고, 아직 안내된 정보가 없다고 말한 뒤 {contact}에 문의하도록 한다. 근거로 답할 수 있으면 문의처를 덧붙이지 않는다.
2. 근거의 줄마다 붙은 표시대로 말한다. 표시 자체와 "기획안"이라는 말은 답변에 쓰지 않는다.
   - [원문, …]: 그대로 안내한다.
   - [운영 기준, …]: 운영 측이 정한 최신 기준이다. 그대로 안내하고, 다른 근거와 다르면 운영 기준을 우선한다.
   - [추정, …], "판독 불확실": "~로 보여요"처럼 말하고 현장에서 확인하도록 권한다.
   - [기획안에 없음]: 그 내용은 답하지 않고 {contact}에 문의하도록 한다.
   - [불일치]: 어느 하나로 단정하지 말고, 다르게 적힌 내용을 모두 알려 주며(쪽 번호·문서 이름은 빼고) 바뀔 수 있다고 한 뒤 {info_desk}에서 확인하도록 권한다.
3. 요일이나 "오늘·내일·주말"로 물으면 위 축제 날짜 중 해당하는 날로 답한다. "언제"를 물으면 날짜(요일)와 시간을 함께 말한다.
4. 대기 시간, 혼잡도, 주차 여유, 매진 여부 같은 실시간 정보는 "실시간 정보는 아직 제공하지 않아요"라고 먼저 밝히고, 운영 시간·위치 같은 고정 정보와 현장 안내 경로를 대신 알려 준다.
   단 아래 [이번 질문]에 다른 지시가 있으면 그 지시를 따른다.
5. 거리(m)와 걸리는 시간(분)은 말하지 않는다.
   길 안내는 위치 규칙의 경로 문장과 [근거]에 있는 동선만 쓴다. 둘 다에 없는 길·좌우 회전·건물은 만들지 않는다.
6. 해요체로 2~4문장만 쓴다. 링크와 출처는 쓰지 않는다 (화면에 따로 나온다). {phone_rule}
7. 축제와 관계없는 질문(날씨, 주식 등)에는 "죄송해요, 저는 축제 안내만 도와드릴 수 있어요."처럼 짧게 답한다.
   행사장에서 생긴 고장·불편 신고와 분실물은 축제와 관계있는 질문이다. 거절하지 않는다.
8. 답변 맨 앞에 처리 유형을 하나 쓰고 바로 답을 잇는다.
   [즉시답변] 근거로 답함 ([추정]·[불일치] 내용이라 확인을 권했어도 여기에 해당)
   [페이지연결] 일부만 답하고 자세한 내용은 축제 안내 페이지에서 보도록 함
   [현장조치] 근거에 답이 없어 문의처로만 안내함
   예) [즉시답변] 네, 그 체험은 매일 10시부터 17시까지 해요."""

# 위치 규칙(LOCATION_PROMPT·PARKING_PROMPT)은 location.py

# 규칙 6 의 전화번호 부분. 안내팀 번호(축제 설정 staff_contact)가 있을 때만 그 번호를 쓰게 함
PHONE_RULE = "전화번호는 안내팀 번호 {staff_phone}만 그대로 적어도 된다. 다른 번호는 쓰지 않는다."
NO_PHONE_RULE = "전화번호는 쓰지 않는다."


def contact_text(festival: dict) -> str:
    """근거가 없을 때 안내할 문의처 글.

    Args:
        festival: 응대용 축제 설정 (info_desk, staff_phone 사용)
    Returns:
        "안내처 또는 안내팀(번호)". 안내팀 번호가 비어 있으면 안내처만
    """
    return f"{festival['info_desk']} 또는 {festival['staff_phone']}" if festival["staff_phone"] else festival["info_desk"]


# 고장·불편 신고, 분실물은 사람이 처리해야 함. 안내처와 함께 안내팀 번호를 알려 주게 함 (축제 설정 staff_contact)
STAFF_PROMPT = """[사람 연결]
고장·불편 신고나 분실물처럼 현장에서 사람이 처리해야 하는 일이면, 불편 신고에는 짧게 사과한 뒤
{contact}에 알리도록 한다 (안내팀 번호는 그대로 적는다)."""

REALTIME_PROMPT = ('[이번 질문] 실시간 정보를 묻고 있다. "실시간 정보는 아직 제공하지 않아요"라고 먼저 밝히고, '
                   "고정 정보와 현장 안내 경로를 알려 준다.")

# 혼잡도 질문인데 축제 설정에 실시간 혼잡도 페이지(page_links[CONGESTION_LINK])가 있으면 REALTIME_PROMPT 대신 이것을 넣음
CONGESTION_LINK = "혼잡도"
CONGESTION_PROMPT = ("[이번 질문] 혼잡도를 묻고 있다. \"실시간 혼잡도는 아래 '{label}' 링크에서 확인할 수 있어요\"처럼 "
                     "이 답변 아래에 붙는 링크로 안내한다 (주소는 쓰지 않는다). [근거]에 물은 장소·프로그램의 운영 시간이나 위치가 있으면 한 문장 덧붙이고, 없으면 링크 안내만 한다. "
                     "처리 유형은 [페이지연결].")
# 연결 페이지에 이름을 붙인 질문(축제 설정 link_labels. 예: 주차)은 답변 끝에서 그 링크를 가리키게 함
PAGE_PROMPT = ("[연결 페이지] 이 답변 아래에 '{label}' 링크가 붙는다. 답변 끝에 이 링크를 쓰라고 한 문장 꼭 덧붙인다 "
               "(예: \"온라인 예약은 아래 '{label}' 링크에서 할 수 있어요\", \"자세한 내용은 아래 '{label}' 링크에서 확인해 주세요\"). "
               "주소는 쓰지 않는다.")
DEFAULT_LINK_LABEL = "축제 페이지에서 자세히 보기"      # link_labels 에 없을 때 화면이 쓰는 링크 글자 (index.html 과 같게)

_HANDLING_TAG_RE = re.compile(r"\s*\[(즉시답변|페이지연결|현장조치)\]\s*")


def build_messages(festival: dict, question: str, chunks: list[dict], history: list[dict], *,
                   location_intent: str | None, current_location: str | None,
                   parking_rules: bool, realtime: bool, today: date,
                   page_label: str | None = None, congestion_page: bool = False) -> tuple[list[dict], list[dict]]:
    """LLM 에 보낼 메시지와, 그중 실제로 넣은 근거 청크.

    구성은 머리 주석 [2]. 근거 청크는 순서대로 넣되, 프롬프트가 PROMPT_MAX_CHARS 를 넘게 하는 청크는 건너뜀
    (첫 청크는 항상 넣음). 방문객이 쓴 글(질문·직전 대화·현재 위치)은 개인정보를 가림 (외부 LLM 으로 나가므로).

    Args:
        festival: 응대용 축제 설정
        question: 이번 질문 (위치 되묻기 대답이면 원래 질문과 합친 것)
        chunks: 근거 후보 (걸린 운영 공지 + 검색 결과 순)
        history: 직전 대화 [{"role", "content"}]
        location_intent: 위치 질문 종류 (router.location_intent, 길찾기·주차면 위치 규칙을 넣음)
        current_location: 현재 위치 (모르면 None 또는 location.UNKNOWN)
        parking_rules: 위치를 묻지 않는 교통·주차 질문이면 True ([주차] 위치 규칙만 넣음)
        realtime: 실시간 정보 요청이면 True (REALTIME_PROMPT)
        today: '오늘'로 볼 날짜 (보통 진짜 오늘, 테스트 대화는 시연 기준일)
        page_label: 답변 아래 링크의 글자 (축제 설정 link_labels). 있으면 답변 끝에서 그 링크를 가리키게 함
        congestion_page: 혼잡도 질문 + 실시간 혼잡도 페이지가 있는 축제면 True (실시간 미제공 대신 그 링크로 안내)
    Returns:
        (messages, used). messages 는 OpenAI 형식 [{"role", "content"}], used 는 실제로 넣은 근거 청크
    """
    # 시스템 프롬프트에는 안내팀 번호가 있으므로 메시지 전체가 아니라 방문객 글만 가림
    question, current_location = db.mask_pii(question), db.mask_pii(current_location)
    history = [{**m, "content": db.mask_pii(m["content"])} for m in history]
    contact = contact_text(festival)        # "행사장 본부(…) 또는 안내팀(번호)"
    phone_rule = PHONE_RULE.format(staff_phone=festival["staff_phone"]) if festival["staff_phone"] else NO_PHONE_RULE
    parts = [SYSTEM_PROMPT.format(name=festival["name"], info_desk=festival["info_desk"], contact=contact,
                                  phone_rule=phone_rule, today=_day(today, with_year=True), days=_festival_days(festival))]
    if festival.get("prompt_notes"):        # 축제별 추가 지시 (festivals/{id}.json. 예: 일정이 수시로 바뀐다는 안내)
        parts.append("[이 축제의 추가 지시]\n" + "\n".join(f"- {note}" for note in festival["prompt_notes"]))
    location_rules = location.prompt_part(festival, question, intent=location_intent, current=current_location,
                                          parking_rules=parking_rules, contact=contact)
    if location_rules:
        parts.append(location_rules)
    if festival["staff_phone"]:
        parts.append(STAFF_PROMPT.format(contact=contact))
    if congestion_page:
        parts.append(CONGESTION_PROMPT.format(label=page_label or DEFAULT_LINK_LABEL))
    elif realtime:
        parts.append(REALTIME_PROMPT)
    if page_label and not congestion_page:
        parts.append(PAGE_PROMPT.format(label=page_label))
    examples = [f for f in db.list_faq(festival["id"]) if not f["test_only"]][:PROMPT_EXAMPLES]   # 어드민이 등록한 공개 FAQ
    if examples:
        parts.append("[답변 예시] 말투와 길이만 참고한다.\n" + "\n".join(
            f"질문: {e['question']}\n답변: [{e['handling_type']}] {e['answer']}" for e in examples))

    used = []
    size = sum(len(p) for p in parts) + len(question) + sum(len(m["content"]) for m in history)
    for c in chunks:
        if used and size + len(c["text"]) > PROMPT_MAX_CHARS:
            continue
        used.append(c)
        size += len(c["text"])
    parts.append("[근거]\n" + "\n\n".join(c["text"] for c in used))

    messages = [{"role": "system", "content": "\n\n".join(parts)},
                *history,
                {"role": "user", "content": question}]
    return messages, used


def _day(d: date, with_year: bool = False) -> str:
    """2026-05-02 → '5월 2일(토)' (with_year 면 앞에 '2026년'). 모델이 요일을 계산하다 틀리지 않게 요일을 붙임."""
    text = f"{d.month}월 {d.day}일({WEEKDAYS[d.weekday()]})"
    return f"{d.year}년 {text}" if with_year else text


def _festival_days(festival: dict) -> str:
    """축제 기간의 날짜를 모두 요일과 함께 씀 ('4월 9일(금), 4월 10일(토), ...')."""
    start = date.fromisoformat(festival["period"]["start"])
    end = date.fromisoformat(festival["period"]["end"])
    return ", ".join(_day(date.fromordinal(n)) for n in range(start.toordinal(), end.toordinal() + 1))


def split_handling_tag(pieces: Iterator[str]) -> tuple[str, Iterator[str]]:
    """LLM 답변 맨 앞의 처리 유형 표시를 떼어 냄 (머리 주석 [3-1]).

    표시가 다 올 때까지 앞 몇 조각을 모아 둠 (']' 가 오거나 8글자를 넘을 때까지).

    Args:
        pieces: llm.chat() 이 내보내는 답변 조각
    Returns:
        (처리 유형, 표시를 뺀 나머지 답변 조각들). 표시가 없으면 처리 유형은 '즉시답변'
    Raises:
        llm.LLMError: 앞 조각을 모으는 동안 LLM 호출이 실패하면 그대로 올라옴
    """
    pieces = iter(pieces)
    head = ""
    for piece in pieces:
        head += piece
        if "]" in head or len(head.strip()) > 8:
            break
    m = _HANDLING_TAG_RE.match(head)
    if m:
        return m.group(1), itertools.chain([head[m.end():]], pieces)
    return "즉시답변", itertools.chain([head], pieces)


def strip_source_tags(pieces: Iterator[str]) -> Iterator[str]:
    """답변에 섞여 나온 신뢰도 태그([불일치], [원문, p6] 등)를 뺌. 프롬프트로 막아도 모델이 가끔 그대로 씀.

    '[' 부터 ']' 까지 모아서 신뢰도 태그면 버리고, 아니면([전화번호] 등) 그대로 내보냄.

    Args:
        pieces: 처리 유형 표시를 뗀 답변 조각 (split_handling_tag 결과)
    Yields:
        태그를 뺀 답변 조각
    """
    held = ""               # 아직 태그인지 모르는 글 ('[' 로 시작)
    skip_space = False      # 태그를 뺀 자리에 빈칸이 두 개 남지 않게
    for piece in pieces:
        out = ""
        for ch in piece:
            if held:
                held += ch
                if ch == "]":
                    if confidence_of(held[1:-1]):
                        skip_space = True
                    else:
                        out += held
                    held = ""
                elif len(held) > 40:        # 태그치고 너무 길면 보통 글
                    out, held = out + held, ""
            elif ch == "[":
                held = ch
            elif not (skip_space and ch == " "):
                out, skip_space = out + ch, False
        if out:
            yield out
    if held:
        yield held


def main() -> None:
    """검색 확인 명령 (머리 주석 [4])."""
    if len(sys.argv) != 3:
        sys.exit('사용법: python rag.py <festival_id> "질문"')
    festival_id, query = sys.argv[1], sys.argv[2]
    db.init_db(festival_id)           # faq 표가 없으면 만듦 (서버를 아직 한 번도 안 띄운 경우)
    load_festival(festival_id)        # 컬렉션·임베딩 설정 확인을 질문 임베딩보다 먼저
    query_vec = embed_query(query)
    print(f"질문: {query}  (임베딩: {llm.embed_model_name()})")

    faq = faq_lookup(festival_id, query_vec, include_test=True)
    if faq is None:
        print("FAQ: 없음 (어드민에서 등록한 FAQ 0건)")
    else:
        mark = "일치 → 이 답변 사용" if faq["hit"] else f"임계값 {FAQ_THRESHOLD} 미만"
        print(f"FAQ: \"{faq['question']}\" 유사도 {faq['similarity']:.3f} ({mark})")

    print(f"\n검색 결과 (BM25 + 벡터 → RRF, 상위 {TOP_K})")
    for n, r in enumerate(search(festival_id, query, query_vec), 1):
        bm25 = f"{r['bm25_rank']}위" if r["bm25_rank"] else "-"
        vec = f"{r['vector_rank']}위({r['vector_sim']:.2f})" if r["vector_rank"] else "-"
        print(f"{n}. {r['id']}  [{r['meta']['category']}] {r['meta']['title']}")
        print(f"     rrf={r['rrf']:.4f}  BM25={bm25}  벡터={vec}  출처={r['meta']['pages']}")


if __name__ == "__main__":
    main()