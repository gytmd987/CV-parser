"""내 PC 에서만 열리는 대화 화면 (127.0.0.1). 표준 라이브러리 http.server 로 띄운다.

다른 웹사이트가 이 주소로 요청을 보내 에이전트를 부리지 못하게, 시작할 때 만든 비밀 열쇠를
화면 주소(?k=…)와 모든 API 요청(X-Key 헤더)에 요구한다.
"""

from __future__ import annotations

import hmac
import json
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

화면 = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")


def make_server(agent, browser, port: int, key: str | None = None):
    key = key or secrets.token_urlsafe(24)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # 조용히
            pass

        def _보내기(self, 코드: int, 몸, 종류="application/json; charset=utf-8"):
            if not isinstance(몸, (bytes, bytearray)):
                몸 = json.dumps(몸, ensure_ascii=False).encode("utf-8")
            self.send_response(코드)
            self.send_header("Content-Type", 종류)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(몸)

        def _열쇠맞나(self) -> bool:
            return hmac.compare_digest(self.headers.get("X-Key", ""), key)

        def _본문(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                d = {}
            return d if isinstance(d, dict) else {}

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            if u.path == "/":
                if not hmac.compare_digest((q.get("k") or [""])[0], key):
                    return self._보내기(403, "앱이 연 주소 그대로 들어오세요 (주소 끝에 ?k=… 가 있어야 합니다).".encode(),
                                      "text/plain; charset=utf-8")
                return self._보내기(200, 화면.replace("__KEY__", key).encode("utf-8"),
                                  "text/html; charset=utf-8")
            if not self._열쇠맞나():
                return self._보내기(403, {"error": "열쇠가 없습니다"})
            if u.path == "/api/events":
                n = int((q.get("after") or ["0"])[0] or 0)
                return self._보내기(200, {"events": agent.events_after(n), "running": agent.running,
                                         "browser_visible": browser.visible,
                                         "auto_approve": agent.auto_approve})
            return self._보내기(404, {"error": "없는 주소"})

        def do_POST(self):
            if not self._열쇠맞나():
                return self._보내기(403, {"error": "열쇠가 없습니다"})
            d = self._본문()
            p = urllib.parse.urlparse(self.path).path
            if p == "/api/send":
                글 = str(d.get("text") or "").strip()
                if not 글:
                    return self._보내기(400, {"error": "할 말을 적어 주세요"})
                if agent.running:
                    return self._보내기(409, {"error": "아직 하던 일이 있습니다 (멈추기를 누르거나 기다리세요)"})
                agent.running = True
                threading.Thread(target=agent.run, args=(글,), daemon=True).start()
                return self._보내기(200, {"ok": True})
            if p == "/api/approve":
                return self._보내기(200, {"ok": agent.decide(int(d.get("id") or 0), bool(d.get("ok")))})
            if p == "/api/stop":
                agent.stop()
                return self._보내기(200, {"ok": True})
            if p == "/api/reset":
                if agent.running:
                    return self._보내기(409, {"error": "하던 일을 멈춘 뒤에 새 대화를 시작하세요"})
                agent.reset()
                return self._보내기(200, {"ok": True})
            if p == "/api/browser":
                try:
                    browser.set_visible(bool(d.get("visible")), str(d.get("url") or ""))
                except Exception as exc:  # noqa: BLE001
                    return self._보내기(500, {"error": f"{type(exc).__name__}: {exc}"})
                return self._보내기(200, {"ok": True, "visible": browser.visible})
            if p == "/api/settings":
                if "auto_approve" in d:
                    agent.auto_approve = bool(d["auto_approve"])
                return self._보내기(200, {"ok": True, "auto_approve": agent.auto_approve})
            return self._보내기(404, {"error": "없는 주소"})

    서버 = ThreadingHTTPServer(("127.0.0.1", port), H)
    return 서버, key
