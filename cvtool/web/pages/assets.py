"""글꼴 — 폐쇄망이라 웹폰트를 밖에서 못 받는다. 저장소에 넣어 둔 것과 회사 글꼴을 여기서 내준다.

    /static/fonts/pretendard.woff2     기본 글꼴 (Pretendard, SIL OFL 1.1 — 저장소에 들어 있다)
    /static/fonts/brand-text           회사 본문 글꼴 (있을 때만)
    /static/fonts/brand-display        회사 제목 글꼴 (있을 때만)

회사 글꼴은 **저장소에 넣지 않는다** (사용 허락이 회사 안으로 묶여 있는 경우가 많다). 서버의 데이터 폴더
(`CVTOOL_DATA_DIR`, 기본 ~/.cvtool) 아래 `fonts/` 에 다음 이름으로 넣으면 다음 화면부터 쓴다:

    fonts/brand-text.woff2      본문 (예: 회사 본문 글꼴 Regular · 가변)
    fonts/brand-text-bold.woff2 본문 굵게 (없으면 본문 글꼴을 굵게 그린다)
    fonts/brand-display.woff2   제목 · 로고 글자 (예: 회사 제목용 Bold)

.woff2 · .woff · .ttf · .otf 중 아무거나 된다.
"""

from __future__ import annotations

from pathlib import Path

from ..layout import _정적폴더, _없는주소
from ..router import 공개, 라우트
from ..state import DATA_DIR

_종류 = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf"}
#: 회사 글꼴 이름 → 쓰임
회사글꼴 = ("brand-text", "brand-text-bold", "brand-display")


def 회사글꼴파일(이름: str) -> Path | None:
    for 끝 in _종류:
        p = DATA_DIR / "fonts" / f"{이름}{끝}"
        if p.is_file():
            return p
    return None


def 글꼴CSS() -> str:
    """화면 머리에 넣을 @font-face. 회사 글꼴 파일이 있으면 그것도."""
    글 = ("@font-face{font-family:'Pretendard Variable';font-weight:45 920;font-style:normal;"
         "font-display:swap;src:url('/static/fonts/pretendard.woff2') format('woff2-variations'),"
         "url('/static/fonts/pretendard.woff2') format('woff2')}")
    if 회사글꼴파일("brand-text"):
        글 += ("@font-face{font-family:'BrandText';font-weight:100 600;font-display:swap;"
              "src:url('/static/fonts/brand-text')}")
        굵게 = "brand-text-bold" if 회사글꼴파일("brand-text-bold") else "brand-text"
        글 += ("@font-face{font-family:'BrandText';font-weight:650 900;font-display:swap;"
              f"src:url('/static/fonts/{굵게}')}}")
    if 회사글꼴파일("brand-display"):
        글 += ("@font-face{font-family:'BrandDisplay';font-weight:100 900;font-display:swap;"
              "src:url('/static/fonts/brand-display')}")
    return 글


def _글꼴보내기(self, p: Path | None):
    if p is None:
        return _없는주소(self)
    return self._send(p.read_bytes(), _종류.get(p.suffix.lower(), "application/octet-stream"),
                      extra={"Cache-Control": "public, max-age=86400"})


@라우트("GET", "/static/fonts/pretendard.woff2", 권한=공개)
def get_font_pretendard(self, me, path):
    return _글꼴보내기(self, _정적폴더 / "fonts" / "PretendardVariable.woff2")


@라우트("GET", *[f"/static/fonts/{n}" for n in 회사글꼴], 권한=공개)
def get_font_brand(self, me, path):
    return _글꼴보내기(self, 회사글꼴파일(path.rsplit("/", 1)[-1]))
