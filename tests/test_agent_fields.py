"""사내 코워크 — 추가한 열 (정의는 자기 것만 · 값은 모든 추가 열 · 이전값으로 덮어쓰기 방지)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from cvtool.config import settings
from cvtool.schemas import CVRecord


@pytest.fixture
def 도구(web_client):
    c = web_client
    settings.바꾸기({"agent_api": True})
    if not hasattr(c, "_열토큰"):
        c._열토큰 = c.module.auth.create_token("열시험")

    def 부르기(_도구이름, **args):
        요청 = urllib.request.Request(
            c.base_url + "/api/agent/call",
            data=json.dumps({"tool": _도구이름, "args": args}, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {c._열토큰}"})
        try:
            with urllib.request.urlopen(요청) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    for i in range(3):
        c.module.store.save(CVRecord(지원자_ID=f"F{i}", 한글_이름=f"열사람{i}"))
    yield 부르기
    settings._덮어씀.clear()


def _됨(답):
    assert 답.get("ok"), 답
    return 답["result"]


def _안됨(답, 글):
    assert not 답.get("ok") and 글 in json.dumps(답, ensure_ascii=False), 답


def test_설명서는_에이전트만(web_client, 도구):
    assert "conflict" in _됨(도구("fields_guide"))["guide"]
    assert "fields_guide" in web_client.get("/admin/agent")
    assert "Never guess personal information" not in web_client.get("/admin/agent")


def test_열을_만들고_값을_적는다(web_client, 도구):
    store = web_client.module.store
    열 = _됨(도구("field_add", 이름="면접_일정", 유형="선택", 선택지=["예정", "완료"], 구분="채용 현황",
                표시이름="면접 일정"))["추가함"]
    assert 열["내것"] and 열["만든이"] == "agent:열시험" and 열["화면이름"] == "면접 일정"
    _안됨(도구("field_add", 이름="한글_이름"), "기본 열")
    _안됨(도구("field_add", 이름="이상한수식", 수식="=없는열+1"), "Rejected")
    답 = _됨(도구("field_values_set", 열="면접_일정", 값들=[
        {"지원자_ID": "F0", "값": "예정", "이전값": ""},
        {"지원자_ID": "F1", "값": "아무거나", "이전값": ""},           # 선택지 밖
        {"지원자_ID": "F2", "값": "완료"},                             # 이전값 없음
        {"지원자_ID": "없음", "값": "예정", "이전값": ""}]))
    assert [x["지원자_ID"] for x in 답["저장"]] == ["F0"]
    assert {x["지원자_ID"] for x in 답["실패"]} == {"F1", "F2", "없음"}
    assert store.custom_values("F0")["면접_일정"] == "예정"
    # 그사이 사람이 고쳤으면 그 사람은 건너뛴다
    store.set_custom("F0", "면접_일정", "완료")
    답 = _됨(도구("field_values_set", 열="면접_일정", 값들=[{"지원자_ID": "F0", "값": "", "이전값": "예정"}]))
    assert 답["실패"][0]["지금값"] == "완료" and store.custom_values("F0")["면접_일정"] == "완료"
    읽음 = _됨(도구("field_values_get", 열="면접_일정"))
    assert 읽음["값"] == [{"지원자_ID": "F0", "이름": "열사람0", "값": "완료"}]
    assert _됨(도구("candidate_get", 지원자_ID="F0"))["추가열"] == {"면접_일정": "완료"}
    assert any(e.사용자 == "agent:열시험" and e.항목 == "면접_일정"
               for e in web_client.module.audit.for_candidate("F0"))
    # 쓰는 선택지는 못 뺀다 · 이름을 바꾸면 값이 따라간다
    _안됨(도구("field_update", 이름="면접_일정", 선택지=["예정"]), "Rejected")
    _됨(도구("field_update", 이름="면접_일정", 새이름="면접일정", 선택지=["예정", "완료", "취소"]))
    assert store.custom_values("F0")["면접일정"] == "완료"


def test_사람이_만든_열은_정의는_못_고치고_값은_적는다(web_client, 도구):
    store = web_client.module.store
    store.add_field("추천인", 만든이="admin")
    _안됨(도구("field_update", 이름="추천인", 새이름="추천"), "only change columns you created")
    답 = _됨(도구("field_values_set", 열="추천인", 값들=[{"지원자_ID": "F1", "값": "김추천", "이전값": ""}]))
    assert 답["저장"][0]["새값"] == "김추천" and store.field("추천인")["만든이"] == "admin"
    assert not any(x["이름"] == "추천인" and x["내것"] for x in _됨(도구("fields_list"))["추가열"])
    _안됨(도구("field_values_set", 열="한글_이름", 값들=[{"지원자_ID": "F1", "값": "x", "이전값": ""}]),
         "candidate_update")


def test_수식_열은_빈칸이면_수식값을_보여준다(web_client, 도구):
    _됨(도구("field_add", 이름="이름길이표", 수식='=IF(한글_이름<>"","있음","")'))
    읽음 = _됨(도구("field_values_get", 열="이름길이표", 지원자_ID들=["F2"]))
    assert 읽음["값"][0]["값"] == "" and 읽음["값"][0]["수식값"] == "있음"
