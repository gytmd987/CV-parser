"""CV 에이전트 실행: python -m cvagent  (desktop 폴더에서)"""

from __future__ import annotations

import sys
import webbrowser

from .agent import Agent
from .browser import Browser
from .config import Config
from .mcp import MCPClient, MCPError
from .scheduler import 예약실행기
from .web import make_server


def main() -> int:
    cfg = Config.load()
    빠진 = cfg.빠진것()
    if 빠진:
        print("설정이 비어 있습니다: " + ", ".join(빠진))
        print("cvagent.env.example 을 cvagent.env 로 복사해 채우세요 (README.md 참고).")
        return 1
    mcp = MCPClient(cfg.system_url, cfg.system_token)
    try:
        mcp.start()
    except (MCPError, OSError, Exception) as exc:  # noqa: BLE001 - 시작 오류는 사람이 읽게
        print(f"지원자 관리 시스템에 연결하지 못했습니다 ({cfg.system_url}/mcp): {exc}")
        print("주소 · 토큰 · 시스템의 «에이전트 연결 허용» 설정을 확인하세요.")
        return 1
    print(f"시스템 연결: 도구 {len(mcp.tools)}개")
    browser = Browser(cfg)
    agent = Agent(cfg, mcp, browser)
    예약기 = 예약실행기(agent).start() if cfg.schedules else None
    서버, 열쇠 = make_server(agent, browser, cfg.port, cfg.system_url, 예약기=예약기)
    주소 = f"http://127.0.0.1:{cfg.port}/__agent/start?k={열쇠}"
    print(f"지원자 관리 시스템 + AI 어시스턴트: http://127.0.0.1:{cfg.port}/")
    print("  (처음엔 아래 주소로 열립니다 — 열쇠가 들어 있으니 남에게 보내지 마세요)")
    print(f"  {주소}")
    print("이 창을 닫으면 AI 어시스턴트가 꺼집니다. 시스템은 서버 주소로 계속 쓸 수 있습니다.")
    webbrowser.open(주소)
    try:
        서버.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if 예약기:
            예약기.stop()
        agent.stop()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
