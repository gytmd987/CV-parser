"""내 PC 에서 여는 «하나의 시스템» 화면 (127.0.0.1).

    http://127.0.0.1:8765/…           → 지원자 관리 시스템(서버) 화면을 그대로 받아 보여 준다.
                                        HTML 화면에는 오른쪽 «AI 어시스턴트» 패널을 붙인다.
    http://127.0.0.1:8765/__agent/…   → 에이전트(대화 · 확인 · 브라우저) 쪽.

그래서 사용자는 시스템을 평소처럼 쓰면서, 같은 화면 옆에서 AI 에게 일을 시킨다. AI 는 지금 보고 있는
화면(예: 어느 지원자의 상세)을 알고 일한다.

보안
  - 127.0.0.1 에만 열린다.
  - 에이전트 API 는 시작할 때 만든 열쇠를 **HttpOnly · SameSite=Strict 쿠키**로 받고, 사용자 정의
    헤더(X-CVAgent)까지 요구한다. 다른 웹사이트는 이 쿠키를 실어 보낼 수 없다.
  - 시스템 로그인 쿠키도 시스템이 준 그대로(SameSite=Strict) 이 주소에 묶인다.
"""

from __future__ import annotations

import hmac
import http.client
import json
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_정적 = Path(__file__).parent / "static"
_쿠키 = "cvagent"
#: 시스템으로 넘기지 않는 헤더 (연결마다 다른 것 · 압축 — 패널을 끼워 넣으려면 평문이 필요하다)
_안넘김 = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
          "transfer-encoding", "upgrade", "host", "accept-encoding", "content-length"}
_패널태그 = b'<script src="/__agent/panel.js" defer></script>'


def _정적파일(이름: str) -> bytes:
    return (_정적 / 이름).read_bytes()


def 패널끼우기(html: bytes) -> bytes:
    """시스템 HTML 끝에 AI 어시스턴트 패널 스크립트를 붙인다."""
    i = html.lower().rfind(b"</body>")
    return html[:i] + _패널태그 + html[i:] if i >= 0 else html + _패널태그


def make_server(agent, browser, port: int, system_url: str, key: str | None = None, 예약기=None):
    key = key or secrets.token_urlsafe(24)
    대상 = urllib.parse.urlparse(system_url)
    대상호스트 = 대상.hostname or "localhost"
    대상포트 = 대상.port or (443 if 대상.scheme == "https" else 80)

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):  # 조용히
            pass

        # -- 공통 -------------------------------------------------------------------------
        def _보내기(self, 코드: int, 몸, 종류="application/json; charset=utf-8", 헤더: dict | None = None):
            if not isinstance(몸, (bytes, bytearray)):
                몸 = json.dumps(몸, ensure_ascii=False).encode("utf-8")
            self.send_response(코드)
            self.send_header("Content-Type", 종류)
            self.send_header("Content-Length", str(len(몸)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (헤더 or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(몸)

        def _쿠키맞나(self) -> bool:
            for 조각 in self.headers.get("Cookie", "").split(";"):
                k, _, v = 조각.strip().partition("=")
                if k == _쿠키 and hmac.compare_digest(v, key):
                    return True
            return False

        def _api허용(self) -> bool:
            return self._쿠키맞나() and self.headers.get("X-CVAgent") == "1"

        def _본문(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n) if n else b""

        def _json(self) -> dict:
            try:
                d = json.loads(self._본문() or b"{}")
            except ValueError:
                d = {}
            return d if isinstance(d, dict) else {}

        # -- 요청 나누기 -----------------------------------------------------------------------
        def do_GET(self):
            self._나누기("GET")

        def do_POST(self):
            self._나누기("POST")

        def do_HEAD(self):
            self._나누기("HEAD")

        def _나누기(self, 방법: str):
            u = urllib.parse.urlparse(self.path)
            if u.path.startswith("/__agent/"):
                return self._에이전트(방법, u)
            return self._시스템(방법)

        # -- 에이전트 쪽 -----------------------------------------------------------------------
        def _에이전트(self, 방법: str, u):
            q = urllib.parse.parse_qs(u.query)
            경로 = u.path[len("/__agent"):]
            if 경로 == "/start":
                if not hmac.compare_digest((q.get("k") or [""])[0], key):
                    return self._보내기(403, "앱이 연 주소 그대로 들어오세요.".encode(), "text/plain; charset=utf-8")
                self.send_response(303)
                self.send_header("Set-Cookie", f"{_쿠키}={key}; HttpOnly; Path=/; SameSite=Strict")
                self.send_header("Location", "/ai")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if 경로 == "/panel.js":
                return self._보내기(200, _정적파일("panel.js"), "text/javascript; charset=utf-8")
            if not self._쿠키맞나():
                return self._보내기(403, "CV 에이전트를 켠 뒤 열린 주소로 들어오세요.".encode(),
                                  "text/plain; charset=utf-8")
            if 경로 == "/chat" and 방법 == "GET":
                return self._보내기(200, _정적파일("index.html"), "text/html; charset=utf-8",
                                  {"Content-Security-Policy": "frame-ancestors 'self'"})
            if not self._api허용():
                return self._보내기(403, {"error": "열쇠가 없습니다"})
            if 경로 == "/api/events" and 방법 == "GET":
                n = int((q.get("after") or ["0"])[0] or 0)
                return self._보내기(200, {"events": agent.events_after(n), "running": agent.running,
                                         "running_what": agent.running_what, "conv": agent.지금.키,
                                         "conv_id": agent.지금.cid, "conv_title": agent.지금.제목,
                                         "browser_visible": browser.visible, "auto_approve": agent.auto_approve})
            if 경로 == "/api/convs" and 방법 == "GET":
                try:
                    목록 = agent.대화목록()
                except Exception as exc:  # noqa: BLE001
                    return self._보내기(502, {"error": f"대화 목록을 못 읽었습니다: {exc}"})
                return self._보내기(200, {"convs": 목록, "current": agent.지금.cid})
            if 경로 == "/api/unread" and 방법 == "GET":
                try:
                    n = sum(1 for c in agent.대화목록() if not c.get("읽음", 1))
                except Exception:  # noqa: BLE001
                    n = 0
                return self._보내기(200, {"n": n, "running": agent.running, "running_what": agent.running_what})
            if 경로 == "/api/schedules" and 방법 == "GET":
                ok, 글, 구조 = agent.mcp.call("schedule_list", {})
                if not ok:
                    return self._보내기(502, {"error": 글})
                return self._보내기(200, {"schedules": (구조 or {}).get("예약") or [],
                                         "enabled": 예약기 is not None,
                                         "error": getattr(예약기, "마지막오류", "")})
            if 방법 != "POST":
                return self._보내기(404, {"error": "없는 주소"})
            d = self._json()
            if 경로 in ("/api/conv/open", "/api/conv/delete"):
                if agent.running and agent.활성 is agent.지금:
                    return self._보내기(409, {"error": "하던 일을 멈춘 뒤에 다른 대화로 옮기세요"})
                try:
                    (agent.열기 if 경로.endswith("open") else agent.지우기)(int(d.get("id") or 0))
                except Exception as exc:  # noqa: BLE001
                    return self._보내기(400, {"error": str(exc)})
                return self._보내기(200, {"ok": True})
            if 경로 in ("/api/schedule/save", "/api/schedule/delete"):
                도구 = "schedule_save" if 경로.endswith("save") else "schedule_delete"
                인자 = {k: d[k] for k in ("id", "이름", "할일", "주기", "켜짐", "고치기") if k in d and d[k] not in (None, "")}
                ok, 글, 구조 = agent.mcp.call(도구, 인자)
                return self._보내기(200 if ok else 400, 구조 if ok else {"error": 글})
            if 경로 == "/api/schedule/run":
                if 예약기 is None:
                    return self._보내기(400, {"error": "이 PC 에서는 예약 실행이 꺼져 있습니다 (CVAGENT_SCHEDULES)"})
                ok, 글, 구조 = agent.mcp.call("schedule_list", {})
                예약 = next((x for x in (구조 or {}).get("예약") or [] if x["id"] == d.get("id")), None) if ok else None
                if 예약 is None:
                    return self._보내기(404, {"error": "없는 예약입니다"})
                import time as _t
                if not 예약기.실행(예약, _t.strftime("%Y-%m-%d %H:%M")):
                    return self._보내기(409, {"error": "하던 일이 끝난 뒤에 다시 누르세요"})
                return self._보내기(200, {"ok": True})
            if 경로 == "/api/send":
                글 = str(d.get("text") or "").strip()
                if not 글:
                    return self._보내기(400, {"error": "할 말을 적어 주세요"})
                if not agent.차지("대화"):
                    무엇 = agent.running_what
                    return self._보내기(409, {"error": f"{무엇} 실행 중입니다 — 끝난 뒤에 보내세요"
                                             if 무엇.startswith("예약") else
                                             "아직 하던 일이 있습니다 (멈추기를 누르거나 기다리세요)"})
                맥락 = d.get("context") if isinstance(d.get("context"), dict) else None
                threading.Thread(target=agent.run, args=(글, 맥락), daemon=True).start()
                return self._보내기(200, {"ok": True})
            if 경로 == "/api/approve":
                return self._보내기(200, {"ok": agent.decide(int(d.get("id") or 0), bool(d.get("ok")))})
            if 경로 == "/api/stop":
                agent.stop()
                return self._보내기(200, {"ok": True})
            if 경로 == "/api/reset":
                if agent.running and agent.활성 is agent.지금:
                    return self._보내기(409, {"error": "하던 일을 멈춘 뒤에 새 대화를 시작하세요"})
                agent.reset()
                return self._보내기(200, {"ok": True})
            if 경로 == "/api/browser":
                try:
                    browser.set_visible(bool(d.get("visible")), str(d.get("url") or ""))
                except Exception as exc:  # noqa: BLE001
                    return self._보내기(500, {"error": f"{type(exc).__name__}: {exc}"})
                return self._보내기(200, {"ok": True, "visible": browser.visible})
            if 경로 == "/api/settings":
                if "auto_approve" in d:
                    agent.auto_approve = bool(d["auto_approve"])
                return self._보내기(200, {"ok": True, "auto_approve": agent.auto_approve})
            return self._보내기(404, {"error": "없는 주소"})

        # -- 시스템 쪽 (그대로 전달) -----------------------------------------------------------
        def _시스템(self, 방법: str):
            몸 = self._본문() if 방법 == "POST" else b""
            헤더 = {k: v for k, v in self.headers.items() if k.lower() not in _안넘김}
            헤더["Host"] = 대상.netloc
            헤더["X-CVAgent-Proxy"] = "1"
            if 몸:
                헤더["Content-Length"] = str(len(몸))
            연결 = (http.client.HTTPSConnection if 대상.scheme == "https" else http.client.HTTPConnection)(
                대상호스트, 대상포트, timeout=300)
            try:
                연결.request(방법, self.path, body=몸 or None, headers=헤더)
                답 = 연결.getresponse()
                받은 = 답.read()
            except OSError as exc:
                return self._보내기(502, f"지원자 관리 시스템({system_url})에 닿지 못했습니다: {exc}".encode(),
                                  "text/plain; charset=utf-8")
            finally:
                연결.close()
            종류 = 답.getheader("Content-Type", "")
            if 방법 == "GET" and 답.status == 200 and 종류.startswith("text/html"):
                받은 = 패널끼우기(받은)
            self.send_response(답.status, 답.reason)
            for k, v in 답.getheaders():
                kl = k.lower()
                if kl in _안넘김:
                    continue
                if kl == "location" and v.startswith(system_url):
                    v = v[len(system_url):] or "/"
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(받은)))
            self.end_headers()
            if 방법 != "HEAD":
                self.wfile.write(받은)

    서버 = ThreadingHTTPServer(("127.0.0.1", port), H)
    서버.daemon_threads = True
    return 서버, key

