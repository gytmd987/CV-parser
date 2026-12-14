"""CV 에서 개인 링크(홈페이지 · 구글 스칼라 프로필 · GitHub · LinkedIn · ORCID …)를 찾는다.

**LLM 을 쓰지 않는다.** 주소는 CV 에 글자 그대로 있거나(본문) 문서 속 하이퍼링크로
박혀 있다(PDF 링크 주석 · 워드 하이퍼링크). 둘 다 그대로 읽으면 되고, 모델에게
맡기면 없는 주소를 지어낼 수 있다.

고르는 기준
  - 알려진 개인 프로필 사이트 → 그 이름표 (구글 스칼라는 검색 링크가 아니라
    `citations?user=` 프로필만, GitHub 은 저장소 주소도 사람 주소로 줄인다)
  - 논문 · 출판사 · DOI · 학회 · 동영상처럼 «그 사람 것» 이 아닌 주소는 버린다
  - 나머지는 **개인 홈페이지처럼 보일 때만** 홈페이지로 넣는다: 같은 줄에
    Homepage · Website · 홈페이지 같은 말이 있거나, 주소 모양이 개인 페이지
    (`~이름`, `/people/`, `*.github.io`, `sites.google.com` …) 이거나, 주소에 그 사람
    영문 이름이 들어 있을 때. 회사 · 학교 대표 주소가 홈페이지로 잡히지 않게.

저장 모양: `홈페이지 https://… | GitHub https://github.com/…` (이름표 + 빈칸 + 주소,
` | ` 로 잇는다). 사람이 고칠 수 있고, 주소만 적어도 읽힌다.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

#: 한 칸 구분자 (다른 여러 값 열과 같다)
SEP = " | "

#: 보이는 차례
ORDER = ("홈페이지", "구글 스칼라", "GitHub", "LinkedIn", "ORCID", "ResearchGate",
         "DBLP", "Semantic Scholar")
#: 한 사람에게 남길 링크 수 상한
MAX_LINKS = 8

_주소 = re.compile(r"""https?://[^\s<>"'`|)\]}]+""", re.I)
#: http 없이 적힌 주소 — 알려진 사이트와 `www.` 로 시작하는 것만 (이메일 도메인은 안 잡는다)
_맨주소 = re.compile(
    r"""(?<![@\w./-])(?:www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+|"""
    r"""(?:scholar\.google\.[a-z.]+|github\.com|[a-z0-9-]+\.github\.io|linkedin\.com|"""
    r"""[a-z]{2,3}\.linkedin\.com|orcid\.org|researchgate\.net|www\.researchgate\.net|"""
    r"""dblp\.org|dblp\.uni-trier\.de|sites\.google\.com))(?:/[^\s<>"'`|)\]}]*)?""",
    re.I)

#: 같은 줄에 이 말이 있으면 그 주소는 홈페이지다
_홈페이지말 = re.compile(
    r"home\s*-?\s*page|web\s*-?\s*site|web\s*page|personal\s+page|portfolio|blog|"
    r"홈페이지|웹사이트|웹\s*페이지|블로그|포트폴리오", re.I)

#: 그 사람 것이 아닌 주소 (논문 · 출판사 · 학회 · 영상 · 검색 · 지도 …)
_버림_호스트 = (
    "doi.org", "arxiv.org", "ieeexplore.ieee.org", "ieee.org", "sciencedirect.com",
    "springer.com", "springeropen.com", "wiley.com", "acs.org", "nature.com", "science.org",
    "sciencemag.org", "mdpi.com", "acm.org", "openreview.net", "aclanthology.org",
    "aclweb.org", "neurips.cc", "nips.cc", "mlr.press", "cvf.com", "thecvf.com", "aaai.org",
    "ijcai.org", "rsc.org", "iop.org", "iopscience.iop.org", "tandfonline.com", "elsevier.com",
    "pubs.", "proceedings.", "journals.", "biorxiv.org", "medrxiv.org", "ssrn.com",
    "researchsquare.com", "frontiersin.org", "plos.org", "pnas.org", "cell.com",
    "youtube.com", "youtu.be", "vimeo.com", "twitter.com", "x.com", "facebook.com",
    "instagram.com", "google.com", "naver.com", "daum.net", "kipris.or.kr", "patents.google.com",
    "uspto.gov", "wipo.int", "bit.ly", "zenodo.org", "figshare.com", "kaggle.com",
    "huggingface.co", "paperswithcode.com", "pubmed.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov",
    "dbpia.co.kr", "kci.go.kr", "riss.kr", "scienceon.kisti.re.kr", "koreascience.kr",
)
#: 주소 모양만으로 개인 페이지로 보는 것
_개인모양 = re.compile(r"/~|/people/|/person/|/members?/|/faculty/|/staff/|/profile/|/homepage", re.I)
_개인호스트 = (".github.io", "sites.google.com", ".notion.site", ".netlify.app", ".vercel.app",
            ".wordpress.com", ".blogspot.com", ".tistory.com", "velog.io", "medium.com",
            "brunch.co.kr", "about.me")
#: GitHub 첫 마디가 이것이면 사람 주소가 아니다
_깃허브_예약 = {"orgs", "features", "topics", "collections", "sponsors", "marketplace", "about",
             "pricing", "login", "join", "settings", "explore", "trending", "apps", "site"}


def _다듬기(주소: str) -> str:
    주소 = 주소.strip().rstrip(".,;:!?'\"")
    while 주소.endswith(")") and 주소.count("(") < 주소.count(")"):
        주소 = 주소[:-1]
    if not re.match(r"https?://", 주소, re.I):
        주소 = "https://" + 주소
    return 주소


def _호스트(주소: str) -> str:
    try:
        h = (urlparse(주소).hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def _끝남(호스트: str, 것: str) -> bool:
    if 것.endswith("."):
        return 호스트.startswith(것)
    return 호스트 == 것 or 호스트.endswith("." + 것)


def 분류(주소: str, 줄: str = "", 이름조각: tuple[str, ...] = ()) -> tuple[str, str] | None:
    """(이름표, 다듬은 주소). 개인 링크가 아니면 None."""
    주소 = _다듬기(주소)
    호스트 = _호스트(주소)
    if not 호스트 or "." not in 호스트:
        return None
    u = urlparse(주소)
    길 = [x for x in u.path.split("/") if x]
    if 호스트.startswith("scholar.google."):
        사용자 = (parse_qs(u.query).get("user") or [""])[0]
        if "citations" in u.path and 사용자:
            return "구글 스칼라", f"https://scholar.google.com/citations?user={사용자}"
        return None                      # 검색 결과 링크는 그 사람 페이지가 아니다
    if 호스트 == "github.com":
        if not 길 or 길[0].lower() in _깃허브_예약:
            return None
        return "GitHub", f"https://github.com/{길[0]}"
    if _끝남(호스트, "linkedin.com"):
        if len(길) >= 2 and 길[0].lower() in ("in", "pub"):
            return "LinkedIn", f"https://www.linkedin.com/{길[0].lower()}/{길[1]}"
        return None
    if 호스트 == "orcid.org":
        m = re.search(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", u.path)
        return ("ORCID", f"https://orcid.org/{m.group(0)}") if m else None
    if _끝남(호스트, "researchgate.net"):
        if len(길) >= 2 and 길[0].lower() == "profile":
            return "ResearchGate", f"https://www.researchgate.net/profile/{길[1]}"
        return None
    if 호스트 in ("dblp.org", "dblp.uni-trier.de"):
        return ("DBLP", 주소) if 길 and 길[0] in ("pid", "pers") else None
    if 호스트 in ("semanticscholar.org", "api.semanticscholar.org"):
        return ("Semantic Scholar", 주소) if 길 and 길[0] == "author" else None
    if any(_끝남(호스트, x) for x in _버림_호스트):
        return None
    if re.search(r"\.(pdf|docx?|pptx?|zip|png|jpe?g)$", u.path, re.I):
        return None                      # 파일 (논문 PDF 등)
    개인 = (_홈페이지말.search(줄 or "") or _개인모양.search(u.path)
          or any(호스트.endswith(x) or 호스트 == x.lstrip(".") for x in _개인호스트)
          or any(len(t) >= 4 and t in (호스트 + u.path).lower() for t in 이름조각))
    return ("홈페이지", 주소.rstrip("/")) if 개인 else None


def _이름조각(영문이름: str) -> tuple[str, ...]:
    """주소에 이름이 들어 있나 볼 조각 — `Gil-Dong Hong` → gildong, hong, gildonghong …"""
    낱말 = [w.lower() for w in re.findall(r"[A-Za-z]+", 영문이름 or "")]
    if not 낱말:
        return ()
    붙임 = "".join(낱말)
    return tuple({붙임, *낱말, "".join(reversed(낱말))})


def 찾기(text: str, 문서링크: list[str] | None = None, 영문이름: str = "") -> list[tuple[str, str]]:
    """CV 본문과 문서 속 링크에서 개인 링크를 고른다. [(이름표, 주소)] (보일 차례대로)."""
    조각 = _이름조각(영문이름)
    나온것: dict[str, tuple[str, str]] = {}

    def 넣기(주소: str, 줄: str) -> None:
        x = 분류(주소, 줄, 조각)
        if x is None:
            return
        열쇠 = x[1].lower().rstrip("/")
        if 열쇠 not in 나온것:
            나온것[열쇠] = x

    for 줄 in (text or "").splitlines():
        if "http" not in 줄.lower() and "." not in 줄:
            continue
        본것 = set()
        for m in _주소.finditer(줄):
            본것.add(m.group(0))
            넣기(m.group(0), 줄)
        for m in _맨주소.finditer(줄):
            if not any(m.group(0) in x for x in 본것):
                넣기(m.group(0), 줄)
    for 주소 in 문서링크 or []:
        if re.match(r"https?://", 주소 or "", re.I):
            # 문서 속 링크는 둘레 글을 모른다. 본문에 같은 주소가 이미 있으면 위에서 잡혔다.
            넣기(주소, "")
    차례 = {이름: i for i, 이름 in enumerate(ORDER)}
    return sorted(나온것.values(), key=lambda x: 차례.get(x[0], 99))[:MAX_LINKS]


def 글로(링크: list[tuple[str, str]]) -> str:
    return SEP.join(f"{이름} {주소}" for 이름, 주소 in 링크)


def 읽기(글: str) -> list[tuple[str, str]]:
    """저장된 칸 글 → [(이름표, 주소)]. 사람이 주소만 적었으면 이름표를 붙여 준다.

    http(s) 주소만 돌려준다 — 화면에서 바로 href 가 되는 값이라 다른 스킴은 버린다.
    """
    나온것 = []
    for 조각 in (글 or "").split("|"):
        조각 = 조각.strip()
        m = re.search(r"(https?://\S+)\s*$", 조각, re.I)
        if not m:
            if re.match(r"^(www\.)?[\w-]+(\.[\w-]+)+(/\S*)?$", 조각):
                m2 = "https://" + 조각
                x = 분류(m2, "홈페이지")
                나온것.append((x[0] if x else _호스트(m2), m2))
            continue
        주소 = m.group(1)
        이름 = 조각[: m.start(1)].strip().rstrip(":").strip()
        if not 이름:
            x = 분류(주소, "홈페이지")
            이름 = x[0] if x else _호스트(주소)
        나온것.append((이름, 주소))
    return 나온것


def 문서링크(path: str | Path) -> list[str]:
    """PDF 링크 주석 · 워드 하이퍼링크의 주소. 못 읽으면 빈 목록 (본문만으로 찾는다)."""
    p = Path(path)
    try:
        if p.suffix.lower() == ".pdf":
            return _pdf링크(p)
        if p.suffix.lower() == ".docx":
            return _docx링크(p)
    except BaseException:  # noqa: BLE001 - 링크는 덤이다. 실패해도 분석은 계속한다
        return []
    return []


def _pdf링크(p: Path) -> list[str]:
    from pypdf import PdfReader

    나온것 = []
    for page in PdfReader(str(p)).pages:
        for a in page.get("/Annots") or []:
            try:
                obj = a.get_object()
                uri = (obj.get("/A") or {}).get("/URI")
            except Exception:  # noqa: BLE001
                continue
            if uri:
                나온것.append(str(uri))
    return 나온것


def _docx링크(p: Path) -> list[str]:
    import docx
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    문서 = docx.Document(str(p))
    나온것 = []
    for part in [문서.part, *[s.header.part for s in 문서.sections],
                 *[s.footer.part for s in 문서.sections]]:
        for rel in part.rels.values():
            if rel.reltype == RT.HYPERLINK and rel.is_external:
                나온것.append(rel.target_ref)
    return 나온것


def 스칼라프로필(링크: list[tuple[str, str]]) -> str:
    return next((주소 for 이름, 주소 in 링크 if 이름 == "구글 스칼라"), "")


def 붙이기(rec, text: str, 파일: str | Path | None = None) -> bool:
    """레코드에 개인 링크를 채운다 (분석 · 재분석 · 옛 지원자 채우기가 같이 쓴다). 바뀌었나.

    - `개인_링크` 는 찾은 것으로 **새로 쓴다** — 단, 찾은 게 없으면 있던 값을 둔다
      (사람이 적어 둔 것을 빈칸으로 덮지 않는다).
    - `구글_스칼라_링크` 는 비었거나 **자동으로 만든 검색 링크**일 때만 프로필 주소로
      바꾼다. 사람이 고쳐 둔 주소는 그대로.
    """
    링크 = 찾기(text, 문서링크(파일) if 파일 else [], getattr(rec, "영문_이름", ""))
    바뀜 = False
    if 링크:
        새 = 글로(링크)
        if 새 != rec.개인_링크:
            rec.개인_링크 = 새
            바뀜 = True
    프로필 = 스칼라프로필(링크)
    if 프로필 and (not rec.구글_스칼라_링크
                 or rec.구글_스칼라_링크.startswith("https://scholar.google.com/scholar?")):
        if rec.구글_스칼라_링크 != 프로필:
            rec.구글_스칼라_링크 = 프로필
            바뀜 = True
    return 바뀜
