"""사내 코워크 — 대시보드 API (자기가 만든 것만 · 판 · 화면과 같은 검사)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from cvtool.config import settings


@pytest.fixture
def 도구(web_client):
    c = web_client
    settings.바꾸기({"agent_api": True})
    if not hasattr(c, "_대시토큰"):
        c._대시토큰 = c.module.auth.create_token("대시시험")
    토큰 = c._대시토큰

    def 부르기(_도구이름, **args):
        요청 = urllib.request.Request(
            c.base_url + "/api/agent/call",
            data=json.dumps({"tool": _도구이름, "args": args}, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {토큰}"})
        try:
            with urllib.request.urlopen(요청) as r:
                답 = json.loads(r.read())
        except urllib.error.HTTPError as e:
            답 = json.loads(e.read())
        return 답

    yield 부르기
    settings._덮어씀.clear()


def _됨(답):
    assert 답.get("ok"), 답
    return 답["result"]


def _안됨(답, 글):
    assert not 답.get("ok") and 글 in json.dumps(답, ensure_ascii=False), 답


def _사람들(c, n=3):
    from cvtool.schemas import CVRecord

    for i in range(n):
        c.module.store.save(CVRecord(지원자_ID=f"D{i}", 한글_이름=f"사람{i}", 현재_소속="A대",
                                     박사_학교="B대"))
    c.module.recruit.start("D0", "admin")


def test_설명서는_에이전트만_받는다(web_client, 도구):
    글 = _됨(도구("dash_guide"))["guide"]
    assert "Optimistic locking" in 글 and "dash_copy" in 글
    화면 = web_client.get("/admin/agent")
    assert "dash_guide" in 화면 and "Optimistic locking" not in 화면    # 도구 이름만, 설명서 본문은 안 보임
    참고 = _됨(도구("dash_reference"))
    assert any(x["이름"] == "채용중" for x in 참고["열"]) and "COUNTIFS" in 참고["함수"]


def test_만들고_블록을_붙이고_계산해_본다(web_client, 도구):
    _사람들(web_client)
    d = _됨(도구("dash_create", 이름="코워크 요약"))
    assert d["내것"] and d["만든이"] == "agent:대시시험"
    판 = d["판"]
    # 미리보기 (저장 안 함)
    미리 = _됨(도구("dash_preview", 종류="숫자", 설정={"수식": '=COUNTIFS(채용중,"Y")', "형식": "명"}))
    assert 미리["결과"]["값"] == "1명"
    # 틀린 열 — 저장 안 됨
    _안됨(도구("block_add", dashboard_id=d["dashboard_id"], 판=판, 종류="숫자",
             설정={"수식": '=COUNTIFS(없는열,"Y")'}), "Rejected")
    assert _됨(도구("dash_get", dashboard_id=d["dashboard_id"]))["블록"] == []
    답 = _됨(도구("block_add", dashboard_id=d["dashboard_id"], 판=판, 종류="숫자", 제목="채용 중",
               설정={"수식": '=COUNTIFS(채용중,"Y")', "형식": "명"}))
    assert 답["미리보기"]["값"] == "1명" and 답["판"] > 판
    판 = 답["판"]
    목록 = _됨(도구("block_add", dashboard_id=d["dashboard_id"], 판=판, 종류="목록", 제목="명단",
                 설정={"목록대상": "지원자", "목록열": [{"머리글": "이름", "수식": "=한글_이름"},
                                                   {"머리글": "박사", "수식": "=박사_학교"}],
                      "조건서식": [{"조건": '=채용중="Y"', "대상": "줄 전체", "배경": "#e8f5e9"}]}))
    assert 목록["미리보기"]["머리"] == ["이름", "박사"] and 목록["미리보기"]["전체"] >= 3
    판 = 목록["판"]
    # 고치기는 키별로 합쳐진다 — 목록조건만 바꿔도 열은 그대로
    고침 = _됨(도구("block_update", block_id=목록["block_id"], 판=판, 설정={"목록조건": '=채용중="Y"'}))
    assert 고침["미리보기"]["전체"] == 1 and len(고침["설정"]["목록열"]) == 2
    _안됨(도구("block_update", block_id=목록["block_id"], 판=고침["판"],
             설정={"조건서식": [{"조건": "=1", "대상": "없는열", "배경": "#fff"}]}), "대상")
    전체 = _됨(도구("dash_preview", dashboard_id=d["dashboard_id"]))
    assert [b["종류"] for b in 전체["블록"]] == ["숫자", "목록"]
    # 화면에도 보이고 이력도 남는다
    assert "코워크 요약" in web_client.get("/dash")
    assert any(r.사용자 == "agent:대시시험" for r in web_client.module.audit.recent(30))


def test_남의_대시보드는_못_고치고_복사해서_고친다(web_client, 도구):
    boards = web_client.module.boards
    남의것 = boards.add("사람이 만든 것", 만든이="admin")
    bid = boards.add_block(남의것, "숫자", 제목="x", 설정={"수식": "=COUNT(지원자)"})
    판 = boards.get(남의것).판
    _안됨(도구("block_add", dashboard_id=남의것, 판=판, 종류="글", 설정={"글": "a"}), "dash_copy")
    _안됨(도구("block_update", block_id=bid, 판=판, 설정={"수식": "=1"}), "not by you")
    _안됨(도구("dash_delete", dashboard_id=남의것, 판=판), "not by you")
    assert _됨(도구("dash_get", dashboard_id=남의것))["내것"] is False       # 읽기는 된다
    복사 = _됨(도구("dash_copy", dashboard_id=남의것))
    assert 복사["내것"] and 복사["블록수"] == 1
    새블록 = _됨(도구("dash_get", dashboard_id=복사["dashboard_id"]))["블록"][0]
    _됨(도구("block_update", block_id=새블록["block_id"], 판=복사["판"], 설정={"수식": "=COUNT(채용)"}))
    assert boards.block(bid).설정["수식"] == "=COUNT(지원자)"             # 원본은 그대로


def test_판이_다르면_거절한다(web_client, 도구):
    d = _됨(도구("dash_create", 이름="판 시험"))
    b = _됨(도구("block_add", dashboard_id=d["dashboard_id"], 판=d["판"], 종류="글", 설정={"글": "처음"}))
    # 그사이 사람이 화면에서 고쳤다
    web_client.module.boards.save_block(b["block_id"], 설정={"글": "사람이 고침"})
    _안됨(도구("block_update", block_id=b["block_id"], 판=b["판"], 설정={"글": "덮어쓰기"}), "Version conflict")
    assert web_client.module.boards.block(b["block_id"]).설정["글"] == "사람이 고침"
    _안됨(도구("block_update", block_id=b["block_id"], 설정={"글": "판 없이"}), "판")


def test_시트를_칸_단위로_고친다(web_client, 도구):
    _사람들(web_client)
    d = _됨(도구("dash_create", 이름="시트 시험"))
    시트 = _됨(도구("block_add", dashboard_id=d["dashboard_id"], 판=d["판"], 종류="시트", 제목="표",
                 설정={"행수": 4, "열수": 3,
                      "칸": {"A1": {"글": "대학", "굵게": 1, "배경": "#eef2f7"}, "B1": "인원",
                            "A2": "A대", "B2": '=COUNTIFS(현재_소속,A2)', "A3": "C대"},
                      "채우기": [{"원본": "B2", "대상": "B3"}]}))
    값 = 시트["미리보기"]["값"]
    assert 값["B2"] == "3" and 값["B3"] == "0"
    블록 = web_client.module.boards.block(시트["block_id"])
    assert 블록.시트칸["B3"]["글"] == "=COUNTIFS(현재_소속,A3)"            # 참조가 밀렸다
    assert 블록.시트칸["A1"]["굵게"] == 1
    # 행을 끼우면 아래 수식 참조가 따라 밀린다. 지우기는 null.
    답 = _됨(도구("sheet_edit", block_id=시트["block_id"], 판=시트["판"],
               행열=[{"무엇": "행삽입", "위치": 1}], 칸={"A1": None, "A2": "합계", "B2": "=SUM(B3:B4)"}))
    블록 = web_client.module.boards.block(시트["block_id"])
    assert "A1" not in 블록.시트칸 and 블록.시트칸["B4"]["글"] == "=COUNTIFS(현재_소속,A4)"
    assert 답["미리보기"]["값"]["B2"] == "3"
    # 오류 칸이 있으면 저장 안 함
    _안됨(도구("sheet_edit", block_id=시트["block_id"], 판=답["판"], 칸={"C1": "=COUNTIFS(없는열,1)"}),
         "Rejected")
    assert "C1" not in web_client.module.boards.block(시트["block_id"]).시트칸
    _안됨(도구("block_update", block_id=시트["block_id"], 판=답["판"], 설정={}), "sheet_edit")


def test_지우고_되살린다(web_client, 도구):
    d = _됨(도구("dash_create", 이름="지우기 시험"))
    b = _됨(도구("block_add", dashboard_id=d["dashboard_id"], 판=d["판"], 종류="글", 설정={"글": "a"}))
    지움 = _됨(도구("block_delete", block_id=b["block_id"], 판=b["판"]))
    본것 = _됨(도구("dash_get", dashboard_id=d["dashboard_id"]))
    assert 본것["블록"] == [] and 본것["지운블록"][0]["block_id"] == b["block_id"]
    _됨(도구("block_restore", block_id=b["block_id"], 판=지움["판"]))
    판 = _됨(도구("dash_get", dashboard_id=d["dashboard_id"]))["판"]
    _됨(도구("dash_delete", dashboard_id=d["dashboard_id"], 판=판))
    assert any(x["dashboard_id"] == d["dashboard_id"] for x in _됨(도구("dash_list"))["내_휴지통"])
    assert _됨(도구("dash_restore", dashboard_id=d["dashboard_id"]))["이름"] == "지우기 시험"


def test_현업_토큰은_대시보드를_못_고친다(web_client):
    c = web_client
    settings.바꾸기({"agent_api": True})
    try:
        토큰 = c.module.auth.create_token("현업토큰", 역할="현업")
        요청 = urllib.request.Request(
            c.base_url + "/api/agent/call",
            data=json.dumps({"tool": "dash_create", "args": {"이름": "x"}}).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {토큰}"})
        try:
            with urllib.request.urlopen(요청) as r:
                답 = json.loads(r.read())
        except urllib.error.HTTPError as e:
            답 = json.loads(e.read())
        assert not 답.get("ok")
    finally:
        settings._덮어씀.clear()


def test_설명서의_수식_예시가_실제로_돈다(web_client, 도구):
    """설명서에 적은 예시 수식이 계산기에서 실제로 돌아야 한다 — 틀린 예시는 에이전트를 망친다."""
    for 수식 in ('=COUNTIFS(채용중,"Y")', '=COUNTIFS(최종상태,"*합격",최종상태,"<>*불합격")',
                '=COUNTIFS(채용중,"Y",[서류 검토],"<>")', '=COUNT(채용, 저널_수>=3)',
                '=PCT(채용, 최종상태="최종 합격")', '=COUNTIFS(채용중,"Y")/COUNT(지원자)*100',
                '=SUMIFS(저널_수,채용중,"Y")', '=LIST(지원자, 열=한글_이름)'):
        답 = 도구("dash_preview", 종류="숫자", 설정={"수식": 수식})
        assert 답.get("ok") and "오류" not in 답["result"]["결과"], (수식, 답)
    프로필 = _됨(도구("dash_preview", 종류="프로필", 설정={
        "대상": "=LIST(채용)", "머리": '=한글_이름 & WRAP(현재_신분, " (", ")")',
        "줄": [{"라벨": "학력", "틀": '=TEXTJOIN(" ", TRUE, 박사_학교, 박사_전공)'},
               {"라벨": "실적", "틀": '="저널 " & N(저널_수) & "편"'}]}))
    assert not 프로필["결과"]["오류"]
    참고 = _됨(도구("dash_reference"))
    assert next(x for x in 참고["열"] if x["이름"] == "서류 검토")["수식에서"] == "[서류 검토]"
