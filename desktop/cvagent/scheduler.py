"""예약 작업 — 이 프로그램이 켜져 있는 동안 1분마다 시스템에 저장된 내 예약을 보고, 때가 된 것을 실행한다.

    매일 · 평일 · 매주(요일) · 간격(몇 시간마다)
    - 하던 일이 있으면 기다렸다가 다음 확인 때 한다.
    - PC 가 꺼져 있어 놓친 것은 6시간 안이면 켜졌을 때 한 번 하고, 그보다 오래면 건너뛴다.
    - 실행 전에 «이 때 했음» 을 먼저 시스템에 적는다 (두 번 돌지 않게).
    - 결과는 «예약 · 이름 · 때» 대화로 저장되고 «안 읽음» 으로 표시된다.
    - 예약 실행에서는 시스템을 고치지 않는다 — 고칠 것은 «제안» 으로 남는다 (agent.py).
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta

#: 이보다 오래 놓친 예약은 건너뛴다
놓침한도 = timedelta(hours=6)
_형식 = "%Y-%m-%d %H:%M"


def 때가됐나(예약: dict, 지금: datetime) -> str | None:
    """지금 실행할 차례면 그 «때»(YYYY-MM-DD HH:MM), 아니면 None."""
    if not 예약.get("켜짐", True):
        return None
    주기 = 예약.get("주기") or {}
    마지막 = (예약.get("마지막실행") or "")[:16]
    만든때 = (예약.get("만든때") or "")[:16]
    if 주기.get("종류") == "간격":
        try:
            시간 = int(주기.get("시간"))
        except (TypeError, ValueError):
            return None
        기준 = 마지막 or 만든때
        if 기준:
            try:
                if 지금 - datetime.strptime(기준, _형식) < timedelta(hours=시간):
                    return None
            except ValueError:
                pass
        return 지금.strftime(_형식)
    try:
        시, 분 = (int(x) for x in str(주기.get("시각") or "").split(":"))
    except ValueError:
        return None
    for 며칠 in range(8):
        날 = (지금 - timedelta(days=며칠)).replace(hour=시, minute=분, second=0, microsecond=0)
        if 날 > 지금:
            continue
        if 주기.get("종류") == "평일" and 날.weekday() >= 5:
            continue
        if 주기.get("종류") == "매주" and 날.weekday() not in (주기.get("요일") or []):
            continue
        break
    else:
        return None
    if 지금 - 날 > 놓침한도:
        return None
    때 = 날.strftime(_형식)
    if (마지막 and 마지막 >= 때) or (만든때 and 만든때 > 때):
        return None
    return 때


class 예약실행기:
    def __init__(self, agent, 간격: float = 60) -> None:
        self.agent, self.간격 = agent, 간격
        self._멈춤 = threading.Event()
        self.마지막오류 = ""

    def 예약들(self) -> list[dict]:
        ok, 글, 구조 = self.agent.mcp.call("schedule_list", {})
        if not ok:
            raise RuntimeError(글)
        return (구조 or {}).get("예약") or []

    def 실행(self, 예약: dict, 때: str) -> bool:
        """하던 일이 없으면 이 예약을 지금 실행한다 (기다리지 않고 돌아온다)."""
        if not self.agent.차지(f"예약 · {예약['이름']}"):
            return False
        try:
            self.agent.mcp.call("agent_sched_mark", {"id": 예약["id"], "때": 때})
        except Exception:  # noqa: BLE001
            self.agent.running = False
            raise
        threading.Thread(target=self.agent.run_schedule, args=(예약, 때), daemon=True,
                         name="cvagent-schedule").start()
        return True

    def 한번(self, 지금: datetime | None = None) -> dict | None:
        """때가 된 예약 하나를 시작한다. 시작한 예약(없으면 None)."""
        if self.agent.running:
            return None
        지금 = 지금 or datetime.now()
        for 예약 in self.예약들():
            때 = 때가됐나(예약, 지금)
            if 때 and self.실행(예약, 때):
                return 예약
        return None

    def 돌기(self) -> None:
        while not self._멈춤.wait(self.간격):
            try:
                self.한번()
                self.마지막오류 = ""
            except Exception as exc:  # noqa: BLE001 - 다음 번에 다시 본다
                self.마지막오류 = f"{type(exc).__name__}: {exc}"

    def start(self) -> "예약실행기":
        threading.Thread(target=self.돌기, daemon=True, name="cvagent-scheduler").start()
        return self

    def stop(self) -> None:
        self._멈춤.set()
