"""AI 어시스턴트 저장소 · 도구 · 설정 화면 — 스킬(SKILL.md · zip) · 팀 메모 · 예약 · 대화."""

from __future__ import annotations

import io
import json
import urllib.request
import uuid
import zipfile

import pytest

from cvtool.assistant import AssistantStore, SKILL_읽기, SkillError, zip_읽기, 이진표, 주기확인, 파일종류
from cvtool.config import settings

from tests.test_agent import _도구, _mcp


@pytest.fixture(autouse=True)
def _설정_되돌리기():
    yield
    settings._덮어씀.clear()


SKILL = """---
name: impact-factor
description: 학회·저널의 임팩트 팩터를 찾을 때
---
# Impact factor
1. JCR 기준으로 찾는다.
"""


def _zip(파일: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, t in 파일.items():
            z.writestr(n, t)
    return b.getvalue()


def test_SKILL_md_와_zip_을_읽는다():
    s = SKILL_읽기("\ufeff" + SKILL)
    assert s == {"이름": "impact-factor", "설명": "학회·저널의 임팩트 팩터를 찾을 때",
                 "본문": "# Impact factor\n1. JCR 기준으로 찾는다."}
    assert SKILL_읽기("# 제목만\n본문")["이름"] == "제목만"
    z = zip_읽기(_zip({"if/SKILL.md": SKILL, "if/reference/jcr.md": "표", "if/scripts/run.py": "import os",
                      "if/logo.png": "x", "if/scripts/__pycache__/run.pyc": "x", "if/movie.mov": "x",
                      "__MACOSX/if/._SKILL.md": "x"}))
    assert z["이름"] == "impact-factor"
    assert z["파일"] == {"reference/jcr.md": "표", "scripts/run.py": "import os", "logo.png": 이진표 + "eA=="}
    assert z["스크립트"] == ["scripts/run.py"] and z["빠짐"] == ["movie.mov"]
    assert [파일종류(n, t) for n, t in sorted(z["파일"].items())] == ["이진", "참고", "스크립트"]
    with pytest.raises(SkillError):
        zip_읽기(_zip({"a.md": "x"}))
    with pytest.raises(SkillError):
        zip_읽기(b"not a zip")


@pytest.mark.parametrize("머리, 설명", [
    ("description: >\n  첫 줄\n  둘째 줄\n\n  새 문단\n", "첫 줄 둘째 줄\n새 문단"),
    ("description: |\n  줄1\n  줄2\n", "줄1\n줄2"),
    ("description: |-\n  - 항목: 하나\n  # 주석 아님\n", "- 항목: 하나\n# 주석 아님"),
    ("description: 이어지는\n  평범한 줄  # 주석\n", "이어지는 평범한 줄"),
    ('description: "따옴표\n  여러 줄"\n', "따옴표 여러 줄"),
    ("description: 'it''s'\r\n", "it's"),
    ("description: >-\n    깊게\n    들여씀\nmetadata:\n  version: 2\n  tags: [a, b]\n", "깊게 들여씀"),
])
def test_SKILL_머리말_여러_줄_yaml(머리, 설명):
    글 = f"---\nname: multi\n{머리}---\n본문\n".replace("\r\n---", "\n---")
    s = SKILL_읽기(글)
    assert (s["이름"], s["설명"], s["본문"]) == ("multi", 설명, "본문")


def test_SKILL_머리말_CRLF_와_빈_본문():
    s = SKILL_읽기("---\r\nname: crlf\r\ndescription: >\r\n  가\r\n  나\r\n---\r\n")
    assert (s["이름"], s["설명"], s["본문"]) == ("crlf", "가 나", "")


def test_주기확인():
    assert 주기확인({"종류": "매주", "요일": [4, "0", 9], "시각": "09:00"}) == {"종류": "매주", "요일": [0, 4], "시각": "09:00"}
    assert 주기확인({"종류": "간격", "시간": "6"}) == {"종류": "간격", "시간": 6}
    for 틀림 in ({"종류": "매일", "시각": "9시"}, {"종류": "매주", "요일": [], "시각": "09:00"},
                {"종류": "간격", "시간": 0}, {"종류": "매달"}, None):
        with pytest.raises(ValueError):
            주기확인(틀림)


def test_대화는_주인별로_따로이고_너무_크면_사건부터_버린다(tmp_path):
    a = AssistantStore(tmp_path / "a.db")
    c1 = a.save_conversation("agent:가", cid=None, 제목="첫", 메시지=[{"role": "user", "content": "안녕"}], 사건=[{"k": 1}])
    assert a.conversation("agent:나", c1) is None
    assert a.conversations("agent:나") == []
    with pytest.raises(ValueError):
        a.save_conversation("agent:나", cid=c1, 제목="x", 메시지=[], 사건=[])
    assert not a.delete_conversation("agent:나", c1)
    큰 = [{"t": "x" * 3_100_000}]
    a.save_conversation("agent:가", cid=c1, 제목="첫", 메시지=[{"role": "user"}], 사건=큰)
    assert a.conversation("agent:가", c1)["사건"] == []
    c2 = a.save_conversation("agent:가", cid=None, 제목="예약", 메시지=[], 사건=[], 예약_id=3, 읽음=False)
    assert [c["읽음"] for c in a.conversations("agent:가") if c["id"] == c2] == [0]
    a.mark_read("agent:가", c2)
    assert all(c["읽음"] for c in a.conversations("agent:가"))
    a.close()


def test_스킬_예약_도구는_MCP_로_쓰고_대화_도구는_목록에_없다(web_client):
    c = web_client
    m = c.module
    settings.바꾸기({"agent_api": True})
    토큰 = m.auth.create_token("도우미1", 만든이="admin")
    토큰2 = m.auth.create_token("도우미2", 만든이="admin")
    m.assistant.set_memo("IF 는 JCR 기준", 누가="admin")
    m.assistant.save_skill("impact-factor", "IF 찾을 때", "절차", 파일={"ref.md": "참고"})
    m.assistant.save_skill("꺼진것", "안 보임", "x", 켜짐=False)

    ctx = _도구(c, 토큰, "assistant_context")
    assert ctx["팀메모"] == "IF 는 JCR 기준" and ctx["스킬"] == [{"이름": "impact-factor", "설명": "IF 찾을 때"}]
    assert _도구(c, 토큰, "skill_get", 이름="impact-factor")["참고파일"] == ["ref.md"]
    assert _도구(c, 토큰, "skill_file", 이름="impact-factor", 파일="ref.md")["내용"] == "참고"
    m.assistant.save_skill("도구스킬", "스크립트 있음", "scripts/go.py 를 실행", 파일={
        "scripts/go.py": "print(1)", "form.xlsx": 이진표 + "AAEC", "ref.md": "참고"})
    g = _도구(c, 토큰, "skill_get", 이름="도구스킬")
    assert (g["참고파일"], g["스크립트"], g["기타파일"]) == (["ref.md"], ["scripts/go.py"], ["form.xlsx"])
    assert "skill_run" in g["알림"]
    assert "이진 파일" in _도구(c, 토큰, "skill_file", 이름="도구스킬", 파일="form.xlsx")["내용"]
    b = _도구(c, 토큰, "skill_bundle", 이름="도구스킬")
    assert b["파일"]["form.xlsx"] == {"base64": "AAEC"} and b["파일"]["scripts/go.py"] == "print(1)"
    assert SKILL_읽기(b["파일"]["SKILL.md"])["본문"] == "scripts/go.py 를 실행"
    with pytest.raises(AssertionError, match="꺼진"):
        _도구(c, 토큰, "skill_get", 이름="꺼진것")

    목록 = _mcp(c, 토큰, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1]["result"]["tools"]
    이름들 = {t["name"]: t for t in 목록}
    assert "agent_conv_save" not in 이름들 and "skill_get" in 이름들
    assert 이름들["skill_get"]["annotations"]["readOnlyHint"] and not 이름들["schedule_save"]["annotations"]["readOnlyHint"]

    r = _도구(c, 토큰, "schedule_save", 이름="주간 검토", 할일="검토 필요 정리",
             주기={"종류": "매주", "요일": [0], "시각": "09:00"})["저장"]
    assert r["고치기"]
    r2 = _도구(c, 토큰, "schedule_save", id=r["id"], 이름="주간 검토2", 할일="검토 필요 정리",
              주기={"종류": "매일", "시각": "08:30"}, 고치기=False)["저장"]
    assert (r2["id"], r2["이름"], r2["주기"]["종류"], r2["고치기"]) == (r["id"], "주간 검토2", "매일", False)
    assert _도구(c, 토큰2, "schedule_list")["예약"] == []            # 남의 예약은 안 보인다
    with pytest.raises(AssertionError, match="없는 예약"):
        _도구(c, 토큰2, "schedule_delete", id=r["id"])
    with pytest.raises(AssertionError, match="시각"):
        _도구(c, 토큰, "schedule_save", 이름="x", 할일="y", 주기={"종류": "매일", "시각": "25:00"})

    # 대화(내부 도구) — 목록에는 없어도 부를 수 있고, 주인별로 따로다
    cid = _도구(c, 토큰, "agent_conv_save", 제목="IF", 메시지=[{"role": "user", "content": "IF?"}])["id"]
    assert _도구(c, 토큰, "agent_conv_get", id=cid)["메시지"][0]["content"] == "IF?"
    with pytest.raises(AssertionError, match="없는 대화"):
        _도구(c, 토큰2, "agent_conv_get", id=cid)
    _도구(c, 토큰, "agent_sched_mark", id=r["id"], 때="2026-12-21 09:00")
    assert _도구(c, 토큰, "schedule_list")["예약"][0]["마지막실행"] == "2026-12-21 09:00"
    assert _도구(c, 토큰, "schedule_delete", id=r["id"])["지움"] == "주간 검토2"
    assert "assistant_context" in _도구(c, 토큰, "guide")["설명서"]


def _올리기(c, 파일명: str, 내용: bytes) -> str:
    경계 = uuid.uuid4().hex
    본문 = (f"--{경계}\r\nContent-Disposition: form-data; name=\"파일\"; filename=\"{파일명}\"\r\n"
          "Content-Type: application/octet-stream\r\n\r\n").encode() + 내용 + f"\r\n--{경계}--\r\n".encode()
    요청 = urllib.request.Request(c.base_url + "/admin/assistant/upload", data=본문,
                                headers={"Content-Type": f"multipart/form-data; boundary={경계}"})
    with c.opener.open(요청, timeout=20) as r:
        return r.read().decode()


def test_설정_화면에서_팀_메모와_스킬을_관리한다(web_client):
    c = web_client
    m = c.module
    assert "AI 스킬 · 팀 메모" in c.get("/admin/assistant")
    assert "href='/ai'" not in c.get("/")                     # 위 탭에는 AI 어시스턴트가 없다
    c.post("/admin/assistant/memo", 글="지원자에게 직접 연락하지 않는다")
    assert m.assistant.memo()["글"] == "지원자에게 직접 연락하지 않는다"

    글 = _올리기(c, "jcr.zip", _zip({"jcr/SKILL.md": SKILL.replace("impact-factor", "jcr-if"),
                                     "jcr/notes.txt": "메모", "jcr/run.sh": "rm -rf /"}))
    assert "«jcr-if» 을 넣었습니다" in 글 and "파일 2개 · 스크립트 1개" in 글
    s = m.assistant.skill("jcr-if")
    assert s["파일"] == {"notes.txt": "메모", "run.sh": "rm -rf /"} and "스크립트: run.sh" in s["출처"]
    assert "스크립트</span>" in c.get(f"/admin/assistant?id={s['id']}")
    assert "바꿨" in _올리기(c, "SKILL.md", SKILL.replace("impact-factor", "jcr-if").encode())
    assert "description" in _올리기(c, "SKILL.md", b"---\nname: nodesc\n---\nbody")

    c.post("/admin/assistant/skill", 이름="직접", 설명="직접 쓴 것", 본문="1. 한다")
    sid = m.assistant.skill("직접")["id"]
    c.post("/admin/assistant/skill", id=str(sid), 이름="직접", 설명="고침", 본문="2. 한다")
    assert m.assistant.skill(sid)["설명"] == "고침"
    assert "같은 이름" in c.post("/admin/assistant/skill", 이름="jcr-if", 설명="x", 본문="y")[1]
    c.post("/admin/assistant/skill/toggle", id=str(sid))
    assert not m.assistant.skill(sid)["켜짐"]
    assert "2. 한다" in c.get(f"/admin/assistant?id={sid}")
    c.post("/admin/assistant/skill/delete", id=str(sid))
    assert m.assistant.skill(sid) is None
    assert any(r.비고 == "스킬 지움" for r in m.audit.recent(30))
    json.dumps(m.assistant.skills(), ensure_ascii=False)


def test_코워크가_스킬과_팀_메모를_옮기고_고친다(web_client):
    c = web_client
    m = c.module
    settings.바꾸기({"agent_api": True})
    토큰 = m.auth.create_token("코워크옮김", 만든이="admin")
    md = ("---\nname: paper-table\ndescription: >\n  논문 목록을\n  표로 만들 때\n---\n"
          "1. scripts/make.py 를 실행한다\n")
    r = _도구(c, 토큰, "skill_save", 이름="paper-table", 파일={
        "SKILL.md": md, "scripts/make.py": "print(1)", "./ref\\jcr.md": "표",
        "form.xlsx": {"base64": "AAEC"}})
    assert r["새로만듦"] and r["저장"]["설명"] == "논문 목록을 표로 만들 때"
    assert (r["저장"]["참고파일"], r["저장"]["스크립트"], r["저장"]["기타파일"]) == (["ref/jcr.md"], ["scripts/make.py"], ["form.xlsx"])
    assert "확인함" in r["알림"]
    s = m.assistant.skill("paper-table")
    assert s["고친이"] == "agent:코워크옮김" and s["본문"] == "1. scripts/make.py 를 실행한다"
    assert s["파일"]["form.xlsx"] == 이진표 + "AAEC"

    # 나눠 보내기(합치기) · 파일 지우기 · 본문만 고치기 · 이름 바꾸기
    _도구(c, 토큰, "skill_save", 이름="paper-table", 파일={"scripts/util.py": "x = 1"})
    r = _도구(c, 토큰, "skill_save", 이름="paper-table", 본문="2. 고친 절차", 지울파일=["ref/jcr.md"],
             새이름="paper-table2")
    assert "본문" in r["바뀐것"] and any("지움 ref/jcr.md" in x for x in r["바뀐것"])
    s = m.assistant.skill("paper-table2")
    assert sorted(s["파일"]) == ["form.xlsx", "scripts/make.py", "scripts/util.py"] and s["본문"] == "2. 고친 절차"
    b = _도구(c, 토큰, "skill_bundle", 이름="paper-table2")
    assert b["에이전트가고침"] and SKILL_읽기(b["파일"]["SKILL.md"])["설명"] == "논문 목록을 표로 만들 때"

    # 틀린 것은 거절
    for 틀림, 말 in (({"../x.md": "y"}, "상대 경로"), ({"a.exe": "y"}, "형식"), ({"b.png": "글"}, "base64"),
                    ({"c.png": {"base64": "!!"}}, "base64")):
        with pytest.raises(AssertionError, match=말):
            _도구(c, 토큰, "skill_save", 이름="paper-table2", 파일=틀림)
    with pytest.raises(AssertionError, match="설명"):
        _도구(c, 토큰, "skill_save", 이름="설명없음", 본문="x")
    with pytest.raises(AssertionError, match="없는 파일"):
        _도구(c, 토큰, "skill_save", 이름="paper-table2", 지울파일=["nope.md"])

    # 끄고, 꺼진 것도 보고, 팀 메모
    _도구(c, 토큰, "skill_save", 이름="paper-table2", 켜짐=False)
    assert "paper-table2" not in [x["이름"] for x in _도구(c, 토큰, "skills_list")["스킬"]]
    assert [x["켜짐"] for x in _도구(c, 토큰, "skills_list", 꺼진것도=True)["스킬"] if x["이름"] == "paper-table2"] == [False]
    _도구(c, 토큰, "team_memo_save", 글="IF 는 JCR 기준")
    assert m.assistant.memo()["글"] == "IF 는 JCR 기준"
    assert any("에이전트가 스킬" in (r.비고 or "") for r in m.audit.recent(50))

    # 관리 화면: AI 가 고친 스크립트 표시 → 확인함
    sid = m.assistant.skill("paper-table2")["id"]
    assert "AI 수정 · 확인 필요" in c.get("/admin/assistant")
    c.post("/admin/assistant/skill/ok", id=str(sid))
    assert not m.assistant.skill(sid)["고친이"].startswith("agent:")
    assert "AI 가 고친 스크립트" not in c.get("/admin/assistant")

    # 시스템 설정으로 끄면 막힌다 · 지우기 도구는 없다
    settings.바꾸기({"agent_skill_edit": False})
    with pytest.raises(AssertionError, match="수정 허용"):
        _도구(c, 토큰, "skill_save", 이름="paper-table2", 본문="z")
    with pytest.raises(AssertionError, match="수정 허용"):
        _도구(c, 토큰, "team_memo_save", 글="z")
    목록 = {t["name"] for t in _mcp(c, 토큰, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1]["result"]["tools"]}
    assert {"skill_save", "team_memo_save"} <= 목록 and not any("delete" in n and "skill" in n for n in 목록)
    m.assistant.delete_skill(sid)
    m.assistant.set_memo("")
