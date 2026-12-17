"""사내 코워크 — 채용 현황 · 조직 · 지원자 관리 · 표 모양 · 명칭 · 과제 다듬기 · 메일 템플릿 (발송 없음)."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request

import pytest

from cvtool.config import settings
from cvtool.recruit import 올해
from cvtool.schemas import Award, CVRecord, Paper


@pytest.fixture
def 도구(web_client):
    c = web_client
    settings.바꾸기({"agent_api": True})
    if not hasattr(c, "_관리토큰"):
        c._관리토큰 = c.module.auth.create_token("관리시험")

    def 부르기(_도구이름, **args):
        요청 = urllib.request.Request(
            c.base_url + "/api/agent/call",
            data=json.dumps({"tool": _도구이름, "args": args}, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {c._관리토큰}"})
        try:
            with urllib.request.urlopen(요청) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    yield 부르기
    settings._덮어씀.clear()


def _됨(답):
    assert 답.get("ok"), 답
    return 답["result"]


def _안됨(답, 글):
    assert not 답.get("ok") and 글 in json.dumps(답, ensure_ascii=False), 답


def test_설명서는_에이전트만(web_client, 도구):
    for 이름, 글 in (("recruit_guide", "HIRING CASE"), ("manage_guide", "You CANNOT send mail")):
        assert 글 in _됨(도구(이름))["guide"]
        assert 글 not in web_client.get("/admin/agent")
    assert not any(n.startswith("mail_send") or n == "mail_send" for n in web_client.module.도구들)


def test_채용_시작부터_단계_배정_연도까지(web_client, 도구):
    c = web_client
    c.module.store.save(CVRecord(지원자_ID="R1", 한글_이름="채용사람"))
    부서 = _됨(도구("org_update", 무엇="부서추가", 이름="소재분석"))["부서_id"]
    과제 = _됨(도구("org_update", 무엇="과제추가", 부서_id=부서, 이름="차세대 배터리"))["과제_id"]
    assert _됨(도구("recruit_start", 지원자_ID들=["R1"], 연도=올해()))["결과"][0]["결과"] == "시작함"
    목록 = _됨(도구("recruit_list"))
    assert any(x["지원자_ID"] == "R1" and x["최종상태"] == "미시작" for x in 목록["채용"])
    # 이전 값이 맞으면 저장, 틀리면 충돌로 건너뛴다
    답 = _됨(도구("recruit_update", 지원자_ID="R1", 연도=올해(), 단계={"서류 검토": "합격"},
                이전={"서류 검토": ""}, 부서_id=부서, 과제_id=과제))
    assert 답["지금"]["단계"]["서류 검토"] == "합격" and [x["항목"] for x in 답["충돌"]] == ["부서_id", "과제_id"]
    답 = _됨(도구("recruit_update", 지원자_ID="R1", 연도=올해(), 부서_id=부서, 과제_id=과제,
                이전={"부서_id": None, "과제_id": None}, 채용_비고="2차 조율", **{}))
    assert 답["충돌"][0]["항목"] == "채용_비고"                    # 채용_비고 이전값을 안 줬다
    assert 답["지금"]["과제"] == "차세대 배터리"
    c.module.recruit.set_stage("R1", "전화 면접", "진행중", "admin", 올해())   # 그사이 사람이 고침
    답 = _됨(도구("recruit_update", 지원자_ID="R1", 연도=올해(), 단계={"전화 면접": "합격"},
                이전={"전화 면접": ""}))
    assert 답["충돌"][0]["지금값"] == "진행중" and 답["바뀜"] == []
    # 다른 과제의 부서 · 없는 상태는 거절
    _안됨(도구("recruit_update", 지원자_ID="R1", 연도=올해(), 단계={"서류 검토": "대박"},
             이전={"서류 검토": "합격"}), "상태 must be")
    # 연도 옮기기 — 단계째로
    답 = _됨(도구("recruit_update", 지원자_ID="R1", 연도=올해(), 새연도=올해() + 1, 이전={}))
    assert 답["지금"]["연도"] == 올해() + 1 and 답["지금"]["단계"]["서류 검토"] == "합격"
    assert _됨(도구("recruit_get", 지원자_ID="R1"))["대표건_연도"] == 올해() + 1
    # 배정된 과제 · 부서는 못 지운다
    _안됨(도구("org_update", 무엇="과제지우기", 과제_id=과제), "Refused")
    _안됨(도구("org_update", 무엇="부서지우기", 부서_id=부서), "Refused")
    assert "내림" in _됨(도구("recruit_stop", 지원자_ID들=["R1"]))["결과"][0]["결과"]
    assert c.module.recruit.started() & {"R1"} == set()
    assert any(e.사용자 == "agent:관리시험" for e in c.module.audit.for_candidate("R1"))


def test_단계_상태와_채용표_열(web_client, 도구):
    _안됨(도구("recruit_statuses_set", 상태들=["", "진행중"]), "Rejected")
    assert "면접대기" in _됨(도구("recruit_statuses_set", 상태들=["", "진행중", "합격", "불합격", "보류", "면접대기"]))["상태"]
    _안됨(도구("recruit_columns_set", 열들=["없는열"]), "Unknown")
    assert _됨(도구("recruit_columns_set", 열들=["한글_이름", "최종상태"]))["열"] == ["한글_이름", "최종상태"]


def test_지원자_관리(web_client, 도구):
    store = web_client.module.store
    rec = CVRecord(지원자_ID="M1", 한글_이름="관리사람",
                   수상=[Award(상명="최우수논문상", 수여처="한국XX학회", 연월="202305")],
                   논문=[Paper(제목="a", 제출처="무명저널", 유형="저널", 저자구분="주저자", 국내해외="해외"),
                         Paper(제목="b", 제출처="다른저널", 유형="저널", 저자구분="공저자", 국내해외="해외")])
    store.save(rec)
    # 등록년도
    지금 = store.year_of("M1")
    _안됨(도구("candidate_year", 지원자_ID="M1", 년도="2024", 이전="1999"), "Conflict")
    assert _됨(도구("candidate_year", 지원자_ID="M1", 년도="2024", 이전=지금))["등록년도"] == "2024"
    # 수상
    옛 = _됨(도구("candidate_awards_get", 지원자_ID="M1"))["수상"]
    답 = _됨(도구("candidate_awards_set", 지원자_ID="M1", 이전=옛,
                수상=[*옛, {"상명": "우수발표상", "수여처": "학회", "연월": "2024.3"}]))
    assert 답["수상"][1]["연월"] == "202403"
    _안됨(도구("candidate_awards_set", 지원자_ID="M1", 이전=옛, 수상=[]), "Conflict")
    # 대표 논문 — 1저자만
    목록 = _됨(도구("candidate_rep_papers", 지원자_ID="M1"))["논문"]
    assert [x["고를수있음"] for x in 목록] == [True, False]
    _안됨(도구("candidate_rep_papers", 지원자_ID="M1", 번호들=[2]), "cannot be 대표")
    assert _됨(도구("candidate_rep_papers", 지원자_ID="M1", 번호들=[1]))["대표"] == [1]
    # 첨부 — 내가 올린 것만 지운다
    올림 = _됨(도구("attachments", 지원자_ID="M1", 무엇="추가", 파일명="메모.txt",
                  내용_base64=base64.b64encode("안녕".encode()).decode()))
    남의것 = store.add_attachment("M1", "사람.txt", b"x", "admin")
    _안됨(도구("attachments", 지원자_ID="M1", 무엇="지우기", id=남의것), "only delete")
    assert _됨(도구("attachments", 지원자_ID="M1", 무엇="지우기", id=올림["id"]))["지움"] == "메모.txt"
    # 재분석은 원본이 있어야
    _안됨(도구("candidate_reanalyze", 지원자_ID="M1"), "No stored original")
    assert "올림" in _됨(도구("candidates_fill"))


def test_표_모양과_명칭(web_client, 도구):
    열 = _됨(도구("columns_config"))["열"]
    assert any(x["이름"] == "현재_소속" for x in 열)
    _됨(도구("columns_config", 열들=[{"이름": "현재_소속", "화면이름": "지금 소속"}]))
    assert web_client.module.store.label("현재_소속") == "지금 소속"
    web_client.module.store.set_column("현재_소속", 표시이름="")
    n = web_client.module.registry.observe("학회", "오타학회 2024")
    assert _됨(도구("names_forget", 표기_id=n.id))["지움"]
    assert _됨(도구("names_tier_columns"))["등급"]


def test_메일_템플릿은_만들고_고치지만_보내지는_않는다(web_client, 도구):
    mailing = web_client.module.mailing
    목록 = _됨(도구("mail_templates"))
    assert "최종 합격" in 목록["보내야_하는_때_선택지"] and "한글_이름" in 목록["쓸수있는_자리표시자"]
    새 = _됨(도구("mail_template_save", 이름="코워크 서류 합격 안내", 제목="{{이름}}님 서류 합격",
                본문="<p>{{이름}}님 축하드립니다.</p>", 보내야_하는_때=["서류 검토 합격"]))
    assert 새["내것"] and 새["보내야_하는_때"] == ["서류 검토 합격"]
    _안됨(도구("mail_template_save", id=새["id"], 이전_수정일시="옛날", 제목="x"), "Conflict")
    고침 = _됨(도구("mail_template_save", id=새["id"], 이전_수정일시=새["수정일시"], 제목="{{이름}}님 결과 안내"))
    assert mailing.template(새["id"]).제목 == "{{이름}}님 결과 안내" and 고침["내것"]
    _안됨(도구("mail_template_save", 이름="이상", 보내야_하는_때=["아무때나"]), "Unknown")
    사람것 = mailing.add_template("사람 템플릿", 만든이="admin")
    _안됨(도구("mail_template_save", id=사람것, 이전_수정일시=mailing.template(사람것).수정일시, 제목="x"),
         "only change templates you created")
    _안됨(도구("mail_template_delete", id=사람것), "only delete")
    첨부 = _됨(도구("mail_template_attachment", id=새["id"], 파일명="안내.pdf",
                 내용_base64=base64.b64encode(b"%PDF-1.4").decode()))
    assert mailing.attachments(새["id"])[0]["id"] == 첨부["첨부_id"]
    기록 = _됨(도구("mail_history", id=새["id"]))
    assert 기록["기록"] == [] and isinstance(기록["안_보낸_사람"], list)
    assert _됨(도구("mail_template_delete", id=새["id"]))["지움"] == "코워크 서류 합격 안내"


def test_논문_특허_상태만_고친다(web_client, 도구):
    from cvtool.schemas import Patent

    store = web_client.module.store
    store.save(CVRecord(지원자_ID="S1", 한글_이름="상태사람",
                        논문=[Paper(제목="p", 제출처="Some Journal", 유형="저널", 저자구분="주저자",
                                   국내해외="해외", 게재상태="심사중")],
                        특허=[Patent(제목="t", 상태="출원", 국내해외="국내")]))
    목록 = _됨(도구("candidate_research_status", 지원자_ID="S1"))
    assert 목록["논문"][0]["게재상태"] == "심사중" and 목록["특허"][0]["상태"] == "출원"
    _안됨(도구("candidate_research_status", 지원자_ID="S1",
             논문=[{"번호": 1, "게재상태": "아무거나", "이전": "심사중"}]), "Rejected")
    답 = _됨(도구("candidate_research_status", 지원자_ID="S1",
                논문=[{"번호": 1, "게재상태": "게재", "이전": "심사중"}],
                특허=[{"번호": 1, "상태": "등록", "이전": "등록"}]))          # 특허는 이전값이 틀림
    assert len(답["바뀜"]) == 1 and 답["충돌"] == [{"종류": "특허", "번호": 1, "지금값": "출원"}]
    rec = store.get("S1")
    assert rec.논문[0].게재상태 == "게재" and rec.특허[0].상태 == "출원"
    assert rec.논문[0].제목 == "p"                                    # 다른 칸은 그대로
    assert rec.to_row(web_client.module.registry)["저널_수"] == "1"    # 이제 센다


def test_상세_화면에서_상태를_고친다(web_client):
    from cvtool.schemas import Patent

    c = web_client
    c.module.store.save(CVRecord(지원자_ID="S2", 한글_이름="화면상태",
                                 논문=[Paper(제목="q", 제출처="J", 유형="저널", 저자구분="주저자",
                                            국내해외="해외")],
                                 특허=[Patent(제목="u", 상태="출원", 국내해외="해외")]))
    화면 = c.get("/candidate?id=S2")
    assert "name='게재_1'" in 화면 and "name='특허상태_1'" in 화면 and "논문 · 특허 저장" in 화면
    c.post("/candidate/rep-papers", id="S2", 게재_1="심사중", 이전게재_1="게재",
           특허상태_1="등록", 이전특허상태_1="출원")
    rec = c.module.store.get("S2")
    assert rec.논문[0].게재상태 == "심사중" and rec.특허[0].상태 == "등록"
    # 그사이 바뀐 줄은 안 덮는다
    _code, 화면 = c.post("/candidate/rep-papers", id="S2", 특허상태_1="출원", 이전특허상태_1="출원")
    assert c.module.store.get("S2").특허[0].상태 == "등록" and "저장하지 않았습니다" in 화면
    assert any(e.항목 == "논문 · 특허 상태" for e in c.module.audit.for_candidate("S2"))
