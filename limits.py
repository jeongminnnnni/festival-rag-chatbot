"""요청 횟수 제한 (메모리). 최근 window 초 동안의 요청 수를 키(세션·IP)마다 셈.

서버 프로세스가 하나(waitress)라 메모리에 둠. 재시작하면 0 부터 다시 셈. 프로세스를 여러 개 띄우면 프로세스마다 따로 셈.
한도 값과 쓰는 곳은 app.py 머리 주석 [6-1].
"""
import ipaddress
import math
import threading
import time
from collections import deque

MAX_KEYS = 10_000       # 기억할 키 수. 넘으면 지난 기록만 있는 키를 지움


class Limiter:
    """키마다 최근 window 초에 limit 번까지 허용. limit 이 0 이하면 제한하지 않음."""

    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def wait(self, key: str) -> int:
        """지금 막혔으면 풀릴 때까지 남은 초(1 이상), 아니면 0. 횟수는 세지 않음."""
        with self._lock:
            return self._wait(key, time.monotonic())

    def hit(self, key: str) -> int:
        """한 번 셈. 막혔으면 남은 초를 돌려주고 세지 않음 (막힌 동안 계속 눌러도 더 길어지지 않음)."""
        with self._lock:
            now = time.monotonic()
            left = self._wait(key, now)
            if not left and self.limit > 0:
                if len(self._hits) >= MAX_KEYS:
                    self._hits = {k: d for k, d in self._hits.items() if d and d[-1] > now - self.window}
                self._hits.setdefault(key, deque()).append(now)
            return left

    def _wait(self, key: str, now: float) -> int:
        hits = self._hits.get(key)
        if not hits or self.limit <= 0:
            return 0
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        return max(1, math.ceil(hits[0] + self.window - now)) if len(hits) >= self.limit else 0


def ip_key(address: str | None) -> str:
    """제한에 쓸 IP. IPv6 는 한 사람이 주소를 많이 가질 수 있어 앞 64비트로 묶음."""
    try:
        ip = ipaddress.ip_address(address or "")
    except ValueError:
        return address or "?"
    if ip.version == 6:
        return str(ip.ipv4_mapped or ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)
