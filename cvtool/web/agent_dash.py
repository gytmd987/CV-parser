"""에이전트(사내 코워크)용 대시보드 도구.

사람이 쓰는 편집 화면과 **같은 검사 · 같은 저장 길**을 탄다:

    목록 · 숫자 · 글 · 프로필  →  화면 폼 모양으로 바꿔 `_블록설정` (화면 저장과 같은 함수)
    시트                       →  `시트_다듬기` · `시트_채우기` · `시트_행열` (화면과 같은 함수)
                                  + 계산해 보고 오류 칸이 있으면 저장하지 않는다

규칙
  - 에이전트는 **자기가 만든 대시보드만** 고친다 (만든이 = agent:토큰이름).
    남의 것은 읽고 `dash_copy` 로 제 것을 만든 뒤 고친다.
  - 고치는 도구는 모두 `판`(대시보드 판 번호)을 받는다. 읽은 뒤 그사이 누가 고쳤으면
    거절한다 — 사람이 화면에서 고친 것을 덮어쓰지 않게.
  - 바꾼 것은 화면 저장처럼 변경 이력에 남는다.

`설명서` 는 에이전트만 받는다 (`dash_guide` 도구). 관리 화면에는 내보이지 않는다.
"""

from __future__ import annotations

import dataclasses
import json
import re

from ..auth import User
from .state import audit, boards

#: 에이전트에게 주는 블록 종류 (축표 · 표는 예전 것 — 읽기만)
_새종류 = ("숫자", "목록", "시트", "프로필", "글")
_표모양키 = ("테두리", "표너비", "줄무늬", "촘촘히", "머리배경")
_색 = re.compile(r"#[0-9a-fA-F]{6}")
#: 미리보기에서 돌려줄 줄 수 기본값 · 상한
_미리_기본, _미리_최대 = 20, 200


def _오류(말: str):
    from .agent_tools import 도구오류

    return 도구오류(말)


def _d():
    """대시보드 화면 모듈 (앱이 모듈을 다시 읽어도 지금 것을 쓴다)."""
    from .pages import dashboard

    return dashboard


# --- 찾기 · 권한 · 판 -------------------------------------------------------------------
def _정수(args: dict, 키: str, 필수: bool = True) -> int | None:
    값 = args.get(키)
    if 값 in (None, ""):
        if 필수:
            raise _오류(f"'{키}' is required (integer).")
        return None
    try:
        return int(값)
    except (TypeError, ValueError):
        raise _오류(f"'{키}' must be an integer, got {값!r}.") from None


def _내것(me: User, d) -> bool:
    return bool(d.만든이) and d.만든이 == me.아이디


def _보드(me: User, did: int, *, 고침: bool):
    d = boards.get(did)
    if d is None:
        raise _오류(f"No dashboard with id {did}. Call dash_list.")
    if 고침 and not _내것(me, d):
        raise _오류(
            f"Dashboard {did} ('{d.이름}') was created by '{d.만든이 or 'unknown'}', not by you "
            f"({me.아이디}). You may only modify dashboards you created. "
            "Use dash_copy to make your own copy and edit that.")
    return d


def _판확인(d, args: dict) -> None:
    판 = _정수(args, "판")
    if 판 != d.판:
        raise _오류(
            f"Version conflict: dashboard {d.id} is now at 판={d.판}, you sent 판={판}. "
            "Someone (or you) changed it after you read it. Call dash_get again, "
            "re-apply your change to the current content, and retry with the new 판.")


def _블록(me: User, args: dict, *, 고침: bool = True):
    bid = _정수(args, "block_id")
    b = boards.block(bid)
    if b is None:
        raise _오류(f"No block with id {bid} (deleted blocks: see dash_get → 지운블록).")
    d = _보드(me, b.dashboard_id, 고침=고침)
    if 고침:
        _판확인(d, args)
    return b, d


def _새판(did: int) -> int:
    d = boards.get(did)
    return d.판 if d else 0


# --- 설정 모양: 저장 ↔ 에이전트 -----------------------------------------------------------
def _밖으로(b) -> dict:
    """저장된 설정을 에이전트가 읽고 그대로 다시 보낼 수 있는 모양으로."""
    s = b.설정
    if b.종류 == "목록":
        나온것 = {"목록대상": b.목록대상, "목록조건": b.목록조건, "목록정렬": b.목록정렬,
                "목록내림차순": b.목록내림차순, "목록최대": b.목록최대,
                "목록열": [{"머리글": h, "수식": f, "폭": w} for h, f, w in b.목록열],
                "조건서식": b.조건서식}
    elif b.종류 == "프로필":
        나온것 = {"대상": b.대상조건, "머리": b.머리틀, "최대": b.프로필최대,
                "펼침": b.프로필펼침, "줄": [{"라벨": l, "틀": t} for l, t in b.줄틀]}
    elif b.종류 == "시트":
        return _d()._시트모델(b)
    elif b.종류 == "숫자":
        나온것 = {"수식": b.수식}
    elif b.종류 == "글":
        return {"글": b.글}
    else:                                   # 축표 · 표 (예전 것)
        return dict(s)
    if "형식" in s:
        나온것["형식"] = s["형식"]
    for 키 in _표모양키:
        if 키 in s and b.종류 == "목록":
            나온것[키] = s[키]
    return 나온것


def _예참(값) -> list[str]:
    return ["1"] if 값 else []


def _폼으로(종류: str, 설정: dict) -> dict:
    """에이전트 설정 → 화면 폼 값 (`_블록설정` 이 읽는 모양)."""
    폼: dict[str, list[str]] = {}
    if "형식" in 설정:
        폼["format"] = [str(설정["형식"])]
    if 종류 == "목록" and any(k in 설정 for k in _표모양키):
        폼["border"] = [str(설정.get("테두리") or "격자")]
        폼["tablewidth"] = [str(설정.get("표너비") or "내용에 맞춤")]
        if 설정.get("줄무늬"):
            폼["zebra"] = ["1"]
        if 설정.get("촘촘히"):
            폼["tight"] = ["1"]
        색 = str(설정.get("머리배경") or "")
        if 색:
            폼["headbg"] = [색]
        else:
            폼["headbgoff"] = ["1"]
    if 종류 == "글":
        폼["text"] = [str(설정.get("글") or "")]
    elif 종류 == "숫자":
        폼["formula"] = [str(설정.get("수식") or "")]
    elif 종류 == "목록":
        폼["listtarget"] = [str(설정.get("목록대상") or "지원자")]
        폼["listwhere"] = [str(설정.get("목록조건") or "")]
        폼["listsort"] = [str(설정.get("목록정렬") or "")]
        if 설정.get("목록내림차순"):
            폼["listdesc"] = ["1"]
        폼["listmax"] = [str(설정.get("목록최대") or 0)]
        열들 = 설정.get("목록열") or []
        폼["colhead"] = [str(x.get("머리글") or "") for x in 열들]
        폼["colformula"] = [str(x.get("수식") or "") for x in 열들]
        폼["colwidth"] = [str(x.get("폭") or "") for x in 열들]
        규칙 = 설정.get("조건서식") or []
        폼["cfwhen"] = [str(r.get("조건") or "") for r in 규칙]
        폼["cfwhere"] = [str(r.get("대상") or "줄 전체") for r in 규칙]
        폼["cfbg"] = [str(r.get("배경") or "") for r in 규칙]
        글자들 = [str(r.get("글자") or "") for r in 규칙]
        폼["cffg"] = 글자들
        폼["cffgmode"] = ["직접" if x else "기본" for x in 글자들]
    elif 종류 == "프로필":
        폼["target"] = [str(설정.get("대상") or "")]
        폼["head"] = [str(설정.get("머리") or "")]
        for 키, 이름 in (("pmax", "최대"), ("popen", "펼침")):
            if 이름 in 설정:
                폼[키] = [str(설정.get(이름) or 0)]
        줄 = 설정.get("줄") or []
        폼["label"] = [str(x.get("라벨") or "") for x in 줄]
        폼["line"] = [str(x.get("틀") or "") for x in 줄]
    return 폼


def _모양검사(종류: str, 설정: dict) -> None:
    """화면 폼이 원래 막아 주던 것 (고르개로만 고를 수 있던 값) 을 여기서 막는다."""
    if not isinstance(설정, dict):
        raise _오류("'설정' must be a JSON object.")
    from ..dashboards import CELL_FORMATS, ROW_TARGET

    if "형식" in 설정 and 설정["형식"] not in CELL_FORMATS:
        raise _오류(f"형식 must be one of {list(CELL_FORMATS)}.")
    if "테두리" in 설정 and 설정["테두리"] not in ("격자", "가로줄", "없음"):
        raise _오류("테두리 must be 격자 | 가로줄 | 없음.")
    if "표너비" in 설정 and 설정["표너비"] not in ("창에 맞춤", "내용에 맞춤"):
        raise _오류("표너비 must be 창에 맞춤 | 내용에 맞춤.")
    if 설정.get("머리배경") and not _색.fullmatch(str(설정["머리배경"])):
        raise _오류("머리배경 must be '#rrggbb' or empty.")
    if 종류 == "목록":
        if 설정.get("목록대상", "지원자") not in ("지원자", "채용"):
            raise _오류("목록대상 must be 지원자 | 채용.")
        열들 = 설정.get("목록열")
        if not isinstance(열들, list) or not all(isinstance(x, dict) for x in 열들):
            raise _오류("목록열 must be a list of {머리글, 수식, 폭} objects.")
        for x in 열들:
            폭 = str(x.get("폭") or "").strip()
            if 폭 and not (폭.isdigit() and 30 <= int(폭) <= 2000):
                raise _오류(f"목록열 폭 must be empty or an integer 30-2000 (px), got {폭!r}.")
        머리글들 = [str(x.get("머리글") or "") for x in 열들]
        규칙 = 설정.get("조건서식") or []
        if not isinstance(규칙, list) or not all(isinstance(r, dict) for r in 규칙):
            raise _오류("조건서식 must be a list of {조건, 대상, 배경, 글자} objects.")
        for r in 규칙:
            if str(r.get("대상") or ROW_TARGET) not in (ROW_TARGET, *머리글들):
                raise _오류(f"조건서식 대상 must be '{ROW_TARGET}' or one of the 목록열 머리글 "
                          f"{머리글들}, got {r.get('대상')!r}.")
            for 이름 in ("배경", "글자"):
                if r.get(이름) and not _색.fullmatch(str(r[이름])):
                    raise _오류(f"조건서식 {이름} must be '#rrggbb' or empty.")
    if 종류 == "프로필":
        줄 = 설정.get("줄")
        if not isinstance(줄, list) or not all(isinstance(x, dict) for x in 줄):
            raise _오류("줄 must be a list of {라벨, 틀} objects.")


def _검사한설정(b, 새: dict) -> dict:
    """에이전트가 준 설정(빠진 키는 지금 값)을 화면과 같은 검사로 거른 **저장할 설정**."""
    D = _d()
    if b.종류 not in _새종류:
        raise _오류(f"Block {b.id} is a legacy '{b.종류}' block; it can be read but not edited "
                  "through the API. Build the same thing as a 시트 block instead.")
    if b.종류 == "시트":
        raise _오류("Use sheet_edit to change a 시트 block.")
    합친것 = {**_밖으로(b), **새}
    _모양검사(b.종류, 합친것)
    설정, 오류 = D._블록설정(b, _폼으로(b.종류, 합친것))
    if 오류:
        raise _오류(f"Rejected (nothing saved): {오류}")
    return 설정


# --- 시트 ------------------------------------------------------------------------------
def _시트_새설정(b, args: dict) -> dict:
    """sheet_edit 의 바꿀 것을 지금 시트에 먹인 **다듬은 설정** (아직 저장 안 함)."""
    from ..dashboards import 시트_다듬기, 시트_채우기, 시트_행열

    모델 = _d()._시트모델(b) if b.id else {"행수": 10, "열수": 6, "칸": {}}
    모델 = json.loads(json.dumps(모델))
    for 작업 in args.get("행열") or []:
        if not isinstance(작업, dict) or 작업.get("무엇") not in ("행삽입", "행삭제", "열삽입", "열삭제"):
            raise _오류("행열 items must be {무엇: 행삽입|행삭제|열삽입|열삭제, 위치: 0-based int, 개수: int}.")
        모델 = 시트_행열(모델, 작업["무엇"], int(작업.get("위치") or 0), int(작업.get("개수") or 1))
    for 키 in ("행수", "열수"):
        if 키 in args:
            모델[키] = _정수(args, 키)
    칸들 = dict(모델.get("칸") or {})
    바꿀칸 = args.get("칸") or {}
    if not isinstance(바꿀칸, dict):
        raise _오류("칸 must be an object {\"A1\": {...} | null}.")
    for 주소, 값 in 바꿀칸.items():
        주소 = str(주소).upper()
        if not re.fullmatch(r"[A-Z]{1,2}[1-9][0-9]{0,2}", 주소):
            raise _오류(f"Bad cell address {주소!r} (use A1 style).")
        if 값 is None:
            칸들.pop(주소, None)
        elif isinstance(값, str):
            칸들[주소] = {**(칸들.get(주소) or {}), "글": 값}
        elif isinstance(값, dict):
            칸들[주소] = ({**(칸들.get(주소) or {}), **값} if not args.get("칸_통째로")
                       else dict(값))
        else:
            raise _오류(f"칸.{주소} must be an object, a string, or null.")
    모델["칸"] = 칸들
    for 키 in ("열너비", "행높이"):
        if 키 in args:
            if not isinstance(args[키], dict):
                raise _오류(f"{키} must be an object.")
            모델[키] = {**(모델.get(키) or {}), **args[키]}
    for 키 in ("보일범위", "격자숨김"):
        if 키 in args:
            모델[키] = args[키]
    for 작업 in args.get("채우기") or []:
        if not isinstance(작업, dict) or not 작업.get("원본") or not 작업.get("대상"):
            raise _오류("채우기 items must be {원본: 'A2', 대상: 'A3:A20'}.")
        모델 = 시트_채우기(모델, str(작업["원본"]).upper(), str(작업["대상"]).upper())
    return 시트_다듬기(모델)


def _시트오류(b, 설정: dict, rows=None) -> list[str]:
    D = _d()
    from ..dashboards import render_sheet

    임시 = dataclasses.replace(b, 설정=설정)
    return list(render_sheet(임시, rows or D.대시보드_행_잠깐(), D.대시보드_열()).오류)


# --- 미리보기 (계산해 본 값) --------------------------------------------------------------
def _줄(args: dict):
    """거르개를 먹인 행 묶음 · 축값 (화면 보기와 같은 길)."""
    D = _d()
    거르개 = {}
    for 키, 열 in (("입사_목표연도", "입사_목표연도"), ("등록년도", "등록년도"),
                 ("부서", "부서"), ("과제", "과제")):
        값 = str((args.get("거르개") or {}).get(키) or "").strip()
        if 값:
            거르개[열] = 값
    rows, 축값 = D._거른줄(D.대시보드_행(D.거른연도(거르개)), D.대시보드_축(), 거르개)
    return rows, 축값, 거르개


def 계산해보기(b, rows, 축값, 최대: int = _미리_기본) -> dict:
    """블록 하나를 계산한 **값** (HTML 아님). 사람 화면과 같은 계산기."""
    D = _d()
    from .. import dashboards as DB

    아는열 = D.대시보드_열()
    최대 = max(1, min(_미리_최대, int(최대 or _미리_기본)))
    if b.종류 == "글":
        return {"글": b.글}
    if b.종류 == "숫자":
        try:
            글, 값 = D.수식계산(b.수식, rows, 아는열)
            return {"값": DB.format_cell(글, 값, b.설정.get("형식") or "그대로")}
        except Exception as exc:  # noqa: BLE001 - 화면도 이 오류를 «?» 로 보인다
            return {"값": "?", "오류": [str(exc)]}
    if b.종류 == "목록":
        r = DB.render_list(b, rows, 아는열)
        return {"머리": r.머리, "행": r.행[:최대], "전체": r.전체 or len(r.행),
                "보인_줄": min(최대, len(r.행)), "오류": r.오류}
    if b.종류 == "프로필":
        행맵 = {x.get("지원자_ID"): x for x in rows.지원자}
        r = DB.render_profile(b, rows, lambda cid: 행맵.get(cid) or {}, 아는열)
        return {"사람": [{"머리": h, "줄": [{"라벨": l, "글": t} for l, t in 줄]}
                       for h, 줄 in r.사람[:최대]],
                "전체": r.전체, "오류": r.오류}
    if b.종류 == "시트":
        r = DB.render_sheet(b, rows, 아는열)
        return {"값": {k: v for k, v in r.계산값.items() if str(v) != ""},
                "행수": b.시트행수, "열수": b.시트열수, "오류": r.오류}
    r = DB.render_table(b, rows, 축값, 아는열)
    return {"머리": r.머리, "행": [[이름, *칸] for 이름, 칸 in r.행[:최대]], "오류": r.오류}


# --- 도구 처리 ---------------------------------------------------------------------------
def _보드요약(me: User, d) -> dict:
    return {"dashboard_id": d.id, "이름": d.이름, "설명": d.설명, "만든이": d.만든이,
            "내것": _내것(me, d), "판": d.판, "수정일시": d.수정일시,
            "블록수": len(boards.blocks(d.id))}


def _기록(me: User, did, 항목: str, 이전값: str = "", 새값: str = "", 비고: str = "") -> None:
    audit.record(me.아이디, "대시보드", str(did), 항목=항목, 이전값=이전값, 새값=새값, 비고=비고)


def dash_guide(me: User, args: dict) -> dict:
    return {"guide": 설명서}


def dash_reference(me: User, args: dict) -> dict:
    D = _d()
    from ..dashboards import CELL_FORMATS, SHEET_ALIGNS, SHEET_BORDER_SIDES, SHEET_BORDER_STYLES, \
        SHEET_FONTS, SHEET_MAX_COLS, SHEET_MAX_ROWS
    from ..funcdocs import 함수설명
    from .columns import 라벨

    열 = sorted(D.대시보드_열())
    이름표 = 라벨(열)
    rows = D.대시보드_행_잠깐()
    본보기 = {}
    for c in 열:
        값들 = []
        for r in rows.지원자:
            v = str(r.get(c) or "").strip()
            if v and v not in 값들:
                값들.append(v[:40])
            if len(값들) >= 3:
                break
        본보기[c] = 값들
    return {
        "열": [{"이름": c, "수식에서": f"[{c}]" if re.search(r"[^0-9A-Za-z가-힣_]", c) else c,
               "화면이름": 이름표.get(c, c), "본보기값": 본보기[c]} for c in 열],
        "함수": {n: {"인자": a, "설명": d, "예": e} for n, (a, _r, d, e) in 함수설명.items()},
        "축값": D.대시보드_축(),
        "줄수": {"지원자": len(rows.지원자), "채용": len(rows.채용)},
        "형식": list(CELL_FORMATS),
        "시트": {"최대행": SHEET_MAX_ROWS, "최대열": SHEET_MAX_COLS, "글꼴": list(SHEET_FONTS),
               "정렬": list(SHEET_ALIGNS), "테두리모양": list(SHEET_BORDER_STYLES),
               "테두리변": list(SHEET_BORDER_SIDES)},
        "거르개": ["입사_목표연도", "등록년도", "부서", "과제"],
    }


def dash_list(me: User, args: dict) -> dict:
    return {"me": me.아이디, "대시보드": [_보드요약(me, d) for d in boards.all()],
            "내_휴지통": [{"dashboard_id": d.id, "이름": d.지운이름 or d.이름, "지운일시": d.지운일시}
                       for d in boards.trash() if _내것(me, d)]}


def dash_get(me: User, args: dict) -> dict:
    d = _보드(me, _정수(args, "dashboard_id"), 고침=False)
    나온것 = {**_보드요약(me, d), "너비": d.너비 or "보통",
            "블록": [{"block_id": b.id, "위치": i, "종류": b.종류, "제목": b.제목,
                     "설정": _밖으로(b), **({"읽기전용": True} if b.종류 not in _새종류 else {})}
                    for i, b in enumerate(boards.blocks(d.id), start=1)]}
    if _내것(me, d):
        나온것["지운블록"] = [{"block_id": b.id, "종류": b.종류, "제목": b.제목, "지운일시": 때}
                         for b, 때 in boards.deleted_blocks(d.id)]
    return 나온것


def dash_create(me: User, args: dict) -> dict:
    이름 = str(args.get("이름") or "").strip()
    try:
        did = boards.add(이름, 만든이=me.아이디, 설명=str(args.get("설명") or ""))
    except ValueError as exc:
        raise _오류(str(exc)) from None
    if args.get("너비"):
        boards.set_width(did, str(args["너비"]))
    _기록(me, did, "만들기", 새값=이름, 비고="사내 코워크")
    return _보드요약(me, boards.get(did))


def dash_copy(me: User, args: dict) -> dict:
    옛 = _보드(me, _정수(args, "dashboard_id"), 고침=False)
    이름 = str(args.get("새이름") or "").strip()
    if not 이름:
        for n in range(2, 99):
            이름 = f"{옛.이름} 복사본{'' if n == 2 else n}"
            if not boards.by_name(이름):
                break
    if boards.by_name(이름):
        raise _오류(f"A dashboard named '{이름}' already exists. Pick another 새이름.")
    새id = boards.copy(옛.id, 이름, 만든이=me.아이디)
    _기록(me, 새id, "복제", 새값=이름, 비고=f"원본 #{옛.id} {옛.이름}")
    return _보드요약(me, boards.get(새id))


def dash_update(me: User, args: dict) -> dict:
    d = _보드(me, _정수(args, "dashboard_id"), 고침=True)
    _판확인(d, args)
    if "이름" in args or "설명" in args:
        try:
            boards.rename(d.id, str(args.get("이름") or d.이름),
                          str(args["설명"]) if "설명" in args else None)
        except ValueError as exc:
            raise _오류(str(exc)) from None
    if "너비" in args:
        from ..dashboards import WIDTHS

        if args["너비"] not in WIDTHS:
            raise _오류(f"너비 must be one of {list(WIDTHS)}.")
        boards.set_width(d.id, args["너비"])
    새 = boards.get(d.id)
    _기록(me, d.id, "대시보드 정보", 이전값=f"{d.이름} · {d.설명} · {d.너비}",
          새값=f"{새.이름} · {새.설명} · {새.너비}")
    return _보드요약(me, 새)


def dash_delete(me: User, args: dict) -> dict:
    d = _보드(me, _정수(args, "dashboard_id"), 고침=True)
    _판확인(d, args)
    이름 = boards.delete(d.id, me.아이디)
    _기록(me, 이름, "휴지통", 비고="대시보드 휴지통으로 (사내 코워크)")
    return {"휴지통으로": 이름, "되살리기": "dash_restore(dashboard_id)"}


def dash_restore(me: User, args: dict) -> dict:
    did = _정수(args, "dashboard_id")
    d = boards.get(did, 지운것도=True)
    if d is None or not d.지운일시:
        raise _오류(f"Dashboard {did} is not in the trash.")
    if not _내것(me, d):
        raise _오류("You may only restore dashboards you created.")
    이름 = boards.restore(did)
    _기록(me, 이름, "되살림", 비고="휴지통에서 되살림 (사내 코워크)")
    return _보드요약(me, boards.get(did))


def _미리붙이기(b, args: dict) -> dict:
    rows, 축값, _g = _줄(args)
    return 계산해보기(b, rows, 축값, args.get("미리_줄") or 5)


def block_add(me: User, args: dict) -> dict:
    d = _보드(me, _정수(args, "dashboard_id"), 고침=True)
    _판확인(d, args)
    종류 = str(args.get("종류") or "")
    if 종류 not in _새종류:
        raise _오류(f"종류 must be one of {list(_새종류)}.")
    제목 = str(args.get("제목") or "")
    from ..dashboards import Block

    임시 = Block(id=0, dashboard_id=d.id, 순서=0, 종류=종류, 제목=제목, 설정={})
    if 종류 == "시트":
        설정 = _시트_새설정(임시, args.get("설정") or {})
        오류 = _시트오류(임시, 설정)
        if 오류:
            raise _오류("Rejected (nothing saved): " + " / ".join(오류))
    else:
        설정 = _검사한설정(임시, args.get("설정") or {})
    bid = boards.add_block(d.id, 종류, 제목=제목, 설정=설정)
    if args.get("위치"):
        boards.place_block(bid, _정수(args, "위치"))
    b = boards.block(bid)
    _기록(me, d.id, f"{종류} 블록 #{bid} 추가", 새값=_d()._블록기록(b), 비고=제목)
    return {"block_id": bid, "판": _새판(d.id), "설정": _밖으로(b), "미리보기": _미리붙이기(b, args)}


def block_update(me: User, args: dict) -> dict:
    b, d = _블록(me, args)
    설정 = _검사한설정(b, args.get("설정") or {})
    제목 = str(args["제목"]) if "제목" in args else b.제목
    boards.save_block(b.id, 제목=제목, 설정=설정)
    새 = boards.block(b.id)
    _기록(me, d.id, f"{b.종류} 블록 #{b.id}", 이전값=_d()._블록기록(b), 새값=_d()._블록기록(새), 비고=제목)
    return {"block_id": b.id, "판": _새판(d.id), "설정": _밖으로(새), "미리보기": _미리붙이기(새, args)}


def sheet_edit(me: User, args: dict) -> dict:
    b, d = _블록(me, args)
    if b.종류 != "시트":
        raise _오류(f"Block {b.id} is a {b.종류} block; use block_update.")
    설정 = _시트_새설정(b, args)
    오류 = _시트오류(b, 설정)
    if 오류:
        raise _오류("Rejected (nothing saved): " + " / ".join(오류))
    제목 = str(args["제목"]) if "제목" in args else b.제목
    boards.save_block(b.id, 제목=제목, 설정=설정)
    새 = boards.block(b.id)
    _기록(me, d.id, f"시트 블록 #{b.id}", 이전값=_d()._블록기록(b), 새값=_d()._블록기록(새), 비고=제목)
    return {"block_id": b.id, "판": _새판(d.id), "미리보기": _미리붙이기(새, args)}


def block_move(me: User, args: dict) -> dict:
    b, d = _블록(me, args)
    boards.place_block(b.id, _정수(args, "위치"))
    return {"판": _새판(d.id), "순서": [x.id for x in boards.blocks(d.id)]}


def block_delete(me: User, args: dict) -> dict:
    b, d = _블록(me, args)
    boards.delete_block(b.id)
    _기록(me, d.id, "블록 삭제", 이전값=_d()._블록기록(b), 비고=b.제목 or b.종류)
    return {"판": _새판(d.id), "지움": b.id, "되살리기": "block_restore(block_id, 판)"}


def block_restore(me: User, args: dict) -> dict:
    bid = _정수(args, "block_id")
    b = boards.block(bid, 지운것도=True)
    if b is None:
        raise _오류(f"No block with id {bid}.")
    d = _보드(me, b.dashboard_id, 고침=True)
    _판확인(d, args)
    boards.restore_block(bid)
    _기록(me, d.id, "블록 되살림", 비고=b.제목 or b.종류)
    return {"판": _새판(d.id), "block_id": bid}


def dash_preview(me: User, args: dict) -> dict:
    """저장된 블록 · 대시보드 전체 · 아직 저장 안 한 설정을 계산해 본다 (저장 안 함)."""
    from ..dashboards import Block

    rows, 축값, 거르개 = _줄(args)
    최대 = args.get("최대_줄") or _미리_기본
    기준 = {"거르개": 거르개, "줄수": {"지원자": len(rows.지원자), "채용": len(rows.채용)}}
    if args.get("block_id") not in (None, ""):
        b = boards.block(_정수(args, "block_id"))
        if b is None:
            raise _오류("No such block.")
        _보드(me, b.dashboard_id, 고침=False)
        if args.get("설정") is not None:
            # 저장 안 하고 «이렇게 바꾸면» 을 본다
            if b.종류 == "시트":
                b = dataclasses.replace(b, 설정=_시트_새설정(b, args["설정"]))
            else:
                b = dataclasses.replace(b, 설정=_검사한설정(b, args["설정"]))
        return {**기준, "block_id": b.id, "종류": b.종류, "제목": b.제목,
                "결과": 계산해보기(b, rows, 축값, 최대)}
    if args.get("종류"):
        종류 = str(args["종류"])
        if 종류 not in _새종류:
            raise _오류(f"종류 must be one of {list(_새종류)}.")
        b = Block(id=0, dashboard_id=0, 순서=0, 종류=종류, 제목="", 설정={})
        설정 = (_시트_새설정(b, args.get("설정") or {}) if 종류 == "시트"
              else _검사한설정(b, args.get("설정") or {}))
        b = dataclasses.replace(b, 설정=설정)
        return {**기준, "종류": 종류, "결과": 계산해보기(b, rows, 축값, 최대)}
    d = _보드(me, _정수(args, "dashboard_id"), 고침=False)
    return {**기준, "dashboard_id": d.id,
            "블록": [{"block_id": b.id, "종류": b.종류, "제목": b.제목,
                     "결과": 계산해보기(b, rows, 축값, 최대)} for b in boards.blocks(d.id)]}


# --- 도구 정의 (agent_tools 가 표에 붙인다) ------------------------------------------------
def _s(설명: str) -> dict:
    return {"type": "string", "description": 설명}


def _i(설명: str) -> dict:
    return {"type": "integer", "description": 설명}


def _o(설명: str) -> dict:
    return {"type": "object", "description": 설명}


_판 = _i("Current version 판 from dash_get / previous write result. Required for every change.")
_거르개 = {"type": "object", "description": "Optional dashboard filter: {입사_목표연도, 등록년도, 부서, 과제}",
         "properties": {k: {"type": "string"} for k in ("입사_목표연도", "등록년도", "부서", "과제")}}


def 도구목록():
    """(이름, 설명, 입력, 권한, 처리)"""
    from .agent_tools import _입력

    읽기, 쓰기 = "대시보드_조회", "대시보드_편집"
    return [
        ("dash_guide", "READ FIRST before any dashboard work: full guide to dashboards, blocks, "
         "formula language, sheet editing, ownership and the 판 version protocol.", _입력(), 읽기, dash_guide),
        ("dash_reference", "Columns usable in formulas (with sample values), functions, axis values "
         "(부서/과제/단계/최종상태/…), row counts, formats and sheet style options.", _입력(), 읽기, dash_reference),
        ("dash_list", "All dashboards (id, 이름, 만든이, 내것, 판) and your trashed ones.", _입력(), 읽기, dash_list),
        ("dash_get", "One dashboard with every block's settings in the exact shape block_add/block_update accept.",
         _입력(("dashboard_id",), dashboard_id=_i("dashboard id")), 읽기, dash_get),
        ("dash_preview", "Compute values WITHOUT saving: a saved block (block_id), a saved block with "
         "proposed 설정, an unsaved block (종류+설정), or a whole dashboard (dashboard_id).",
         _입력(dashboard_id=_i("whole dashboard"), block_id=_i("one block"),
              종류=_s("숫자|목록|시트|프로필|글 — preview an unsaved block"),
              설정=_o("proposed settings (same shape as block_add/block_update/sheet_edit)"),
              거르개=_거르개, 최대_줄=_i("max rows returned (default 20, max 200)")), 읽기, dash_preview),
        ("dash_create", "Create a dashboard owned by you.",
         _입력(("이름",), 이름=_s("unique name"), 설명=_s("description"),
              너비={"type": "string", "enum": ["보통", "넓게", "좁게"]}), 쓰기, dash_create),
        ("dash_copy", "Copy any dashboard (blocks included) into a new dashboard owned by you.",
         _입력(("dashboard_id",), dashboard_id=_i("source dashboard"), 새이름=_s("name of the copy")),
         쓰기, dash_copy),
        ("dash_update", "Rename / re-describe / change width of YOUR dashboard.",
         _입력(("dashboard_id", "판"), dashboard_id=_i("your dashboard"), 판=_판, 이름=_s("new name"),
              설명=_s("new description"), 너비={"type": "string", "enum": ["보통", "넓게", "좁게"]}),
         쓰기, dash_update),
        ("dash_delete", "Move YOUR dashboard to the trash (restorable with dash_restore).",
         _입력(("dashboard_id", "판"), dashboard_id=_i("your dashboard"), 판=_판), 쓰기, dash_delete),
        ("dash_restore", "Restore YOUR dashboard from the trash.",
         _입력(("dashboard_id",), dashboard_id=_i("trashed dashboard")), 쓰기, dash_restore),
        ("block_add", "Add a block (숫자|목록|시트|프로필|글) to YOUR dashboard. Validated exactly like the "
         "editor; rejected settings are not saved. Returns new 판 and a preview.",
         _입력(("dashboard_id", "판", "종류"), dashboard_id=_i("your dashboard"), 판=_판,
              종류={"type": "string", "enum": list(_새종류)}, 제목=_s("block title"),
              설정=_o("settings for that 종류 (see dash_guide). For 시트 use the sheet_edit argument shape."),
              위치=_i("1-based position (default: last)"), 거르개=_거르개,
              미리_줄=_i("rows in the returned preview (default 5)")), 쓰기, block_add),
        ("block_update", "Change a 숫자|목록|프로필|글 block on YOUR dashboard. 설정 is merged key-by-key "
         "over the current settings (send whole lists such as 목록열 when changing them).",
         _입력(("block_id", "판"), block_id=_i("block"), 판=_판, 제목=_s("new title"),
              설정=_o("keys to change"), 거르개=_거르개, 미리_줄=_i("rows in the returned preview")),
         쓰기, block_update),
        ("sheet_edit", "Edit a 시트 block cell by cell on YOUR dashboard: set/merge/clear cells, resize, "
         "insert/delete rows or columns (formula references shift), fill/copy ranges. Rejected if any "
         "cell formula errors.",
         _입력(("block_id", "판"), block_id=_i("시트 block"), 판=_판, 제목=_s("new title"),
              칸=_o('{"A1": "text or =formula" | {글, 배경, 글자, 굵게, …} | null(clear)}'),
              칸_통째로={"type": "boolean", "description": "true: a cell object replaces the cell "
                       "instead of merging into it"},
              행수=_i("rows 1-100"), 열수=_i("columns 1-26"),
              열너비=_o('{"A": px}'), 행높이=_o('{"1": px}'),
              보일범위=_s("e.g. A1:D12, empty = all"), 격자숨김={"type": "boolean"},
              행열={"type": "array", "items": {"type": "object"},
                  "description": "[{무엇: 행삽입|행삭제|열삽입|열삭제, 위치: 0-based, 개수}] applied first"},
              채우기={"type": "array", "items": {"type": "object"},
                   "description": "[{원본: 'B2', 대상: 'B3:B20'}] applied last, like Excel fill/paste"},
              거르개=_거르개, 미리_줄=_i("unused for sheets")), 쓰기, sheet_edit),
        ("block_move", "Move a block on YOUR dashboard to a 1-based position.",
         _입력(("block_id", "판", "위치"), block_id=_i("block"), 판=_판, 위치=_i("1-based position")),
         쓰기, block_move),
        ("block_delete", "Delete a block on YOUR dashboard (restorable with block_restore).",
         _입력(("block_id", "판"), block_id=_i("block"), 판=_판), 쓰기, block_delete),
        ("block_restore", "Restore a deleted block on YOUR dashboard (goes to the end).",
         _입력(("block_id", "판"), block_id=_i("deleted block"), 판=_판), 쓰기, block_restore),
    ]


# --- 에이전트 전용 설명서 ------------------------------------------------------------------
설명서 = r"""
# Dashboard API — guide for agents

Audience: you, an LLM agent. This text is served only through `dash_guide`; humans do not see it.
Humans see the dashboards you build in the web UI (대시보드 tab). Identifiers stay Korean: use them
exactly as written (column names, setting keys, enum values).

## 0. Hard rules
1. You may MODIFY only dashboards whose `만든이` equals your own id (`dash_list` → `me`, `내것: true`).
   Every write tool refuses others. To build on someone else's dashboard: `dash_copy` it, then edit the copy.
   Never ask a human to change ownership for you.
2. Optimistic locking: every write takes `판` (version). Read it from `dash_get` / `dash_list`, and after each
   successful write use the `판` returned by that write. On "Version conflict": call `dash_get`, re-apply your
   intent to the CURRENT settings (a human may have edited them in the UI), retry. Never blindly resend.
3. Numbers are computed by the system, never by you. Do not type computed values into 글 blocks or sheet
   cells; write formulas. Verify results with `dash_preview` and report them to the human from the preview.
4. Writes are validated exactly like the human editor. "Rejected (nothing saved): …" means nothing changed;
   fix the cause given in the message and retry.
5. Everything you change is written to the audit log as `agent:<token name>`. Deletions go to a trash
   (`dash_restore`, `block_restore`). Do not use deletion to "start over"; edit instead.
6. Data is personal information (names, schools, contact data). Put only what the human asked for into a
   dashboard. Do not paste row data into titles or 글 blocks.

## 1. Workflow
1. `dash_guide` (once) → `dash_reference` (columns, functions, axis values, row counts).
2. `dash_list` → find or create (`dash_create`) / copy (`dash_copy`) your dashboard.
3. Draft a block → `dash_preview` with `종류` + `설정` (no save) → check values make sense
   (non-zero where expected, no `?`, no 오류).
4. `block_add` (returns new 판 + small preview) → more blocks → `dash_preview(dashboard_id)` for the whole thing.
5. Tell the human the dashboard name/id and the key numbers from the preview.

## 2. Data model
- Two row sets. `지원자` = every registered candidate (전체 명단). `채용` = candidates whose hiring is started
  (채용 현황). One row = one person. Column values are strings ("" when empty); numeric columns are numeric
  strings.
- Recruiting columns (부서, 과제, 최종상태, 서류 검토, 전화 면접, 기술 면접, HR 면접, 채용_비고, 입사_목표연도)
  hold that person's current hiring case. `채용중` = "Y" if the person is being hired.
- 최종상태 values: 미시작 · "<단계> <상태>" (e.g. "서류 검토 합격", "기술 면접 진행중") · "<단계> 불합격" ·
  "최종 합격". Stage order: 서류 검토 → 전화 면접 → 기술 면접 → HR 면접.
- Dashboard filter (`거르개`): 입사_목표연도, 등록년도, 부서, 과제. Humans pick it in the UI; it filters
  rows for ALL blocks. With 입사_목표연도 set, recruiting columns come from that year's case. Therefore do
  NOT hard-code a year into formulas when the human wants "per year"; build year-agnostic blocks and tell
  the human to use the filter. You can test with `거르개` in `dash_preview`.
- Use only column names listed by `dash_reference.열`. Unknown columns are rejected.
- Write a column in a formula exactly as `dash_reference.열[].수식에서`: names containing a space or other
  symbols need brackets — `[서류 검토]`, `[전화 면접]`, `[기술 면접]`, `[HR 면접]`. Plain names need none.

## 3. Formula language (Excel-like, Korean column names)
A formula starts with `=`. Text without `=` is literal text.
Two contexts:
A. AGGREGATE context — 숫자 block, 시트 cells, 프로필 `대상`. A column name means "that column over the rows".
   - Default row set is `지원자` (all candidates).
     `=COUNTIFS(채용중,"Y")` = number of people being hired.
     `=COUNTIFS(부서,"소재분석",최종상태,"최종 합격")`
     `=COUNTIFS(최종상태,"*합격")` matches 합격 AND 불합격 (wildcard * and ?). Exclude with a second
     condition: `=COUNTIFS(최종상태,"*합격",최종상태,"<>*불합격")`.
     Comparison conditions: `">=3"`, `"<>"` (not empty), `""` (empty).
     `=SUMIFS(저널_수,부서,"A")`, `=AVERAGEIFS(저널_수,채용중,"Y")`, `=MAXIFS(…)`, `=MINIFS(…)`,
     `=SUM(저널_수)`, `=AVERAGE(저널_수)`.
   - Explicit row set: `=COUNT(채용)`, `=COUNT(채용, 부서="A")`, `=COUNT(지원자, 저널_수>=3)`,
     `=PCT(채용, 최종상태="최종 합격")` (percentage of that set), `=LIST(채용)` (names),
     `=LIST(지원자, 열=한글_이름)`. Do NOT mix styles: `COUNTIFS(채용, …)` is an error.
   - Arithmetic mixes freely: `=COUNTIFS(채용중,"Y")/COUNT(지원자)*100`.
B. ROW context — 목록 columns/조건/정렬, 조건서식 조건, 프로필 `머리`/`줄` templates. A column name means
   "this person's value". `=한글_이름`, `=박사_학교 & " " & 박사_전공`, `=IF(저널_수>=3,"많음","")`,
   `=최종상태="최종 합격"` (TRUE/FALSE). `&` concatenates, `CHAR(10)` is a line break.
Functions: see `dash_reference.함수` (name → args, description, example). Unknown functions are rejected.
Sheet cells may also reference cells: `=B2/B3*100`, `=SUM(B2:B9)`, `$A$1` (absolute).

## 4. Block kinds and 설정 shapes
Send only the keys you want to change on update (merged key-by-key; list values replace the whole list).

### 숫자 (one big number; clicking it in the UI lists the people counted)
{"수식": "=COUNTIFS(채용중,\"Y\")", "형식": "명"}
형식 ∈ dash_reference.형식 (그대로, 정수, 소수1, 퍼센트, 쉼표, 명). Use 명 for head counts.

### 목록 (one row per person; you define the columns) — the most useful block
{
  "목록대상": "채용",                      // 지원자 | 채용
  "목록조건": "=부서=\"소재분석\"",          // row context, TRUE keeps the row; "" = all
  "목록정렬": "=저널_주저자_수",             // row context sort key; "" = none
  "목록내림차순": true,
  "목록최대": 50,                          // 0 = all
  "목록열": [ {"머리글": "이름", "수식": "=한글_이름", "폭": ""},
             {"머리글": "박사", "수식": "=박사_학교 & \" \" & 박사_전공", "폭": "220"},
             {"머리글": "상태", "수식": "=최종상태", "폭": ""} ],   // 폭: "" or px 30-2000
  "조건서식": [ {"조건": "=최종상태=\"최종 합격\"", "대상": "줄 전체", "배경": "#e8f5e9", "글자": ""},
               {"조건": "=저널_수>=5", "대상": "박사", "배경": "", "글자": "#c62828"} ],
                                          // 대상 = "줄 전체" or one 머리글; first match wins
  "테두리": "격자", "표너비": "내용에 맞춤", "줄무늬": false, "촘촘히": false, "머리배경": ""
}
Colors are "#rrggbb" or "". Include a name column (=한글_이름) so humans can click through to people.

### 시트 (Excel-like grid, up to 100×26) — for cross tables, ratios, report layouts
Create with block_add(종류="시트", 설정={…sheet_edit arguments…}); edit with sheet_edit.
sheet_edit arguments (all optional except block_id/판):
- 칸: {"A1": "부서", "B1": "채용 중", "A2": "소재분석", "B2": "=COUNTIFS(채용중,\"Y\",부서,A2)",
       "C5": null}  // string = set text/formula; null = clear; object = merge style/text into the cell
  Cell object keys: 글, 배경 "#rrggbb", 글자 "#rrggbb", 굵게 1, 기울임 1, 밑줄 1, 크기 8-48, 글꼴 (고딕|명조|고정폭),
  정렬 (left|center|right), 테두리 {위|아래|왼쪽|오른쪽: 얇게|굵게|점선|이중}, 테두리색, 가로병합 n, 세로병합 n.
  `칸_통째로: true` makes an object replace the whole cell instead of merging.
- 행수 / 열수: grid size (cells outside are dropped).
- 행열: [{"무엇": "행삽입", "위치": 3, "개수": 2}] — 0-based, applied BEFORE 칸; references shift like Excel.
- 채우기: [{"원본": "B2:C2", "대상": "B3:C12"}] — Excel fill/paste with relative reference shifting, applied LAST.
  Pattern: write row 2 once, then fill it down instead of writing every row.
- 열너비 {"A": 160}, 행높이 {"1": 32}, 보일범위 "A1:D12" (only this range is shown to viewers; cells
  outside can hold helper calculations), 격자숨김 true (hide light grid lines in view mode).
Axis values for header rows/columns: dash_reference.축값 (부서, 과제, 단계, 최종상태, 입사_목표연도, …).
A sheet save is rejected if ANY cell formula errors; the message names the cell.

### 프로필 (one card per person from text templates)
{"대상": "=LIST(채용, 부서=\"소재분석\")", "머리": "=한글_이름 & WRAP(현재_신분, \" (\", \")\")",
 "줄": [{"라벨": "학력", "틀": "=TEXTJOIN(\" \", TRUE, 박사_학교, 박사_전공)"},
        {"라벨": "실적", "틀": "=\"저널 \" & N(저널_수) & \"편\""}],
 "최대": 30, "펼침": 5}
대상 is an aggregate LIST formula; 머리/틀 are row context. Empty values are handled for you — do not add
per-case checks: a line is hidden when its result is empty OR when every column it reads is empty for that person
(`="경력: " & 경력_회사` disappears for someone with no career). Leftover empty brackets like `(~)` are removed.
Only if the human wants text for missing data (e.g. «경력 없음») write it with IF/IFS/ISBLANK — then the line is kept.

### 글 (plain text heading/notes)
{"글": "채용 현황 요약 — 매주 월요일 확인"}

### 축표 / 표
Legacy kinds. Readable in dash_get (읽기전용), not editable or creatable through the API. Use 시트.

## 5. Reading results
dash_preview returns values, not HTML:
- 숫자 → {"값": "12명"}; "?" with 오류 if the formula failed.
- 목록 → {"머리": [...], "행": [[...], ...], "전체": total rows, "오류": [...]}
- 시트 → {"값": {"B2": "3", ...} (non-empty computed cells), "오류": [...]}
- 프로필 → {"사람": [{"머리", "줄": [{"라벨","글"}]}], "전체"}
Sanity checks before reporting: totals vs dash_reference.줄수, no "?" values, empty 오류.

## 6. Recipes
- "부서별 채용 중 / 최종 합격 인원표": 시트. A1 "부서", B1 "채용 중", C1 "최종 합격", A2.. 부서 names from
  축값.부서, B2 `=COUNTIFS(채용중,"Y",부서,A2)`, C2 `=COUNTIFS(부서,A2,최종상태,"최종 합격")`, then
  채우기 {"원본":"B2:C2","대상":"B3:C<n>"}; header style {"굵게":1,"배경":"#eef2f7"}; total row with =SUM(B2:B<n>).
- "단계별 퍼널": 시트 rows = 축값.단계; count people who reached a stage with COUNTIFS on that stage column
  `"<>"` (not empty), e.g. `=COUNTIFS(채용중,"Y",[서류 검토],"<>")`, passed: `=COUNTIFS(채용중,"Y",[서류 검토],"합격")`.
- "채용 중인 사람 명단, 주저자 논문 많은 순": 목록 대상 채용, 정렬 =저널_주저자_수 desc, columns 이름/박사/저널/상태.
- "올해 vs 내년": one year-agnostic dashboard + tell the human to switch 입사_목표연도 in the filter bar.

## 7. Errors you will see
- "You may only modify dashboards you created…" → dash_copy.
- "Version conflict…" → dash_get, re-apply, retry with the new 판.
- "Rejected (nothing saved): <formula> → 모르는 열입니다: X" → wrong column name; check dash_reference.
- "… 모르는 함수입니다 …" → function not supported; list in the message.
- "조건 모양이 아닙니다 …" → you mixed `COUNTIFS(채용, …)`; use COUNTIFS(채용중,"Y",…) or COUNT(채용, …).
"""
