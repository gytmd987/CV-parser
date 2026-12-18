"""앱 전용 브라우저 — 내 PC 의 Edge 를 **화면에 안 보이게** 띄워 검색하고 페이지를 읽는다.

- 내가 쓰는 브라우저와 따로 노는 전용 프로필(~/.cvagent/browser-profile)을 쓴다. 로그인 · 쿠키가
  여기에 남아서 구글이 «처음 보는 로봇» 으로 덜 본다.
- 구글이 로봇 확인(캡차)을 띄우면 창을 보이게 다시 띄워 사람이 한 번 풀게 하고, 다시 숨긴다.
- Playwright 객체는 만든 스레드에서만 써야 해서, 브라우저 일은 전부 이 클래스의 전용 스레드가 한다.
"""

from __future__ import annotations

import base64
import queue
import threading
import urllib.parse
from dataclasses import dataclass

#: 모델에게 줄 페이지 글자 수 상한 (컨텍스트를 아낀다)
TEXT_LIMIT = 12000


class CaptchaError(RuntimeError):
    """구글이 로봇 확인을 요구한다. 사람이 브라우저 창에서 한 번 풀어야 한다."""


@dataclass
class PageResult:
    url: str
    title: str
    text: str
    links: list[dict]
    shot: str = ""          # data:image/jpeg;base64,... (화면 표시용)


_본문JS = """() => {
  const 메인 = document.querySelector('#rcnt') || document.querySelector('[role=main]')
             || document.querySelector('main') || document.body;
  return (메인 ? 메인.innerText : document.body.innerText) || '';
}"""

_링크JS = """() => {
  const 본것 = new Set(); const 나온것 = [];
  for (const h of document.querySelectorAll('a h3')) {
    const a = h.closest('a'); if (!a || !a.href || 본것.has(a.href)) continue;
    본것.add(a.href); 나온것.push({title: h.innerText.trim(), url: a.href});
    if (나온것.length >= 10) break;
  }
  return 나온것;
}"""


def _캡차인가(url: str, 글: str) -> bool:
    낮춤 = (글 or "")[:3000].lower()
    return ("/sorry/" in url or "unusual traffic" in 낮춤 or "로봇이 아닙니다" in 글[:3000]
            or "비정상적인 트래픽" in 글[:3000] or "recaptcha" in 낮춤)


class Browser:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.visible = bool(cfg.show_browser)
        self._일 = queue.Queue()
        self._ctx = None
        self._pw = None
        self._스레드 = threading.Thread(target=self._돌기, name="cvagent-browser", daemon=True)
        self._스레드.start()

    # -- 전용 스레드 --------------------------------------------------------------------
    def _돌기(self) -> None:
        while True:
            함수, 인자, 답 = self._일.get()
            try:
                답.put((True, 함수(*인자)))
            except BaseException as exc:  # noqa: BLE001 - 부른 쪽에 그대로 돌려준다
                답.put((False, exc))

    def _시켜(self, 함수, *인자, 기다림: float = 180):
        답: queue.Queue = queue.Queue()
        self._일.put((함수, 인자, 답))
        ok, 값 = 답.get(timeout=기다림)
        if not ok:
            raise 값
        return 값

    def _열기(self):
        if self._ctx is not None:
            return self._ctx
        from playwright.sync_api import sync_playwright

        self._pw = self._pw or sync_playwright().start()
        self.cfg.profile_dir.mkdir(parents=True, exist_ok=True)
        인자 = dict(user_data_dir=str(self.cfg.profile_dir), headless=not self.visible,
                  viewport={"width": 1280, "height": 900}, locale="ko-KR")
        if self.cfg.browser_path:
            인자["executable_path"] = self.cfg.browser_path
        elif self.cfg.browser in ("msedge", "chrome"):
            인자["channel"] = self.cfg.browser
        self._ctx = self._pw.chromium.launch_persistent_context(**인자)
        return self._ctx

    def _닫기(self) -> None:
        if self._ctx is not None:
            try:
                self._ctx.close()
            except Exception:  # noqa: BLE001
                pass
            self._ctx = None

    def _페이지(self):
        ctx = self._열기()
        return ctx.pages[0] if ctx.pages else ctx.new_page()

    def _읽기(self, 주소: str, 검색: bool) -> PageResult:
        pg = self._페이지()
        pg.goto(주소, wait_until="domcontentloaded", timeout=45000)
        try:
            pg.wait_for_load_state("networkidle", timeout=6000 if 검색 else 8000)
        except Exception:  # noqa: BLE001 - 계속 불러오는 페이지도 있다
            pass
        if 검색:
            # AI 개요는 늦게 채워진다 — 조금 더 기다린다
            pg.wait_for_timeout(2500)
        글 = (pg.evaluate(_본문JS) if 검색 else pg.inner_text("body")) or ""
        if 검색 and _캡차인가(pg.url, 글):
            raise CaptchaError(pg.url)
        링크 = pg.evaluate(_링크JS) if 검색 else []
        try:
            사진 = pg.screenshot(type="jpeg", quality=45, full_page=False)
            사진 = "data:image/jpeg;base64," + base64.b64encode(사진).decode()
        except Exception:  # noqa: BLE001
            사진 = ""
        글 = "\n".join(줄.rstrip() for 줄 in 글.splitlines() if 줄.strip())
        return PageResult(url=pg.url, title=pg.title(), text=글[:TEXT_LIMIT], links=링크, shot=사진)

    def _보이기(self, 보임: bool, 주소: str = "") -> None:
        if 보임 == self.visible and self._ctx is not None:
            return
        self._닫기()
        self.visible = 보임
        if 보임:
            pg = self._페이지()
            if 주소:
                pg.goto(주소, wait_until="domcontentloaded", timeout=45000)

    # -- 밖에서 부르는 것 ------------------------------------------------------------------
    def search(self, 검색어: str) -> PageResult:
        return self._시켜(self._읽기, self.cfg.search_url.format(q=urllib.parse.quote_plus(검색어)), True)

    def open(self, 주소: str) -> PageResult:
        if not 주소.startswith(("http://", "https://")):
            raise ValueError("http(s) 주소만 열 수 있습니다.")
        return self._시켜(self._읽기, 주소, False)

    def set_visible(self, 보임: bool, 주소: str = "") -> None:
        """창을 보이게(로봇 확인 · 시연) 또는 숨기게 다시 띄운다. 프로필은 그대로라 쿠키가 남는다."""
        self._시켜(self._보이기, 보임, 주소)

    def close(self) -> None:
        try:
            self._시켜(self._닫기, 기다림=20)
        except Exception:  # noqa: BLE001
            pass
