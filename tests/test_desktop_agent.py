"""내 PC 용 CV 에이전트 — 가짜 LLM + 진짜 시스템(MCP) + 가짜/진짜 브라우저로 시험한다."""

from __future__ import annotations

import json
import sys
import urllib.parse
import threading
import time
import urllib.request
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desktop"))

from cvagent.agent import Agent  # noqa: E402
from cvagent.browser import Browser, CaptchaError, PageResult  # noqa: E402
from cvagent.config import Config  # noqa: E402
from cvagent.mcp import MCPClient  # noqa: E402
from cvagent.web import make_server  # noqa: E402

from cvtool.config import settings  # noqa: E402
from cvtool.schemas import CVRecord  # noqa: E402


def _부름(_도구, **인자):
    return {"id": f"c{_도구}", "type": "function",
            "function": {"name": _도구, "arguments": json.dumps(인자, ensure_ascii=False)}}


class 가짜LLM:
    """정해 둔 답을 차례로 돌려준다. 받은 요청을 남긴다."""

    def __init__(self, 답들, 오류=None):
        self.답들, self.받은것, self.오류 = list(답들), [], 오류

    def __call__(self, request: httpx.Request) -> httpx.Response:
        본문 = json.loads(request.content)
        self.받은것.append(본문)
        if self.오류:
            return httpx.Response(400, text=self.오류)
        msg = self.답들.pop(0)
        return httpx.Response(200, json={"choices": [{"message": msg, "finish_reason": "stop"}]})


class 가짜브라우저:
    visible = False

    def __init__(self, 캡차=False):
        self.검색, self.캡차 = [], 캡차

    def search(self, q):
        self.검색.append(q)
        if self.캡차:
            raise CaptchaError("https://www.google.com/sorry/index")
        return PageResult(url="https://www.google.com/search?q=x", title=f"{q} - Google",
                          text="AI 개요: ICML 은 머신러닝 최우수 학회입니다.",
                          links=[{"title": "ICML", "url": "https://icml.cc"}])

    def open(self, url):
        return self.search(url)


@pytest.fixture
def 시스템(web_client):
    settings.바꾸기({"agent_api": True})
    if not hasattr(web_client, "_데스크톱토큰"):
        web_client._데스크톱토큰 = web_client.module.auth.create_token("데스크톱시험")
    mcp = MCPClient(web_client.base_url, web_client._데스크톱토큰)
    mcp.start()
    web_client.module.store.save(CVRecord(지원자_ID="DK1", 한글_이름="홍데스크", 영문_이름="Desk Hong",
                                          이메일="desk@example.com"))
    yield mcp
    settings._덮어씀.clear()


def _에이전트(mcp, 답들, 브라우저=None, 오류=None, **설정):
    cfg = Config(llm_base_url="http://llm/v1", system_token="x", **설정)
    llm = 가짜LLM(답들, 오류)
    a = Agent(cfg, mcp, 브라우저 or 가짜브라우저(), http=httpx.Client(transport=httpx.MockTransport(llm)))
    return a, llm


def _종류(a):
    return [e["type"] for e in a.events]


def test_시스템_도구를_불러_답한다(시스템):
    assert len(시스템.tools) > 70 and 시스템.read_only("candidates_search") and not 시스템.read_only("venue_list_save")
    a, llm = _에이전트(시스템, [
        {"content": "", "tool_calls": [_부름("candidates_search", 검색어="데스크")]},
        {"content": "홍데스크 1명입니다."}])
    a.run("데스크 찾아줘")
    assert a.events[-2]["type"] == "assistant" and a.events[-2]["text"] == "홍데스크 1명입니다."
    도구결과 = [m for m in a.messages if m["role"] == "tool"][0]["content"]
    assert "DK1" in 도구결과
    # 모델에게 시스템 도구 + 브라우저 도구를 다 준다 · 시스템 설명서가 프롬프트에 들어간다
    이름들 = {t["function"]["name"] for t in llm.받은것[0]["tools"]}
    assert {"web_search", "open_page", "venue_list_save", "privacy_check"} <= 이름들
    assert "사내 코워크" in llm.받은것[0]["messages"][0]["content"]
    assert llm.받은것[0]["chat_template_kwargs"] == {"enable_thinking": True}


def test_고치는_도구는_확인을_받는다(시스템, web_client):
    reg = web_client.module.registry
    a, _ = _에이전트(시스템, [
        {"content": "", "tool_calls": [_부름("venue_list_save", 항목=[{"이름": "데스크학회", "등급": "우수"}])]},
        {"content": "넣었습니다."},
        {"content": "", "tool_calls": [_부름("venue_list_remove", 이름="데스크학회")]},
        {"content": "안 뺐습니다."}])
    t = threading.Thread(target=a.run, args=("데스크학회 우수로 넣어줘",))
    t.start()
    for _ in range(100):
        확인 = [e for e in a.events if e["type"] == "approval"]
        if 확인:
            break
        time.sleep(0.05)
    assert 확인 and not any(x["이름"] == "데스크학회" for x in reg.우수목록())    # 확인 전엔 안 함
    assert a.decide(확인[0]["id"], True)
    t.join(10)
    assert any(x["이름"] == "데스크학회" for x in reg.우수목록())
    assert any(e["type"] == "changed" for e in a.events)        # 시스템 화면에 «새로고침» 을 띄울 신호
    # 거절하면 실행하지 않는다
    t = threading.Thread(target=a.run, args=("빼줘",))
    t.start()
    for _ in range(100):
        확인 = [e for e in a.events if e["type"] == "approval" and e["tool"] == "venue_list_remove"]
        if 확인:
            break
        time.sleep(0.05)
    a.decide(확인[0]["id"], False)
    t.join(10)
    assert any(x["이름"] == "데스크학회" for x in reg.우수목록())
    assert "거절" in [m for m in a.messages if m["role"] == "tool"][-1]["content"]
    reg.우수_지우기(next(x["id"] for x in reg.우수목록() if x["이름"] == "데스크학회"))


def test_보기만_하는_부름은_확인_없이(시스템):
    a, _ = _에이전트(시스템, [
        {"content": "", "tool_calls": [_부름("candidate_rep_papers", 지원자_ID="DK1")]},
        {"content": "끝"}])
    a.run("논문 보여줘")
    assert "approval" not in _종류(a)


def test_웹_검색은_개인정보를_막는다(시스템):
    a, _ = _에이전트(시스템, [
        {"content": "", "tool_calls": [_부름("web_search", query="홍데스크 KAIST 논문")]},
        {"content": "", "tool_calls": [_부름("web_search", query="desk@example.com")]},
        {"content": "", "tool_calls": [_부름("web_search", query="ICML 학회 등급")]},
        {"content": "ICML 은 최우수입니다. 근거: https://icml.cc"}])
    a.run("찾아줘")
    막힘 = [e for e in a.events if e["type"] == "blocked"]
    assert [e["hits"] for e in 막힘] == [["이메일"]]                  # 이메일 · 전화는 늘 막는다
    assert a.browser.검색 == ["홍데스크 KAIST 논문", "ICML 학회 등급"]  # 이름은 설정이 허용(기본)하면 된다
    페이지 = [e for e in a.events if e["type"] == "page"][0]
    assert 페이지["links"][0]["url"] == "https://icml.cc"
    assert "AI 개요" in [m for m in a.messages if m["role"] == "tool"][-1]["content"]


def test_캡차면_사람에게_알린다(시스템):
    a, _ = _에이전트(시스템, [
        {"content": "", "tool_calls": [_부름("web_search", query="ICML")]},
        {"content": "확인을 부탁드립니다."}], 브라우저=가짜브라우저(캡차=True))
    a.run("ICML 찾아줘")
    assert "captcha" in _종류(a)


def test_도구_호출이_꺼진_서버면_고치는_법을_알려준다(시스템):
    a, _ = _에이전트(시스템, [], 오류='"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser')
    a.run("아무거나")
    오류 = [e for e in a.events if e["type"] == "error"][0]["text"]
    assert "--enable-auto-tool-choice" in 오류


def test_시스템과_도우미가_한_화면으로_열린다(시스템, web_client):
    """CV 에이전트 주소로 들어가면 시스템 화면이 그대로 나오고, 모든 화면에 AI 도우미 패널이 붙는다."""
    from http.cookiejar import CookieJar

    a, llm = _에이전트(시스템, [{"content": "이 지원자는 홍데스크입니다."}])
    서버, 열쇠 = make_server(a, 가짜브라우저(), 0, web_client.base_url)
    threading.Thread(target=서버.serve_forever, daemon=True).start()
    주소 = f"http://127.0.0.1:{서버.server_address[1]}"
    브 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    try:
        with pytest.raises(urllib.error.HTTPError):
            브.open(주소 + "/__agent/chat")                         # 열쇠 쿠키 없이는 안 열림
        with pytest.raises(urllib.error.HTTPError):
            브.open(주소 + "/__agent/start?k=wrong")
        첫화면 = 브.open(f"{주소}/__agent/start?k={열쇠}").read().decode()   # → /ai → 로그인 화면
        assert "/__agent/panel.js" in 첫화면                        # 시스템 화면에 패널이 붙는다
        브.open(urllib.request.Request(주소 + "/login", data=urllib.parse.urlencode(
            {"userid": "admin", "password": "pw1234"}).encode()))
        ai = 브.open(주소 + "/ai").read().decode()
        assert "오른쪽 <b>AI 도우미</b> 패널" in ai and "/__agent/panel.js" in ai
        assert "홍데스크" in 브.open(주소 + "/candidate?id=DK1").read().decode()
        assert "내 PC 의 AI 도우미로 열기" in web_client.get("/ai")    # 서버 주소로 바로 들어오면 안내
        assert "AI 도우미" in 브.open(주소 + "/__agent/chat?embed=1").read().decode()

        def api(path, body=None, 헤더=True):
            req = urllib.request.Request(주소 + "/__agent" + path,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json",
                                                  **({"X-CVAgent": "1"} if 헤더 else {})})
            return json.loads(브.open(req).read())

        with pytest.raises(urllib.error.HTTPError):
            api("/api/events?after=0", 헤더=False)                 # 사용자 정의 헤더 없이는 거절
        assert api("/api/send", {"text": "이 사람 누구야?", "context": {
            "path": "/candidate?id=DK1", "title": "지원자 홍데스크", "heading": "홍데스크"}})["ok"]
        for _ in range(100):
            if any(e["type"] == "assistant" for e in a.events):
                break
            time.sleep(0.05)
        사건 = api("/api/events?after=0")["events"]
        assert any(e["type"] == "user" and e["text"] == "이 사람 누구야?" for e in 사건)
        보낸말 = llm.받은것[0]["messages"][-1]["content"]
        assert "[지금 보고 있는 화면]" in 보낸말 and "/candidate?id=DK1" in 보낸말
    finally:
        서버.shutdown()


def test_검색어에서_말하지_않은_연도를_뺀다(시스템):
    from cvagent.agent import 검색어_다듬기

    assert 검색어_다듬기("Nature Communications impact factor 2024", ["IF 찾아줘"], 올해=2026) == (
        "Nature Communications impact factor", ["2024"])
    assert 검색어_다듬기("ICML 2023 accepted papers", ["ICML 2023 논문 수"], 올해=2026)[1] == []
    # 시스템 자료(도구 결과)에 나온 연도 · 올해와 작년은 남긴다
    assert 검색어_다듬기("ICLR 2022 oral", ['{"논문": [{"제출처": "ICLR", "연도": "2022"}]}'], 올해=2026)[1] == []
    assert 검색어_다듬기("JCR 2025 impact factor", ["IF"], 올해=2026)[1] == []
    a, llm = _에이전트(시스템, [
        {"content": "", "tool_calls": [_부름("web_search", query="Nature Communications 임팩트 팩터 2024년")]},
        {"content": "찾았습니다."}])
    a.run("Nature Communications 임팩트 팩터 찾아줘")
    assert a.browser.검색 == ["Nature Communications 임팩트 팩터"]
    assert "오늘 날짜는" in llm.받은것[0]["messages"][0]["content"]


# --- 진짜 브라우저 (화면 없는 크로미움, 가짜 구글) -----------------------------------------
@pytest.mark.skipif(not Path("/opt/pw-browsers/chromium").exists(), reason="크로미움 없음")
def test_진짜_브라우저로_검색창에_쳐서_찾는다(tmp_path):
    pytest.importorskip("playwright")
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    (tmp_path / "home").write_text(
        "<html><body><form action='/search'><textarea name='q'></textarea></form>"
        "<script>document.querySelector('textarea').addEventListener('keydown',e=>{"
        "if(e.key==='Enter'){e.preventDefault();e.target.form.submit();}})</script></body></html>",
        encoding="utf-8")
    (tmp_path / "search").write_text(
        "<html><body><nav>메뉴</nav><div id='rcnt'><div>AI 개요<br>NeurIPS 는 최상위 학회다</div>"
        "<a href='https://neurips.cc'><h3>NeurIPS 공식</h3></a></div></body></html>", encoding="utf-8")
    (tmp_path / "sorry").mkdir()
    (tmp_path / "sorry" / "index.html").write_text("<html><body>unusual traffic</body></html>", encoding="utf-8")
    받은검색어 = []

    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(tmp_path), **k)

        def do_GET(self):
            if self.path.startswith("/search"):
                받은검색어.append(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q"))
                self.path = "/search"
            return super().do_GET()

        def log_message(self, *a):
            pass

        def guess_type(self, path):
            return "text/html; charset=utf-8"

    서버 = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=서버.serve_forever, daemon=True).start()
    주소 = f"http://127.0.0.1:{서버.server_address[1]}"
    cfg = Config(browser="chromium", browser_path="/opt/pw-browsers/chromium", browser_mode="headless",
                 search_home=주소 + "/home", profile_dir=tmp_path / "profile")
    b = Browser(cfg)
    try:
        r = b.search("NeurIPS 학회")
        assert 받은검색어 == [["NeurIPS 학회"]]                     # 첫 화면 검색창에 쳐서 보냈다
        assert "NeurIPS 는 최상위 학회다" in r.text and "메뉴" not in r.text
        assert r.links == [{"title": "NeurIPS 공식", "url": "https://neurips.cc/"}]
        assert r.shot.startswith("data:image/jpeg;base64,")
        b.search("두 번째")                                         # 결과 화면에서 다시 첫 화면으로
        assert 받은검색어[-1] == ["두 번째"]
        cfg.search_home = 주소 + "/sorry/index.html"
        with pytest.raises(CaptchaError):
            b.search("x")
        assert "unusual traffic" in b.open(주소 + "/sorry/index.html").text
    finally:
        b.close()
        서버.shutdown()


def test_읽기전용_표시는_있는_도구만():
    import os
    import tempfile

    os.environ.setdefault("CVTOOL_DATA_DIR", tempfile.mkdtemp())
    from cvtool.web.agent_tools import 도구들, 읽기전용

    assert 읽기전용 <= set(도구들)


def test_지어낸_주소는_열지_않는다(시스템):
    a, _ = _에이전트(시스템, [
        {"content": "", "tool_calls": [_부름("open_page", url="https://routify-file-proxy-sg.oss-ap-southeast-1.aliyuncs.com/x")]},
        {"content": "", "tool_calls": [_부름("web_search", query="ICML 학회")]},
        {"content": "", "tool_calls": [_부름("open_page", url="https://icml.cc/")]},
        {"content": "", "tool_calls": [_부름("open_page", url="https://example.org/given")]},
        {"content": "끝"}])
    a.run("https://example.org/given 도 봐줘")
    막힘 = [e for e in a.events if e["type"] == "blocked"]
    assert len(막힘) == 1 and "aliyuncs" in 막힘[0]["text"]
    assert a.browser.검색 == ["ICML 학회", "https://icml.cc/", "https://example.org/given"]


def test_이름_검색은_운영_설정으로_끈다(시스템):
    settings.바꾸기({"agent_web_names": False})
    a, _ = _에이전트(시스템, [
        {"content": "", "tool_calls": [_부름("web_search", query="홍데스크 KAIST 논문")]},
        {"content": "끝"}])
    a.run("찾아줘")
    assert [e["hits"] for e in a.events if e["type"] == "blocked"] == [["지원자 이름"]]
    assert a.browser.검색 == []
