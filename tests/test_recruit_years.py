"""채용 현황 — 입사 목표 연도별 채용 건."""

from __future__ import annotations

import sqlite3
import urllib.parse

import pytest

from cvtool.recruit import RecruitStore, 올해


@pytest.fixture
def rs(tmp_path):
    return RecruitStore(tmp_path / "r.db")


def test_연도마다_건이_따로다(rs):
    rs.start("A", "hr", 2026)
    rs.set_stage("A", "서류 검토", "불합격", "hr", 2026)
    assert rs.start("A", "hr", 2027)
    rs.set_stage("A", "서류 검토", "진행중", "hr", 2027)
    assert rs.get("A").연도 == 2027                        # 대표 건은 늦은 해
    assert rs.get("A").최종상태 == "서류 검토 진행중"
    assert rs.get("A", 2026).최종상태 == "서류 검토 불합격"  # 지난 해 기록은 그대로
    assert rs.started(2026) == rs.started(2027) == {"A"}
    assert rs.all(2026)["A"].탈락 and not rs.all()["A"].탈락
    assert rs.years() == [2026, 2027]
    assert not rs.start("A", "hr", 2027)                    # 그 해는 이미 채용 중


def test_내린_건보다_채용_중인_건이_대표(rs):
    rs.start("A", "hr", 2028)
    rs.start("A", "hr", 2027)
    rs.stop("A", "hr", 2028)
    assert rs.get("A").연도 == 2027 and rs.get("A").시작함
    assert rs.stop("A", "hr")                               # 연도 없이 내리면 대표 건
    assert rs.started() == set()


def test_연도를_옮기면_단계째로_간다(rs):
    rs.start("A", "hr", 2026)
    rs.set_stage("A", "기술 면접", "합격", "hr", 2026)
    rs.set_note("A", "메모", "hr", 2026)
    assert rs.move_year("A", 2026, 2027, "hr")
    p = rs.get("A", 2027)
    assert p.단계상태["기술 면접"] == "합격" and p.채용_비고 == "메모" and p.시작함
    assert rs.started(2026) == set()
    rs.start("A", "hr", 2026)
    with pytest.raises(ValueError, match="이미"):
        rs.move_year("A", 2026, 2027, "hr")


def test_연도_없이_고치면_대표_건(rs):
    rs.set_stage("B", "서류 검토", "진행중", "hr")          # 건이 없으면 올해
    assert rs.get("B").연도 == 올해()
    rs.start("C", "hr", 2027)
    rs.set_note("C", "x", "hr")
    assert rs.get("C", 2027).채용_비고 == "x"


def test_예전_기록은_시작한_해로_옮긴다(tmp_path):
    p = tmp_path / "old.db"
    con = sqlite3.connect(p)
    con.executescript("""
        CREATE TABLE recruit (지원자_ID TEXT PRIMARY KEY, 부서_id INTEGER, project_id INTEGER,
            비고 TEXT DEFAULT '', 갱신일시 TEXT DEFAULT '', 갱신자 TEXT DEFAULT '',
            채용시작일시 TEXT DEFAULT '');
        CREATE TABLE stages (지원자_ID TEXT NOT NULL, 단계 TEXT NOT NULL, 상태 TEXT DEFAULT '',
            갱신일시 TEXT DEFAULT '', 갱신자 TEXT DEFAULT '', PRIMARY KEY (지원자_ID, 단계));
        INSERT INTO recruit VALUES ('A', 1, 2, '메모', '2025-11-02 10:00:00', 'hr', '2025-11-01 09:00:00');
        INSERT INTO recruit VALUES ('B', NULL, NULL, '', '', '', '');
        INSERT INTO stages VALUES ('A', '서류 검토', '합격', '2025-11-03 10:00:00', 'hr');
        INSERT INTO stages VALUES ('C', '서류 검토', '보류', '2026-01-03 10:00:00', 'hr');
    """)
    con.commit()
    con.close()
    r = RecruitStore(p)
    a = r.get("A")
    assert (a.연도, a.부서_id, a.project_id, a.채용_비고) == (2025, 1, 2, "메모")
    assert a.시작함 and a.단계상태 == {"서류 검토": "합격"}
    assert r.get("B").연도 == 올해() and not r.get("B").시작함
    assert r.get("C").단계상태 == {"서류 검토": "보류"}       # 단계만 있던 사람도 남는다
    r.close()
    assert RecruitStore(p).get("A").연도 == 2025              # 두 번 열어도 그대로


# --- 웹 ------------------------------------------------------------------------------
def _새사람(c) -> str:
    전 = {r.지원자_ID for r in c.module.store.list_all()}
    c.post("/candidate/new")
    return ({r.지원자_ID for r in c.module.store.list_all()} - 전).pop()


def test_채용_현황은_고른_해만_보인다(web_client):
    c = web_client
    rc = c.module.recruit
    a, b = _새사람(c), _새사람(c)
    c.post("/candidates/start", ids=[a], 채용연도=str(올해()))
    c.post("/candidates/start", ids=[b], 채용연도=str(올해() + 1))
    assert rc.get(b).연도 == 올해() + 1 and rc.get(b).시작함

    올 = c.get(f"/recruit?year={올해()}")
    내년 = c.get(f"/recruit?year={올해() + 1}")
    assert f"name='건_{a}'" in 올 and f"name='건_{b}'" not in 올
    assert f"name='건_{b}'" in 내년 and f"name='건_{a}'" not in 내년
    전체 = c.get("/recruit?year=all")
    assert f"name='건_{a}'" in 전체 and f"name='건_{b}'" in 전체
    assert "입사 목표 연도" in 올

    # 그 해 화면에서 고친 것은 그 해 건에 들어가고, 연도 칸을 바꾸면 옮겨 간다
    _code, 화면 = c.post("/recruit/save", year=str(올해()), **{
        f"건_{a}": str(올해()), f"단계_{a}_서류 검토": "합격", f"연도_{a}": str(올해() + 1)})
    assert "→" in 화면
    assert rc.started(올해()) & {a} == set()
    assert rc.get(a, 올해() + 1).단계상태["서류 검토"] == "합격"
    assert any(e.항목 == "입사 목표 연도" for e in c.module.audit.for_candidate(a))


def test_다른_해로_다시_시작하면_지난_건이_남는다(web_client):
    c = web_client
    rc = c.module.recruit
    a = _새사람(c)
    c.post("/candidates/start", id=a, 채용연도=str(올해()))
    rc.set_stage(a, "서류 검토", "불합격", "admin")
    상세 = c.get("/candidate?id=" + urllib.parse.quote(a))
    assert "다른 해로 채용 시작" in 상세                        # 결론 난 건이면 새 해로 시작 가능
    c.post("/candidates/start", id=a, 채용연도=str(올해() + 1))
    상세 = c.get("/candidate?id=" + urllib.parse.quote(a))
    assert f"{올해()}년 입사 목표" in 상세 and f"{올해() + 1}년 입사 목표" in 상세
    assert rc.get(a, 올해()).탈락 and rc.get(a).연도 == 올해() + 1


def test_대시보드를_연도로_거른다(web_client):
    c = web_client
    from cvtool.web.pages import dashboard as D

    rc = c.module.recruit
    a = _새사람(c)
    rc.start(a, "admin", 2031)
    rc.set_stage(a, "서류 검토", "합격", "admin", 2031)
    rc.start(a, "admin", 2032)
    전체 = D.대시보드_행()
    assert next(r for r in 전체.채용 if r["지원자_ID"] == a)["입사_목표연도"] == "2032"
    rows, _축 = D._거른줄(D.대시보드_행("2031"), D.대시보드_축(), {"입사_목표연도": "2031"})
    줄 = next(r for r in rows.채용 if r["지원자_ID"] == a)
    assert 줄["서류 검토"] == "합격" and 줄["입사_목표연도"] == "2031"
    assert all(r["입사_목표연도"] == "2031" for r in rows.채용)
    assert "2031" in D.대시보드_축()["입사_목표연도"]


def test_엑셀과_메일_기록도_연도를_안다(web_client):
    c = web_client
    a = _새사람(c)
    c.post("/candidates/start", id=a, 채용연도="2033")
    with c.opener.open(c.base_url + "/recruit/export.xlsx?year=2033", timeout=20) as r:
        assert "recruit_2033_" in r.headers["Content-Disposition"]
    c.get("/mail/log")                                     # 화면이 뜨기만 하면 된다
    from cvtool.web.pages.mail import _mail_vars

    assert _mail_vars(c.module.store.get(a), c.module.recruit.all())["입사_목표연도"] == "2033"


def test_전체_명단에서_내리면_해와_상관없이_내려간다(web_client):
    """묶음 단추 폼에는 시작용 연도 고르개(기본 올해)가 같이 실려 온다.
    내년 건인 사람도 내려가야 한다 (예전에는 «올해 건» 을 찾다 아무것도 안 내렸다)."""
    c = web_client
    rc = c.module.recruit
    a, b, d = _새사람(c), _새사람(c), _새사람(c)
    rc.start(a, "admin", 올해())
    rc.start(b, "admin", 올해() + 1)
    rc.start(d, "admin", 올해())
    rc.start(d, "admin", 올해() + 1)                     # 두 해 다 채용 중
    _code, 화면 = c.post("/candidates/stop", ids=[a, b, d], 채용연도=str(올해()))
    assert "3명을 채용 현황에서 내렸습니다" in 화면
    assert rc.started() & {a, b, d} == set()
    assert "인재 Pool" in c.get("/candidate?id=" + urllib.parse.quote(b))

    # 상세 화면 단추는 그 건만 내린다
    rc.start(d, "admin", 올해())
    rc.start(d, "admin", 올해() + 1)
    c.post("/candidates/stop", id=d, year=str(올해() + 1))
    assert rc.started(올해()) & {d} == {d} and rc.started(올해() + 1) & {d} == set()
