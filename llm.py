"""LLM 호출 모음 (OpenAI 호환 API): 답변 생성(스트리밍)과 임베딩. 서버 없이도 개발할 수 있게 mock 모드를 둠.

답변 생성은 chat() 하나로만, 임베딩은 embed() 하나로만 함. 실패는 LLMError(타임아웃은 LLMTimeout)로 올리고
호출부(chat.py)가 대체 문구로 바꿈 (chat.py 머리 주석 [3]).

[1] 모드 (mock / openai)
        환경변수     값             동작
        LLM_MODE     mock (기본)    가짜 답변 (_mock_chat). 화면·흐름 개발용
                     openai         LLM_MODEL 로 /chat/completions 호출
        EMBED_MODE   mock (기본)    글자 bigram 해시로 만든 가짜 벡터 (_mock_vector). 의미는 반영하지 않음
                     openai         EMBED_MODEL 로 /embeddings 호출
    - mock 이 아니면 모두 서버 호출로 봄
    - EMBED_MODE·EMBED_MODEL 을 바꾸면 지식베이스를 다시 적재해야 함 (적재 때 모델과 다르면 서버가 시작하지 않음,
      rag.py 머리 주석 [1])

[2] 서버 주소 설정
    - LLM_BASE_URL: OpenAI 호환 API 주소, /v1 까지
    - LLM_URLS: 모델마다 주소가 다른 경우 "모델=주소,모델=주소". 여기 없는 모델은 LLM_BASE_URL
    - EMBED_BASE_URL: 임베딩 서버 주소. 비우면 LLM_URLS 의 EMBED_MODEL 항목, 그것도 없으면 LLM_BASE_URL
    - 전체 키와 기본값은 .env.example

[3] 동시 호출·타임아웃
    - 동시 호출은 LLM_MAX_CONCURRENCY(기본 2)개로 제한 (세마포어). 자리를 기다리는 시간도 LLM_TIMEOUT 에 들어감
    - LLM_TIMEOUT(20초) 안에 답변 첫 글자가 안 오거나 도중에 응답이 멈추면 LLMTimeout, 그 밖의 실패는 LLMError
      - 연결 타임아웃은 5초. 읽기 타임아웃(도중 멈춤 한도)은 요청을 보낼 때 남은 시간
      - 추론 모델은 답변 전에 추론 조각을 흘려보내므로 줄은 와도 답변 글자가 없을 수 있음. 첫 답변 글자 기준으로 잼
      - 추론만 하다 길이 상한에 걸려 답변 글자가 하나도 없으면 LLMError (빈 답변)
    - 보내는 값은 temperature 0.2(답변 일관성), max_tokens(LLM_MAX_TOKENS=800, 추론 모델은 추론 토큰 포함),
      gpt-oss 계열에만 reasoning_effort(= LLM_THINK, 기본 low)
    - 답변마다 서버 로그에 "LLM <모델>: 입력 N토큰, 출력 M토큰 (finish_reason)" 이 남음
    - 임베딩은 EMBED_BATCH(32)개씩 나눠 부르고 요청마다 EMBED_TIMEOUT(60초). 동시 호출 제한은 없음
[3-1] 문맥 길이와 프롬프트 상한
    - 프롬프트 상한 rag.PROMPT_MAX_CHARS(4700자)와 답변 상한 LLM_MAX_TOKENS(800)는 문맥 4096 토큰 기준
      (입력 + 답변 상한이 4096 을 넘지 않게). 문맥이 더 긴 모델이면 늘려도 됨 (그때 chat.HISTORY_TURNS 도 늘릴 수 있음)
    - 넘쳤을 때: 서버에 따라 앞부분을 잘라 내거나 HTTP 400 오류 → LLMError → 대체 문구
"""
import hashlib
import json
import logging
import math
import os
import threading
import time
from typing import Iterator

import requests
from dotenv import load_dotenv
from urllib3.exceptions import ReadTimeoutError

load_dotenv()

# OpenAI 호환 API 주소 (/v1 까지. 예: http://<호스트>:<포트>/v1, Ollama 면 http://<호스트>:11434/v1)
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").rstrip("/")
# 모델마다 주소(포트)가 다른 서버(vLLM 등)용: "모델=주소,모델=주소". 여기 없는 모델은 LLM_BASE_URL
LLM_URLS = {m.strip(): u.strip().rstrip("/") for m, _, u in
            (x.partition("=") for x in os.getenv("LLM_URLS", "").split(",")) if m.strip() and u.strip()}

LLM_MODE = os.getenv("LLM_MODE", "mock")          # mock | openai
LLM_MODEL = os.getenv("LLM_MODEL", "")            # 답변 생성 모델 이름
LLM_THINK = os.getenv("LLM_THINK", "low")         # gpt-oss 추론 수준 (low|medium|high). 다른 모델에는 보내지 않음
LLM_MAX_CONCURRENCY = int(os.getenv("LLM_MAX_CONCURRENCY", "2"))
LLM_TIMEOUT = 20          # 초. 첫 답변 글자까지(동시 호출 대기 포함)의 한도이자 도중 멈춤 한도의 상한 (머리 주석 [3])
LLM_MAX_TOKENS = 800      # 답변 길이 상한 (gpt-oss 는 추론 토큰 포함). 문맥 길이와의 관계는 머리 주석 [3-1]

EMBED_MODE = os.getenv("EMBED_MODE", "mock")      # mock | openai
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
# 임베딩 서버 주소. 비우면 LLM_URLS 의 EMBED_MODEL 항목, 그것도 없으면 LLM_BASE_URL
EMBED_BASE_URL = (os.getenv("EMBED_BASE_URL", "").rstrip("/")
                  or LLM_URLS.get(EMBED_MODEL) or LLM_BASE_URL)
EMBED_BATCH = 32          # 임베딩 요청 1번에 보낼 글 수
EMBED_TIMEOUT = 60        # 임베딩 요청 1번의 타임아웃(초)
MOCK_DIM = 256            # mock 벡터 차원

_llm_slots = threading.BoundedSemaphore(LLM_MAX_CONCURRENCY)
log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """LLM·임베딩 서버 호출 실패. 호출부(chat.py)가 대체 문구로 바꿈."""
    pass


def base_url(model: str) -> str:
    """모델을 서비스하는 OpenAI 호환 API 주소.

    Args:
        model: 모델 이름 (예: "gpt-oss:20b")
    Returns:
        /v1 까지의 주소. LLM_URLS 에 없으면 LLM_BASE_URL (비어 있으면 빈 글)
    """
    return LLM_URLS.get(model, LLM_BASE_URL)


def error_text(r: requests.Response) -> str:
    """오류 응답에서 사람이 읽을 메시지.

    Args:
        r: HTTP 오류 응답
    Returns:
        OpenAI 형식 {"error": {"message": ...}} 의 메시지를 우선, 없으면 본문 앞부분 (최대 300자)
    """
    try:
        err = r.json().get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        if msg:
            return str(msg)[:300]
    except ValueError:
        pass
    return r.text[:300]


class LLMTimeout(LLMError):
    """첫 답변 글자 대기 또는 도중 멈춤이 LLM_TIMEOUT 을 넘음."""
    pass


# ---------- 답변 생성 ----------

def model_name() -> str:
    """로그(messages.model)에 남길 모델 이름."""
    return "mock" if LLM_MODE == "mock" else LLM_MODEL


def chat(messages: list[dict]) -> Iterator[str]:
    """답변을 조각으로 스트리밍함. LLM 호출은 이 함수 하나로만 함.

    LLM_MODE=mock 이면 가짜 답변. 동시 호출 제한·타임아웃은 머리 주석 [3].

    Args:
        messages: [{"role": "system"|"user"|"assistant", "content": "..."}]
    Yields:
        답변 글자 조각 (gpt-oss 의 추론 조각은 빼고 답변만)
    Raises:
        LLMTimeout: 동시 호출 자리 대기 포함 LLM_TIMEOUT 안에 첫 글자가 안 오거나, 도중에 응답이 멈춤
        LLMError: 그 밖의 실패 (설정 누락, 연결 실패, HTTP 오류, 빈 답변 등). 어느 쪽이든 호출부가 대체 문구로 바꿈
    """
    deadline = time.monotonic() + LLM_TIMEOUT
    if not _llm_slots.acquire(timeout=LLM_TIMEOUT):
        raise LLMTimeout(f"동시 호출 {LLM_MAX_CONCURRENCY}개가 {LLM_TIMEOUT}초 동안 모두 사용 중")
    try:
        if LLM_MODE == "mock":
            yield from _mock_chat(messages)
        else:
            yield from _server_chat(messages, deadline)
    finally:
        _llm_slots.release()


def _server_chat(messages: list[dict], deadline: float) -> Iterator[str]:
    """OpenAI 호환 /chat/completions 스트리밍 호출. deadline 은 첫 답변 글자 마감 시각(time.monotonic 기준)."""
    url = base_url(LLM_MODEL)
    if not url or not LLM_MODEL:
        raise LLMError("LLM_BASE_URL, LLM_MODEL 을 .env 에 지정하세요")

    payload = {
        "model": LLM_MODEL,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},     # 마지막 조각에 입력·출력 토큰 수
        "temperature": 0.2,
        "max_tokens": LLM_MAX_TOKENS,                   # gpt-oss 는 추론 토큰 포함
    }
    if LLM_THINK and LLM_MODEL.startswith("gpt-oss"):
        payload["reasoning_effort"] = LLM_THINK         # Ollama 의 think 와 같은 뜻 (low|medium|high)

    wait = max(deadline - time.monotonic(), 1)
    try:
        r = requests.post(f"{url}/chat/completions", json=payload, stream=True,
                          timeout=(5, wait))          # (연결, 응답 대기)
    except requests.Timeout as e:
        raise LLMTimeout(f"{LLM_TIMEOUT}초 안에 응답 없음") from e
    except requests.RequestException as e:
        raise LLMError(f"LLM 요청 실패: {e}") from e

    with r:
        if r.status_code != 200:
            # 서버 문맥(입력+출력)을 넘으면 400. Ollama 처럼 앞부분을 잘라 주지 않음
            raise LLMError(f"LLM 오류 ({r.status_code}): {error_text(r)}")
        started = False
        finish = None
        usage: dict = {}
        try:
            for line in r.iter_lines():
                # gpt-oss 는 답변 전에 추론(reasoning)을 흘려보내므로 줄은 오는데 답변 글자는 없을 수 있음
                if not started and time.monotonic() > deadline:
                    raise LLMTimeout(f"{LLM_TIMEOUT}초 안에 답변 첫 글자가 오지 않음")
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                chunk = json.loads(data)
                if chunk.get("error"):
                    raise LLMError(f"LLM 오류: {chunk['error']}")
                usage = chunk.get("usage") or usage
                for choice in chunk.get("choices") or []:
                    content = (choice.get("delta") or {}).get("content")
                    if content:
                        started = True
                        yield content
                    finish = choice.get("finish_reason") or finish
        except requests.RequestException as e:
            # 스트리밍 중 읽기 타임아웃은 requests 가 ConnectionError 로 감싸서 올림
            if e.args and isinstance(e.args[0], ReadTimeoutError):
                raise LLMTimeout(f"응답이 {LLM_TIMEOUT}초 넘게 멈춤") from e
            raise LLMError(f"응답 도중 연결이 끊김: {e}") from e
        log.info("LLM %s: 입력 %s토큰, 출력 %s토큰 (%s)", LLM_MODEL,
                 usage.get("prompt_tokens"), usage.get("completion_tokens"), finish)
        if not started:
            raise LLMError("빈 답변 (추론만 하고 길이 상한에 걸렸을 수 있음)")


def _mock_chat(messages: list[dict]) -> Iterator[str]:
    """서버 없이 화면·흐름을 개발하기 위한 가짜 답변. 단어 단위로 조금씩 흘려보냄."""
    question = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    answer = (f"[mock 답변] \"{question[:40]}\" 에 대한 가짜 응답이에요. "
              f"실제 답변은 LLM_MODE=openai 에서 확인하세요.")
    for i, word in enumerate(answer.split(" ")):
        time.sleep(0.03)
        yield word if i == 0 else " " + word


# ---------- 임베딩 ----------

def embed_model_name() -> str:
    """컬렉션·FAQ 에 기록할 임베딩 이름 (mock 이면 "mock"). mock 벡터와 실제 벡터가 섞였는지 확인하는 데 씀."""
    return "mock" if EMBED_MODE == "mock" else EMBED_MODEL


def embed(texts: list[str]) -> list[list[float]]:
    """텍스트 목록 → 벡터 목록 (입력 순서 그대로).

    EMBED_MODE=mock 이면 가짜 벡터. 서버 호출은 EMBED_BATCH 개씩 나눠 함.

    Args:
        texts: 임베딩할 글 목록
    Returns:
        벡터 목록
    Raises:
        LLMError: 주소 누락, 요청 실패, HTTP 오류
    """
    if EMBED_MODE == "mock":
        return [_mock_vector(t) for t in texts]
    if not EMBED_BASE_URL:
        raise LLMError("EMBED_BASE_URL(또는 LLM_BASE_URL) 이 비어 있습니다 (.env 확인)")

    vectors = []
    for i in range(0, len(texts), EMBED_BATCH):
        batch = texts[i:i + EMBED_BATCH]
        try:
            r = requests.post(f"{EMBED_BASE_URL}/embeddings",
                              json={"model": EMBED_MODEL, "input": batch},
                              timeout=EMBED_TIMEOUT)
        except requests.RequestException as e:
            raise LLMError(f"임베딩 요청 실패 ({EMBED_BASE_URL}): {e}") from e
        if r.status_code != 200:
            raise LLMError(f"임베딩 실패 ({r.status_code}): {error_text(r)}")
        rows = sorted(r.json()["data"], key=lambda d: d["index"])
        vectors.extend(row["embedding"] for row in rows)
    return vectors


def _mock_vector(text: str) -> list[float]:
    """글자 bigram 을 해시해 만든 가짜 벡터. 겹치는 글자가 많을수록 비슷해짐.

    파이썬 hash() 는 실행할 때마다 값이 달라지므로 md5 를 씀.
    """
    v = [0.0] * MOCK_DIM
    s = "".join(text.split())
    for a, b in zip(s, s[1:]):
        v[int(hashlib.md5((a + b).encode()).hexdigest(), 16) % MOCK_DIM] += 1.0
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]
