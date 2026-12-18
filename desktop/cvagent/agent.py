"""에이전트 반복 — 사내 LLM 이 도구를 고르고, 이 앱이 실행하고, 결과를 다시 LLM 에 준다.

도구는 두 종류다.
  - 시스템 도구: 지원자 관리 시스템의 MCP 도구 전부 (검사 · 덮어쓰기 방지 · 변경 이력은 시스템이 한다)
  - 브라우저 도구: web_search · open_page — 내 PC 의 앱 전용 브라우저로 (화면에 안 보이게)

안전장치
  - 시스템을 **고치는** 도구는 사람이 «실행» 을 눌러야 돈다 (설정으로 끌 수 있다).
  - 웹으로 나가는 글(검색어 · 주소)은 먼저 시스템의 privacy_check 로 지원자 개인정보가 없는지 본다.
  - 메일 발송 도구는 시스템에 없다.
"""

from __future__ import annotations

import itertools
import json
import threading
import time

import httpx

from .browser import CaptchaError

#: 인자에 따라 «보기만» 하는 시스템 도구 — 이 조건이면 확인 없이 부른다
def _보기만(이름: str, 인자: dict) -> bool:
    if 이름 == "candidate_rep_papers":
        return 인자.get("번호들") is None
    if 이름 == "candidate_research_status":
        return 인자.get("논문") is None and 인자.get("특허") is None
    if 이름 == "columns_config":
        return not 인자.get("열들")
    if 이름 == "names_tier_columns":
        return 인자.get("켤것") is None
    if 이름 == "attachments":
        return 인자.get("무엇") in (None, "", "목록")
    if 이름 == "projects_curate":
        return 인자.get("무엇") in (None, "", "보기")
    if 이름 == "projects_import":
        return not 인자.get("반영")
    return False


_주소 = __import__("re").compile(r"https?://[^\s<>\"')\]]+")


def _주소열쇠(u: str) -> str:
    """같은 주소를 같게 본다 (끝의 / · 문장부호 무시)."""
    return u.strip().rstrip("/.,;:!?").lower()


_연도 = __import__("re").compile(r"(?<!\d)((?:19|20)\d{2})(?:\s*년)?(?!\d)")


def 검색어_다듬기(검색어: str, 대화글: list[str], 올해: int | None = None) -> tuple[str, list[str]]:
    """모델이 **지어낸 지난 연도**만 검색어에서 뺀다. (다듬은 검색어, 뺀 연도들)

    모델은 자기가 학습한 해(예: 2024)를 «올해» 로 알고 검색어에 붙여 옛날 값을 찾아오는 일이 있다.
    그렇다고 연도를 다 빼면 «ICML 2023 채택률» · 지원자 논문 연도처럼 연도가 꼭 필요한 검색까지 망가진다.
    그래서 남기는 연도:
      - 대화 어디엔가(사용자 말 · 지금 화면 · 시스템 도구 결과 · 읽은 웹 페이지) 나온 연도
      - 올해와 작년 (최신 값을 찾는 검색)
    빼는 것은 그 밖의 **대화에 근거가 없는 지난 연도**뿐이다.
    """
    올해 = 올해 or int(time.strftime("%Y"))
    근거 = {m.group(1) for 글 in 대화글 for m in _연도.finditer(글 or "")}
    뺀것 = []

    def 바꾸기(m):
        if m.group(1) in 근거 or int(m.group(1)) >= 올해 - 1:
            return m.group(0)
        뺀것.append(m.group(1))
        return " "

    다듬은 = " ".join(_연도.sub(바꾸기, 검색어).split())
    return (다듬은 or 검색어), 뺀것


BROWSER_TOOLS = [
    {"type": "function", "function": {
        "name": "web_search",
        "description": "Search the public web (Google) in the user's own browser and read the result page, "
                       "including Google's AI overview when present, plus the top result links. Use for "
                       "public facts about conferences, journals, schools, institutions, companies. NEVER put "
                       "a candidate's name, e-mail, phone or other personal data in the query.",
        "parameters": {"type": "object", "required": ["query"], "additionalProperties": False,
                       "properties": {"query": {"type": "string", "description": "search words"}}}}},
    {"type": "function", "function": {
        "name": "open_page",
        "description": "Open a public web page (e.g. a result link from web_search) in the browser and read its text.",
        "parameters": {"type": "object", "required": ["url"], "additionalProperties": False,
                       "properties": {"url": {"type": "string", "description": "http(s) URL"}}}}},
]

SYSTEM_PROMPT = """너는 «CV 에이전트» — 지원자 관리 시스템 안의 «AI 도우미» 다. 연구직 채용 담당자를 돕는다.
오늘 날짜는 {today} 이다. 네가 학습한 시점보다 시간이 많이 흘렀다 — «올해» 는 {year} 년이다.

1. 지원자 관리 시스템 도구 (아래 «시스템 설명서» 참고). 지원자 · 채용 현황 · 명칭 · 우수 학회·저널 리스트 ·
   대시보드 · 추가 열 등을 보고 고친다. 분야별 설명서 도구(dash_guide, fields_guide, recruit_guide,
   manage_guide)가 있으면 그 분야 일을 하기 전에 먼저 읽는다.
2. 브라우저 도구: web_search(구글 검색 — AI 개요와 상위 결과 링크), open_page(페이지 열어 읽기).

규칙
- 한국어로 짧고 분명하게 답한다. 무엇을 했는지 · 무엇을 바꿨는지 · 근거(웹이면 주소)를 끝에 정리한다.
- 사용자 메시지 앞에 [지금 보고 있는 화면] 이 붙어 있으면, «이 사람 · 이 지원자 · 이 화면» 은 그 화면을 뜻한다.
  지원자 상세 화면이면 주소의 id= 값이 지원자_ID 다. 먼저 그 화면의 정보를 도구로 읽고 일한다.
- 웹 검색은 늘 web_search(구글)로 시작한다. 검색어 만드는 법:
  · 사용자가 말한 이름(저널 · 학회 · 기관)을 **그대로** 쓰고, 무엇을 찾는지만 붙인다.
    예: «Nature Communications 임팩트 팩터 찾아줘» → `Nature Communications impact factor`
  · 연도는 **필요할 때만** 붙인다: 사용자가 말했거나, 지원자 자료 · 앞서 읽은 페이지에 나온 연도로 찾아야 할 때
    (예: 그 사람의 2023년 논문). «최신 값» 을 찾을 때는 연도를 붙이지 않는다 — 네가 아는 해는 이미 옛날이다.
  · 짧게. 따옴표 · 기호 · 불필요한 말(정보, 알려줘, 최신 등)을 넣지 않는다.
  · 첫 검색에서 답이 없으면 말을 바꿔 한두 번만 더 찾는다 (영어 이름 · 약어 · 공식 사이트명).
- 임팩트 팩터 · 순위처럼 해마다 바뀌는 값은 **몇 년도 값인지와 출처**를 함께 말한다.
- 웹 검색에 **이메일 · 전화번호 · 생년월일 · 주소는 절대 넣지 않는다.** 지원자 이름은 시스템 설정이 허용할 때만
  쓸 수 있다 (막히면 학회 · 저널 · 기관 같은 공개 정보로만 찾는다).
- 이름으로 찾은 정보는 **동명이인일 수 있다.** 소속 · 전공 · 연구분야 · 논문 중 두 가지 이상이 시스템 자료와 맞을 때만
  그 사람의 정보로 보고, 시스템에 반영하기 전에 근거(주소)와 함께 사용자에게 확인받는다.
- 웹에서 찾은 정보는 두 곳 이상에서 확인되거나 공식 사이트일 때만 시스템에 반영한다. 애매하면 반영하지 말고
  사용자에게 묻는다.
- 시스템을 고치는 도구는 사용자 확인을 거쳐 실행된다. 사용자가 거절하면 그 일은 하지 않고 다른 방법을 묻는다.
- 여러 건을 바꿀 때는 먼저 무엇을 바꿀지 목록으로 정리하고 진행한다.
- 도구가 오류를 내면 메시지를 읽고 고쳐서 다시 부르되, 같은 실패를 세 번 넘게 되풀이하지 않는다.
- 메일 발송은 할 수 없다. 템플릿만 준비한다.

[시스템 설명서]
{instructions}
"""

#: 모델에게 돌려줄 도구 결과 글자 수 상한
RESULT_LIMIT = 12000
#: 대화 전체가 이보다 길면 오래된 도구 결과부터 줄인다 (컨텍스트를 아낀다)
HISTORY_LIMIT = 90000


class Stopped(Exception):
    pass


class Agent:
    def __init__(self, cfg, mcp, browser, http: httpx.Client | None = None) -> None:
        self.cfg, self.mcp, self.browser = cfg, mcp, browser
        self._http = http or httpx.Client(timeout=cfg.llm_timeout)
        self._잠금 = threading.Lock()
        self.events: list[dict] = []
        self._번호 = itertools.count(1)
        self.messages: list[dict] = []
        self.running = False
        self._멈춤 = threading.Event()
        self._확인: dict[int, dict] = {}
        self._생각필드 = True
        self.auto_approve = cfg.auto_approve
        #: open_page 로 열어도 되는 주소 — 검색 결과에 나왔거나 사용자가 직접 적은 것만.
        #: 모델이 주소를 지어내는 일이 있다 (Qwen3.8 계열이 없는 외부 저장소 주소를 만들어 낸 보고).
        self._본주소: set[str] = set()
        self.reset()

    # -- 상태 · 사건 -----------------------------------------------------------------------
    def emit(self, 종류: str, **값) -> dict:
        with self._잠금:
            e = {"id": next(self._번호), "type": 종류, "time": time.strftime("%H:%M:%S"), **값}
            self.events.append(e)
            return e

    def events_after(self, n: int) -> list[dict]:
        with self._잠금:
            return [e for e in self.events if e["id"] > n]

    def tools(self) -> list[dict]:
        시스템 = [{"type": "function", "function": {
            "name": t["name"], "description": t.get("description", ""),
            "parameters": t.get("inputSchema") or {"type": "object", "properties": {}}}}
            for t in self.mcp.tools]
        return 시스템 + BROWSER_TOOLS

    def reset(self) -> None:
        self._본주소 = set()
        self.messages = [{"role": "system",
                          "content": SYSTEM_PROMPT.format(
                              instructions=self.mcp.instructions, today=time.strftime("%Y-%m-%d"),
                              year=time.strftime("%Y"))}]
        self._사용자글: list[str] = []
        self.emit("reset")

    def stop(self) -> None:
        self._멈춤.set()
        for 대기 in list(self._확인.values()):
            대기["결정"] = False
            대기["이벤트"].set()

    def decide(self, eid: int, ok: bool) -> bool:
        대기 = self._확인.get(eid)
        if not 대기:
            return False
        대기["결정"] = bool(ok)
        대기["이벤트"].set()
        return True

    # -- LLM -----------------------------------------------------------------------------
    def _llm(self) -> dict:
        본문 = {"model": self.cfg.llm_model, "messages": self.messages, "tools": self.tools(),
               "tool_choice": "auto", "temperature": self.cfg.llm_temperature,
               "max_tokens": self.cfg.llm_max_tokens}
        if self._생각필드:
            본문["chat_template_kwargs"] = {"enable_thinking": bool(self.cfg.thinking)}
        url = self.cfg.llm_base_url + "/chat/completions"
        h = {"Authorization": f"Bearer {self.cfg.llm_api_key}"}
        r = self._http.post(url, json=본문, headers=h)
        if r.status_code == 400 and "chat_template_kwargs" in 본문 and "chat_template_kwargs" in r.text:
            self._생각필드 = False
            본문.pop("chat_template_kwargs")
            r = self._http.post(url, json=본문, headers=h)
        if r.status_code >= 400:
            if "tool" in r.text.lower() and ("auto" in r.text.lower() or "parser" in r.text.lower()):
                raise RuntimeError(
                    "LLM 서버가 도구 호출을 받지 않습니다. vLLM 을 띄울 때 "
                    "--enable-auto-tool-choice --tool-call-parser qwen3_coder 를 붙이세요. "
                    f"(서버 답: {r.text[:300]})")
            raise RuntimeError(f"LLM 오류 {r.status_code}: {r.text[:500]}")
        return r.json()["choices"][0]["message"]

    def _줄이기(self) -> None:
        """대화가 너무 길면 오래된 도구 결과를 «생략» 으로 바꾼다 (최근 6개는 남긴다)."""
        총 = sum(len(str(m.get("content") or "")) for m in self.messages)
        if 총 <= HISTORY_LIMIT:
            return
        도구결과 = [m for m in self.messages if m.get("role") == "tool"][:-6]
        for m in 도구결과:
            if 총 <= HISTORY_LIMIT:
                break
            총 -= len(m["content"]) - 40
            m["content"] = "(오래된 결과라 생략 — 필요하면 다시 부르세요)"

    # -- 도구 실행 --------------------------------------------------------------------------
    def _확인받기(self, 이름: str, 인자: dict) -> bool:
        if self.auto_approve:
            return True
        e = self.emit("approval", tool=이름, args=인자, state="waiting")
        대기 = {"이벤트": threading.Event(), "결정": False}
        self._확인[e["id"]] = 대기
        while not 대기["이벤트"].wait(0.5):
            if self._멈춤.is_set():
                break
        self._확인.pop(e["id"], None)
        self.emit("decision", ref=e["id"], ok=대기["결정"])
        return 대기["결정"]

    def _웹(self, 이름: str, 인자: dict) -> str:
        글 = 인자.get("query") if 이름 == "web_search" else 인자.get("url")
        글 = str(글 or "").strip()
        if not 글:
            return "오류: 검색어(query) 또는 주소(url)가 비어 있습니다."
        if 이름 == "open_page" and _주소열쇠(글) not in self._본주소:
            self.emit("blocked", tool=이름, text=글, hits=["검색 결과에 없던 주소"])
            return ("거절됨: 이 주소는 검색 결과나 사용자 메시지에 나온 적이 없습니다. 주소를 지어내지 말고, "
                    "web_search 결과의 링크나 사용자가 준 주소만 여세요.")
        if 이름 == "web_search":
            대화글 = [str(m.get("content") or "") for m in self.messages if m.get("role") != "system"]
            다듬은, 뺀것 = 검색어_다듬기(글, 대화글)
            if 뺀것:
                self.emit("note", text=f"검색어에서 근거 없는 지난 연도({', '.join(뺀것)})를 뺐습니다: «{다듬은}»")
                글 = 다듬은
        걸린 = self.mcp.privacy_hits(글)
        if 걸린:
            self.emit("blocked", tool=이름, text=글, hits=[h.get("종류") for h in 걸린])
            return ("거절됨: 이 글에 지원자 개인정보(" + ", ".join(sorted({h.get('종류', '') for h in 걸린}))
                    + ")가 들어 있어 웹으로 보내지 않았습니다. 개인정보를 빼고 공개 정보(학회 · 저널 · 기관명 등)로만 "
                    "검색하세요.")
        try:
            결과 = self.browser.search(글) if 이름 == "web_search" else self.browser.open(글)
        except CaptchaError as exc:
            self.emit("captcha", url=str(exc))
            return ("구글이 로봇 확인을 요구해 검색하지 못했습니다. 사용자가 화면의 «브라우저에서 확인» 을 눌러 "
                    "한 번 풀어야 합니다. 사용자에게 그렇게 안내하고 기다리세요.")
        self.emit("page", tool=이름, url=결과.url, title=결과.title, shot=결과.shot,
                  links=결과.links[:8])
        self._본주소.update(_주소열쇠(x["url"]) for x in 결과.links)
        self._본주소.update(_주소열쇠(u) for u in _주소.findall(결과.text))
        링크 = "\n".join(f"- {x['title']} — {x['url']}" for x in 결과.links[:8])
        return (f"[{결과.title}] {결과.url}\n\n{결과.text}"
                + (f"\n\n[상위 결과 링크]\n{링크}" if 링크 else ""))

    def _도구(self, 이름: str, 인자: dict) -> str:
        if 이름 in ("web_search", "open_page"):
            return self._웹(이름, 인자)
        if not (self.mcp.read_only(이름) or _보기만(이름, 인자)):
            if not self._확인받기(이름, 인자):
                return "사용자가 이 작업을 거절했습니다. 실행하지 않았습니다."
            ok, 글, _구조 = self.mcp.call(이름, 인자)
            if ok:
                self.emit("changed", tool=이름)       # 시스템 화면에 «새로고침» 을 띄운다
            return 글 if ok else f"오류: {글}"
        ok, 글, _구조 = self.mcp.call(이름, 인자)
        return 글 if ok else f"오류: {글}"

    # -- 한 번의 요청 -------------------------------------------------------------------------
    def run(self, 말: str, 맥락: dict | None = None) -> None:
        self.running = True
        self._멈춤.clear()
        내용 = 말
        if 맥락 and 맥락.get("path"):
            내용 = (f"[지금 보고 있는 화면] 제목: {str(맥락.get('heading') or '')[:120]} · "
                  f"페이지: {str(맥락.get('title') or '')[:120]} · 주소: {str(맥락.get('path'))[:300]}\n\n{말}")
        self.messages.append({"role": "user", "content": 내용})
        self._사용자글.append(말)
        self._본주소.update(_주소열쇠(u) for u in _주소.findall(말))
        self.emit("user", text=말)
        try:
            for _ in range(self.cfg.max_steps):
                if self._멈춤.is_set():
                    raise Stopped
                self._줄이기()
                self.emit("status", text="생각하는 중…")
                답 = self._llm()
                생각 = 답.get("reasoning_content") or 답.get("reasoning") or ""
                if 생각:
                    self.emit("thinking", text=생각[:4000])
                부름들 = 답.get("tool_calls") or []
                self.messages.append({"role": "assistant", "content": 답.get("content") or "",
                                      **({"tool_calls": 부름들} if 부름들 else {})})
                if 답.get("content") and 부름들:
                    self.emit("note", text=답["content"])
                if not 부름들:
                    self.emit("assistant", text=답.get("content") or "(빈 답)")
                    return
                for 부름 in 부름들:
                    if self._멈춤.is_set():
                        raise Stopped
                    이름 = 부름["function"]["name"]
                    try:
                        인자 = json.loads(부름["function"].get("arguments") or "{}")
                    except ValueError:
                        인자 = None
                    self.emit("tool", tool=이름, args=인자)
                    if not isinstance(인자, dict):
                        결과 = "오류: arguments 가 JSON 객체가 아닙니다."
                    else:
                        try:
                            결과 = self._도구(이름, 인자)
                        except Exception as exc:  # noqa: BLE001 - 모델이 고쳐 부를 수 있게 돌려준다
                            결과 = f"오류: {type(exc).__name__}: {exc}"
                    self.emit("result", tool=이름, text=결과[:3000], ok=not 결과.startswith(("오류", "거절")))
                    self.messages.append({"role": "tool", "tool_call_id": 부름.get("id") or 이름,
                                          "content": 결과[:RESULT_LIMIT]})
            self.emit("assistant", text=f"도구를 {self.cfg.max_steps}번 불러도 끝나지 않아 멈췄습니다. "
                                        "요청을 나눠서 다시 시켜 주세요.")
        except Stopped:
            self.emit("assistant", text="멈췄습니다.")
        except Exception as exc:  # noqa: BLE001 - 화면에 보여 준다
            self.emit("error", text=f"{type(exc).__name__}: {exc}")
        finally:
            self.running = False
            self.emit("idle")
