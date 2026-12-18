"""설정 — 내 PC 의 설정 파일에서 읽는다 (비밀값은 여기에만 둔다).

찾는 순서: 환경변수 CVAGENT_CONFIG 가 가리키는 파일 → 현재 폴더의 cvagent.env →
~/.cvagent/cvagent.env. 파일은 `이름=값` 줄들이고, 같은 이름의 환경변수가 있으면 그게 이긴다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

#: 앱이 쓰는 폴더 (브라우저 프로필 · 기록)
HOME = Path(os.environ.get("CVAGENT_HOME") or (Path.home() / ".cvagent"))


def _설정파일() -> Path | None:
    for p in (os.environ.get("CVAGENT_CONFIG"), "cvagent.env", HOME / "cvagent.env"):
        if p and Path(p).is_file():
            return Path(p)
    return None


def _읽기(p: Path | None) -> dict[str, str]:
    값 = {}
    if p is None:
        return 값
    for 줄 in p.read_text(encoding="utf-8").splitlines():
        줄 = 줄.strip()
        if not 줄 or 줄.startswith("#") or "=" not in 줄:
            continue
        k, v = 줄.split("=", 1)
        값[k.strip()] = v.strip().strip('"').strip("'")
    return 값


def _참(v: str) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    #: 사내 LLM 서버 (OpenAI 호환) — vLLM 에 도구 호출 옵션이 켜져 있어야 한다
    llm_base_url: str = "http://localhost:8000/v1"
    llm_model: str = "thinkingcap"
    llm_api_key: str = "EMPTY"
    llm_timeout: float = 600.0
    llm_max_tokens: int = 8192
    llm_temperature: float = 0.6
    #: 생각(thinking) 켜기 — 도구를 고르는 일은 켜는 쪽이 정확하다
    thinking: bool = True
    #: 지원자 관리 시스템 주소와 사내 코워크 연결에서 발급한 토큰
    system_url: str = "http://localhost:8600"
    system_token: str = ""
    #: msedge · chrome · chromium (chromium 은 `playwright install chromium` 필요)
    browser: str = "msedge"
    #: 브라우저 실행 파일을 직접 줄 때 (보통 비워 둔다)
    browser_path: str = ""
    #: 처음에 브라우저 창을 보이게 띄울지 (평소엔 화면 밖)
    show_browser: bool = False
    #: offscreen(기본: 진짜 창을 화면 밖에) · headless(화면 없는 브라우저 — 구글이 로봇으로 잘 의심함)
    browser_mode: str = "offscreen"
    #: 검색은 늘 이 첫 화면의 검색창에서 시작한다
    search_home: str = "https://www.google.com/?hl=ko"
    #: 구글 결과 화면이 뜬 뒤 AI 개요가 채워지기를 기다리는 초
    overview_wait: float = 5.0
    port: int = 8765
    #: 한 번의 요청에서 도구를 부르는 최대 횟수
    max_steps: int = 60
    #: 대화가 이 글자 수를 넘으면 오래된 도구 결과부터 줄인다 (LLM 서버의 --max-model-len 에 맞춘다)
    history_chars: int = 90000
    #: 한 번의 요청에서 브라우저를 쓰는(검색 · 열기 · 누르기 …) 최대 횟수
    max_browser_actions: int = 25
    #: 예약 작업을 이 PC 에서 실행 (켜져 있는 동안 1분마다 확인)
    schedules: bool = True
    #: 고치는 도구를 사람 확인 없이 바로 실행 (기본은 확인)
    auto_approve: bool = False
    #: 스킬 스크립트(skill_run)를 돌리는 파이썬 (비우면 이 앱을 돌리는 파이썬) · 한 번에 돌리는 최대 초
    skill_python: str = ""
    script_timeout: float = 120.0
    profile_dir: Path = field(default_factory=lambda: HOME / "browser-profile")
    #: 스킬 스크립트가 만든 파일을 두는 곳
    outputs_dir: Path = field(default_factory=lambda: HOME / "outputs")

    @classmethod
    def load(cls) -> "Config":
        파일 = _설정파일()
        값 = {**_읽기(파일), **{k: v for k, v in os.environ.items() if k.startswith("CVAGENT_")}}

        def g(이름: str, 기본):
            return 값.get("CVAGENT_" + 이름.upper(), 기본)

        c = cls()
        for 이름 in ("llm_base_url", "llm_model", "llm_api_key", "system_url", "system_token",
                   "browser", "browser_path", "browser_mode", "search_home", "skill_python"):
            setattr(c, 이름, str(g(이름, getattr(c, 이름))))
        for 이름 in ("llm_timeout", "llm_temperature", "overview_wait", "script_timeout"):
            setattr(c, 이름, float(g(이름, getattr(c, 이름))))
        for 이름 in ("llm_max_tokens", "port", "max_steps", "max_browser_actions", "history_chars"):
            setattr(c, 이름, int(g(이름, getattr(c, 이름))))
        for 이름 in ("thinking", "show_browser", "auto_approve", "schedules"):
            setattr(c, 이름, _참(g(이름, "1" if getattr(c, 이름) else "0")))
        if g("profile_dir", ""):
            c.profile_dir = Path(g("profile_dir", ""))
        if g("outputs_dir", ""):
            c.outputs_dir = Path(g("outputs_dir", ""))
        c.llm_base_url = c.llm_base_url.rstrip("/")
        c.system_url = c.system_url.rstrip("/")
        c.파일 = 파일
        return c

    def 빠진것(self) -> list[str]:
        """시작하려면 꼭 있어야 하는데 비어 있는 설정."""
        return [n for n, v in (("CVAGENT_SYSTEM_TOKEN", self.system_token),
                               ("CVAGENT_LLM_BASE_URL", self.llm_base_url),
                               ("CVAGENT_SYSTEM_URL", self.system_url)) if not v]
