"""지원자 관리 시스템의 MCP 서버를 부르는 작은 클라이언트 (Streamable HTTP · JSON 응답)."""

from __future__ import annotations

import itertools
import json

import httpx


class MCPError(RuntimeError):
    pass


class MCPClient:
    def __init__(self, url: str, token: str, client: httpx.Client | None = None) -> None:
        self.url = url.rstrip("/") + "/mcp"
        self._c = client or httpx.Client(timeout=120)
        self._h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        self._번호 = itertools.count(1)
        self.instructions = ""
        self.tools: list[dict] = []

    def _부름(self, 방법: str, 인자: dict | None = None) -> dict:
        r = self._c.post(self.url, headers=self._h, json={
            "jsonrpc": "2.0", "id": next(self._번호), "method": 방법, "params": 인자 or {}})
        try:
            body = r.json()
        except ValueError:
            raise MCPError(f"시스템 응답을 읽지 못했습니다 (HTTP {r.status_code}).") from None
        if "error" in body:
            raise MCPError(body["error"].get("message") or str(body["error"]))
        return body.get("result") or {}

    def start(self) -> None:
        r = self._부름("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "cvagent", "version": "1"}})
        self.instructions = r.get("instructions") or ""
        self._c.post(self.url, headers=self._h,
                     json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.tools = self._부름("tools/list").get("tools") or []

    def call(self, 이름: str, 인자: dict) -> tuple[bool, str, object]:
        """(성공, 모델에게 줄 글, 구조화된 결과)."""
        r = self._부름("tools/call", {"name": 이름, "arguments": 인자 or {}})
        글 = "\n".join(c.get("text", "") for c in r.get("content") or [] if c.get("type") == "text")
        return (not r.get("isError")), 글, r.get("structuredContent")

    def read_only(self, 이름: str) -> bool:
        t = next((t for t in self.tools if t["name"] == 이름), None)
        return bool(t and (t.get("annotations") or {}).get("readOnlyHint"))

    def privacy_hits(self, 글: str) -> list[dict]:
        """외부로 보낼 글에 지원자 개인정보가 있나 (시스템이 판정)."""
        ok, 답, 구조 = self.call("privacy_check", {"글": 글})
        if not ok:
            raise MCPError(답)
        구조 = 구조 if isinstance(구조, dict) else json.loads(답)
        return 구조.get("걸린것") or []
