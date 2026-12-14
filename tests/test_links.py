"""개인 링크 — CV 본문 · 문서 속 하이퍼링크에서 글자 그대로 찾는다 (LLM 아님)."""

from __future__ import annotations

import urllib.parse

import pytest

from cvtool import links as L
from cvtool.schemas import CVRecord


@pytest.mark.parametrize("주소, 줄, 기대", [
    ("https://scholar.google.com/citations?user=AbC123&hl=en", "", ("구글 스칼라", "https://scholar.google.com/citations?user=AbC123")),
    ("https://scholar.google.co.kr/citations?hl=ko&user=XyZ", "", ("구글 스칼라", "https://scholar.google.com/citations?user=XyZ")),
    ("https://scholar.google.com/scholar?q=Hong+KAIST", "", None),               # 검색 링크
    ("https://github.com/gdhong/awesome-repo", "", ("GitHub", "https://github.com/gdhong")),
    ("github.com/gdhong", "", ("GitHub", "https://github.com/gdhong")),
    ("https://github.com/features/actions", "", None),
    ("https://www.linkedin.com/in/gd-hong-123/", "", ("LinkedIn", "https://www.linkedin.com/in/gd-hong-123")),
    ("https://orcid.org/0000-0002-1825-009X", "", ("ORCID", "https://orcid.org/0000-0002-1825-009X")),
    ("https://doi.org/10.1000/xyz", "Homepage", None),                          # 논문은 홈페이지가 아니다
    ("https://arxiv.org/abs/2401.00001", "", None),
    ("https://www.samsung.com", "Samsung Electronics, Researcher", None),        # 회사 대표 주소
    ("https://www.samsung.com/sec/", "Homepage: ", ("홈페이지", "https://www.samsung.com/sec")),
    ("https://gdhong.github.io/", "", ("홈페이지", "https://gdhong.github.io")),
    ("https://ml.kaist.ac.kr/~gdhong", "", ("홈페이지", "https://ml.kaist.ac.kr/~gdhong")),
    ("https://www.gildonghong.com", "", ("홈페이지", "https://www.gildonghong.com")),   # 이름이 든 주소
    ("https://lab.example.ac.kr/paper.pdf", "Homepage", None),                  # 파일
])
def test_분류(주소, 줄, 기대):
    assert L.분류(주소, 줄, L._이름조각("Gil Dong Hong")) == 기대


def test_본문에서_찾는다():
    글 = """홍길동 (Gil Dong Hong)
Email: gdhong@kaist.ac.kr · Homepage: www.gdhong-lab.org/people
GitHub: github.com/gdhong/cvparser, Google Scholar: https://scholar.google.com/citations?user=AbC123.
[1] G. Hong, "Paper", https://doi.org/10.1/abc
LG AI Research (www.lgresearch.ai)"""
    찾은것 = L.찾기(글, 영문이름="Gil Dong Hong")
    assert 찾은것 == [("홈페이지", "https://www.gdhong-lab.org/people"),
                   ("구글 스칼라", "https://scholar.google.com/citations?user=AbC123"),
                   ("GitHub", "https://github.com/gdhong")]
    assert L.읽기(L.글로(찾은것)) == 찾은것


def test_사람이_주소만_적어도_읽힌다():
    assert L.읽기("github.com/abc | https://x.github.io") == [
        ("GitHub", "https://github.com/abc"), ("홈페이지", "https://x.github.io")]
    assert L.읽기("javascript:alert(1)") == []                                 # http(s) 만


def test_워드_속_하이퍼링크(tmp_path):
    docx = pytest.importorskip("docx")
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    문서 = docx.Document()
    p = 문서.add_paragraph("My website")
    rid = p.part.relate_to("https://gdhong.github.io/", RT.HYPERLINK, is_external=True)
    from docx.oxml.shared import OxmlElement, qn

    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    p._p.append(h)
    경로 = tmp_path / "cv.docx"
    문서.save(경로)
    assert "https://gdhong.github.io/" in L.문서링크(경로)
    rec = CVRecord(지원자_ID="X", 영문_이름="Gil Dong Hong")
    assert L.붙이기(rec, "본문에는 주소가 없다", 경로)
    assert rec.개인_링크 == "홈페이지 https://gdhong.github.io"


def test_스칼라는_자동_검색링크만_프로필로_바꾼다():
    글 = "Scholar: https://scholar.google.com/citations?user=Q1"
    rec = CVRecord(지원자_ID="A", 구글_스칼라_링크="https://scholar.google.com/scholar?q=A+B")
    assert L.붙이기(rec, 글) and rec.구글_스칼라_링크 == "https://scholar.google.com/citations?user=Q1"
    rec = CVRecord(지원자_ID="B", 구글_스칼라_링크="https://scholar.google.com/citations?user=사람이고침")
    L.붙이기(rec, 글)
    assert rec.구글_스칼라_링크.endswith("사람이고침")
    rec = CVRecord(지원자_ID="C", 개인_링크="홈페이지 https://사람이.적음")
    assert not L.붙이기(rec, "링크 없음") and rec.개인_링크 == "홈페이지 https://사람이.적음"


# --- 웹 ------------------------------------------------------------------------------
def test_옛_지원자도_원본에서_채우고_표에서_눌러_연다(web_client):
    c = web_client
    store = c.module.store
    rec = CVRecord(지원자_ID="LINK1", 한글_이름="링크사람", 영문_이름="Link Person")
    store.save(rec, 저장_파일명="LINK1.txt")
    (store.files_dir / "LINK1.txt").write_text(
        "Link Person\nGitHub: https://github.com/linkperson\nHomepage: https://linkperson.dev\n",
        encoding="utf-8")
    from cvtool.web import jobs

    assert jobs.링크채우기() >= 1
    assert store.get("LINK1").개인_링크 == "홈페이지 https://linkperson.dev | GitHub https://github.com/linkperson"
    assert any(e.항목 == "개인_링크" for e in c.module.audit.for_candidate("LINK1"))
    목록 = c.get("/?q=" + urllib.parse.quote("링크사람"))
    assert "href='https://github.com/linkperson'" in 목록 and "GitHub ↗" in 목록
    assert "href='https://linkperson.dev'" in c.get("/candidate?id=LINK1")


def test_칸을_고쳐도_보관한_원문이_남는다(web_client):
    from cvtool.config import settings

    store = web_client.module.store
    settings.바꾸기({"store_cv_text": True})
    try:
        rec = CVRecord(지원자_ID="TXT1", 한글_이름="원문")
        store.save(rec, 원문_텍스트="CV 원문")
        rec.한글_이름 = "고친이름"
        store.save(rec)                                   # 원문을 안 넘긴 저장
        assert store.get_text("TXT1") == "CV 원문"
    finally:
        settings._덮어씀.clear()
