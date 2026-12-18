"""AI 도우미 저장소 · 도구 · 설정 화면 — 스킬(SKILL.md · zip) · 팀 메모 · 예약 · 대화."""

from __future__ import annotations

import io
import json
import urllib.request
import uuid
import zipfile

import pytest

from cvtool.assistant import AssistantStore, SKILL_읽기, SkillError, zip_읽기, 주기확인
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
                      "if/logo.png": "x", "__MACOSX/if/._SKILL.md": "x"}))
    assert z["이름"] == "impact-factor" and z["파일"] == {"reference/jcr.md": "표"}
    assert z["실행안함"] == ["scripts/run.py"]
    with pytest.raises(SkillError):
        zip_읽기(_zip({"a.md": "x"}))
    with pytest.raises(SkillError):
        zip_읽기(b"not a zip")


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
    with pytest.raises(AssertionError, match="꺼진"):
        _도구(c, 토큰, "skill_get", 이름="꺼진것")

    목록 = _mcp(c, 토큰, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1]["result"]["tools"]
    이름들 = {t["name"]: t for t in 목록}
    assert "agent_conv_save" not in 이름들 and "skill_get" in 이름들
    assert 이름들["skill_get"]["annotations"]["readOnlyHint"] and not 이름들["schedule_save"]["annotations"]["readOnlyHint"]

    r = _도구(c, 토큰, "schedule_save", 이름="주간 검토", 할일="검토 필요 정리",
             주기={"종류": "매주", "요일": [0], "시각": "09:00"})["저장"]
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
    assert _도구(c, 토큰, "schedule_delete", id=r["id"])["지움"] == "주간 검토"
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
    assert "href='/ai'" not in c.get("/")                     # 위 탭에는 AI 도우미가 없다
    c.post("/admin/assistant/memo", 글="지원자에게 직접 연락하지 않는다")
    assert m.assistant.memo()["글"] == "지원자에게 직접 연락하지 않는다"

    글 = _올리기(c, "jcr.zip", _zip({"jcr/SKILL.md": SKILL.replace("impact-factor", "jcr-if"),
                                     "jcr/notes.txt": "메모", "jcr/run.sh": "rm -rf /"}))
    assert "«jcr-if» 을 넣었습니다" in 글 and "참고 파일 1개" in 글
    s = m.assistant.skill("jcr-if")
    assert s["파일"] == {"notes.txt": "메모"} and "run.sh" in s["출처"]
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
