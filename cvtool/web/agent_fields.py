"""에이전트(사내 코워크)용 «추가한 열» 도구.

    열 정의(만들기 · 이름 · 유형 · 선택지 · 구분 · 수식 · 표시이름 · 긴 글)
        → **자기가 만든 열만** 고친다 (만든이 = agent:토큰이름). 지우기는 없다 —
          지우면 그 열의 값이 모두 사라지고 되살릴 길이 없어서 사람만 한다 (표 항목 화면).
    값 적기
        → **모든 추가 열**에. 한 번에 여러 명. 사람마다 «이전값» 을 같이 받아
          그사이 누가 고쳤으면 그 사람만 건너뛴다 (덮어쓰지 않는다).

검사는 화면과 같은 함수를 쓴다 — 열 추가 · 수식(`colformula.검사`) · 값 형식
(`validate_custom`) · 유형/선택지 바꾸기(`store.update_field`).

표 항목 화면의 열 추가는 관리자만 하지만, 코워크 토큰은 관리자가 발급한 것이라
**제 열에 한해** 열 추가를 허용한다 (사람이 만든 열 · 기본 열은 못 건드린다).
"""

from __future__ import annotations

from ..auth import can, User
from .state import audit, store

_최대값 = 500


def _오류(말: str):
    from .agent_tools import 도구오류

    return 도구오류(말)


def _내것(me: User, f: dict) -> bool:
    return bool(f.get("만든이")) and f.get("만든이") == me.아이디


def _열(이름: str) -> dict:
    f = store.field(str(이름 or "").strip())
    if f is None:
        raise _오류(f"No added column named {이름!r}. Call fields_list (추가열[].이름). "
                    "Built-in columns are edited with candidate_update, not here.")
    return f


def _선택지글(값) -> str | None:
    if 값 is None:
        return None
    if isinstance(값, list):
        return "|".join(str(x).strip() for x in 값 if str(x).strip())
    return str(값)


def _정리(수식: str) -> str:
    from ..store import 수식정리

    return 수식정리(수식 or "")


def _요약(me: User, f: dict, 값수: dict[str, int], 긴글: set[str]) -> dict:
    return {"이름": f["이름"], "화면이름": store.label(f["이름"]), "유형": f["유형"],
            "선택지": [x for x in (f.get("선택지") or "").split("|") if x.strip()],
            "구분": f.get("구분") or "지원자 정보", "수식": f.get("수식") or "",
            "긴글": f["이름"] in 긴글, "만든이": f.get("만든이") or "", "내것": _내것(me, f),
            "값있는사람": 값수.get(f["이름"], 0)}


# --- 도구 처리 ---------------------------------------------------------------------------
def fields_guide(me: User, args: dict) -> dict:
    return {"guide": 설명서}


def fields_list(me: User, args: dict) -> dict:
    from .columns import 지원자열

    값수: dict[str, int] = {}
    for 값들 in store.custom_map().values():
        for 열, 값 in 값들.items():
            if str(값).strip():
                값수[열] = 값수.get(열, 0) + 1
    긴글 = store.긴글열()
    기본 = [c for c in 지원자열() if not store.field(c)]
    return {"me": me.아이디,
            "추가열": [_요약(me, f, 값수, 긴글) for f in store.fields()],
            "기본열": [{"이름": c, "화면이름": store.label(c)} for c in 기본]}


def field_add(me: User, args: dict) -> dict:
    from .. import colformula
    from .columns import 모든열

    이름 = str(args.get("이름") or "").strip()
    수식 = _정리(str(args.get("수식") or ""))
    try:
        colformula.검사(이름, 수식, 모든열(), store.field_formulas())
        store.add_field(이름, str(args.get("유형") or "텍스트"),
                        _선택지글(args.get("선택지")) or "", 만든이=me.아이디,
                        구분=str(args.get("구분") or "지원자 정보"), 수식=수식)
    except ValueError as exc:
        raise _오류(f"Rejected (nothing saved): {exc}") from None
    if args.get("표시이름") or args.get("긴글") is not None:
        store.set_column(이름, 표시이름=str(args.get("표시이름") or "") or None,
                         긴글=bool(args["긴글"]) if args.get("긴글") is not None else None)
    audit.record(me.아이디, "표항목", 이름, 항목="구분", 새값=store.field(이름).get("구분", ""),
                 비고="열 추가 (사내 코워크)")
    return {"추가함": _요약(me, store.field(이름), {}, store.긴글열())}


def field_update(me: User, args: dict) -> dict:
    from .. import colformula
    from .columns import 모든열

    f = _열(args.get("이름"))
    if not _내것(me, f):
        raise _오류(f"Column {f['이름']!r} was created by {f.get('만든이') or 'unknown'!r}, not by you "
                    f"({me.아이디}). You may only change columns you created. You CAN still write its "
                    "values with field_values_set.")
    이름 = f["이름"]
    수식 = None
    if "수식" in args:
        수식 = _정리(str(args.get("수식") or ""))
        다른것 = {k: v for k, v in store.field_formulas().items() if k != 이름}
        try:
            colformula.검사(str(args.get("새이름") or 이름), 수식, 모든열(), 다른것)
        except ValueError as exc:
            raise _오류(f"Rejected (nothing saved): {exc}") from None
    try:
        옛 = store.update_field(
            이름, 새이름=(str(args["새이름"]).strip() if args.get("새이름") else None),
            유형=args.get("유형"), 선택지=_선택지글(args.get("선택지")),
            구분=args.get("구분"), 수식=수식)
    except ValueError as exc:
        raise _오류(f"Rejected (nothing saved): {exc}") from None
    새이름 = str(args.get("새이름") or 이름).strip()
    if "표시이름" in args or "긴글" in args:
        store.set_column(새이름, 표시이름=str(args.get("표시이름") or "") if "표시이름" in args else None,
                         긴글=bool(args["긴글"]) if "긴글" in args else None)
    새 = store.field(새이름)
    for 항목 in ("이름", "유형", "선택지", "구분", "수식"):
        if (옛.get(항목) or "") != (새.get(항목) or ""):
            audit.record(me.아이디, "표항목", 새이름, 항목=항목, 이전값=옛.get(항목) or "",
                         새값=새.get(항목) or "", 비고="사내 코워크")
    값수 = {새이름: sum(1 for v in store.custom_map().values() if str(v.get(새이름, "")).strip())}
    return {"고침": _요약(me, 새, 값수, store.긴글열())}


def _볼수있나(me: User, cid: str) -> bool:
    from ..auth import User as _U  # noqa: F401
    from .state import auth, recruit

    보이는 = auth.visible_project_ids(me)
    return 보이는 is None or recruit.get(cid).project_id in 보이는


def field_values_get(me: User, args: dict) -> dict:
    from .columns import 수식열채우기
    from .state import registry

    f = _열(args.get("열"))
    ids = args.get("지원자_ID들")
    if ids is not None and not isinstance(ids, list):
        raise _오류("지원자_ID들 must be a list of ids (omit for everyone who has a value).")
    적은것 = store.custom_map()
    if ids is None:
        ids = [cid for cid, 값들 in 적은것.items() if str(값들.get(f["이름"], "")).strip()]
    수식 = (f.get("수식") or "").strip()
    나온것 = []
    for cid in ids[:_최대값]:
        rec = store.get(str(cid))
        if rec is None or not _볼수있나(me, rec.지원자_ID):
            나온것.append({"지원자_ID": cid, "오류": "없는 지원자"})
            continue
        적은값 = 적은것.get(rec.지원자_ID, {}).get(f["이름"], "")
        줄 = {"지원자_ID": rec.지원자_ID, "이름": rec.한글_이름 or rec.영문_이름, "값": 적은값}
        if 수식 and not 적은값.strip():
            행 = {**rec.to_row(registry), **적은것.get(rec.지원자_ID, {})}
            수식열채우기(행, 적은것.get(rec.지원자_ID, {}))
            줄["수식값"] = 행.get(f["이름"], "")
        나온것.append(줄)
    return {"열": f["이름"], "유형": f["유형"], "수식": 수식, "값": 나온것}


def field_values_set(me: User, args: dict) -> dict:
    """여러 명의 값을 한 번에. 사람마다 따로 처리하고 결과를 돌려준다."""
    from ..edit import ValidationError, validate_custom

    f = _열(args.get("열"))
    구분 = f.get("구분") or "지원자 정보"
    권한 = "채용현황_수정" if 구분 == "채용 현황" else "지원자_수정"
    if not can(me, 권한):
        raise _오류(f"This token may not write '{구분}' columns.")
    값들 = args.get("값들")
    if not isinstance(값들, list) or not 값들:
        raise _오류("값들 must be a non-empty list of {지원자_ID, 값, 이전값}.")
    if len(값들) > _최대값:
        raise _오류(f"At most {_최대값} items per call.")
    긴글 = f["이름"] in store.긴글열()
    저장, 그대로, 실패 = [], [], []
    for x in 값들:
        if not isinstance(x, dict) or not x.get("지원자_ID"):
            실패.append({"항목": x, "이유": "need {지원자_ID, 값, 이전값}"})
            continue
        cid = str(x["지원자_ID"])
        if "이전값" not in x:
            실패.append({"지원자_ID": cid, "이유": "이전값 is required ('' if the cell is empty). "
                                              "Read it with field_values_get."})
            continue
        if store.get(cid) is None or not _볼수있나(me, cid):
            실패.append({"지원자_ID": cid, "이유": "없는 지원자"})
            continue
        지금 = store.custom_values(cid).get(f["이름"], "")
        if 지금 != str(x.get("이전값") or ""):
            실패.append({"지원자_ID": cid, "이유": "conflict: the cell changed since you read it",
                       "지금값": 지금})
            continue
        try:
            새값 = validate_custom(f, str(x.get("값") or ""), 긴글)
        except ValidationError as exc:
            실패.append({"지원자_ID": cid, "이유": str(exc)})
            continue
        if 새값 == 지금:
            그대로.append(cid)
            continue
        store.set_custom(cid, f["이름"], 새값)
        audit.record(me.아이디, "채용현황" if 구분 == "채용 현황" else "지원자", cid,
                     항목=f["이름"], 이전값=지금, 새값=새값, 비고="사내 코워크가 수정")
        저장.append({"지원자_ID": cid, "이전값": 지금, "새값": 새값})
    return {"열": f["이름"], "저장": 저장, "그대로": 그대로, "실패": 실패}


# --- 도구 정의 ---------------------------------------------------------------------------
def _s(설명: str) -> dict:
    return {"type": "string", "description": 설명}


def 도구목록():
    from .agent_tools import _입력

    선택지 = {"description": "choices for 유형=선택: list of strings (or 'a|b|c')",
           "anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "string"}]}
    유형 = {"type": "string", "enum": ["텍스트", "선택", "연월", "숫자"]}
    구분 = {"type": "string", "enum": ["지원자 정보", "채용 현황"]}
    return [
        ("fields_guide", "READ FIRST before working with columns: rules for added columns, value "
         "writing, formulas and what you may not do.", _입력(), "지원자_목록", fields_guide),
        ("fields_list", "Added columns (이름, 유형, 선택지, 구분, 수식, 만든이, 내것, 값있는사람) and built-in "
         "column names.", _입력(), "지원자_목록", fields_list),
        ("field_add", "Add a column owned by you (no deletion via API).",
         _입력(("이름",), 이름=_s("unique column name (internal name used in formulas)"), 유형=유형,
              선택지=선택지, 구분=구분, 수식=_s("optional default formula (row context), e.g. "
                                          "=IF(저널_수>=3,\"Y\",\"\")"),
              표시이름=_s("label shown in tables (default: 이름)"),
              긴글={"type": "boolean", "description": "multi-line text cell"}),
         "지원자_수정", field_add),
        ("field_update", "Change a column YOU created: rename, 유형, 선택지, 구분, 수식, 표시이름, 긴글. "
         "Values move with a rename; changes that would invalidate existing values are rejected.",
         _입력(("이름",), 이름=_s("current column name"), 새이름=_s("new name"), 유형=유형,
              선택지=선택지, 구분=구분, 수식=_s("new formula ('' removes it)"),
              표시이름=_s("table label"), 긴글={"type": "boolean"}),
         "지원자_수정", field_update),
        ("field_values_get", "Values of one added column: written value and, for formula columns, the "
         "computed value where the cell is empty.",
         _입력(("열",), 열=_s("added column name"),
              지원자_ID들={"type": "array", "items": {"type": "string"},
                       "description": "ids to read (omit: everyone with a written value)"}),
         "지원자_목록", field_values_get),
        ("field_values_set", "Write values into ANY added column for many candidates at once. Each item "
         "needs 이전값 (current value, '' if empty); changed cells are skipped, not overwritten.",
         _입력(("열", "값들"), 열=_s("added column name"),
              값들={"type": "array", "description": "up to 500 items", "items": {
                  "type": "object", "required": ["지원자_ID", "값", "이전값"], "properties": {
                      "지원자_ID": {"type": "string"}, "값": {"type": "string",
                                                         "description": "'' clears the cell"},
                      "이전값": {"type": "string"}}}}),
         "지원자_목록", field_values_set),
    ]


설명서 = r"""
# Added columns (추가한 열) — guide for agents

Audience: you, an LLM agent. Served only through `fields_guide`; humans do not see it.

## What this covers
The candidate table (전체 명단) has BUILT-IN columns extracted from CVs (한글_이름, 현재_소속, 박사_학교, …)
and ADDED columns that people create for their own tracking (e.g. 추천인, 면접관, 연봉 협의). This API is about
ADDED columns. Built-in values are changed with `candidate_update`, never here.

## Rules
1. Column DEFINITIONS: you may change only columns whose `만든이` equals your id (`fields_list` → `me`,
   `내것: true`). Columns made by people are read-only for you, but you may still WRITE THEIR VALUES.
2. You cannot delete columns. If a column you made is no longer needed, tell the human; an admin deletes it in
   the UI (설정 → 표 항목). Deleting would erase every value in it.
3. Write values only when the human asked for them or they follow directly from data you verified
   (CV text, `candidate_get`). Never guess personal information.
4. Values: every item in `field_values_set` carries `이전값` = the value you read (`field_values_get`, '' if
   empty). If someone changed the cell in the meantime, that item fails with "conflict" and is NOT written;
   re-read and decide again. Items are processed independently — check `실패` in the result.
5. Everything is written to the audit log as `agent:<token name>`.

## Column definition
- 이름: internal name; it is what formulas, mail placeholders ({{이름}}) and dashboards use. Avoid spaces
  (use 면접_관 or 면접관); names with spaces must be written as [이름] in formulas. Must not clash with a
  built-in column (fields_list.기본열).
- 유형: 텍스트 (free text) · 선택 (one of 선택지) · 연월 (YYYYMM, '2024.3' is normalized) · 숫자.
- 선택지: required for 선택; a list like ["예정","완료","보류"]. Removing a choice that is in use is rejected.
- 구분: "지원자 정보" (about the person; shown in 전체 명단) or "채용 현황" (about the hiring process; edited
  on the 채용 현황 screen). Writing 채용 현황 values needs the 채용현황_수정 permission.
- 수식 (optional): a ROW-context formula giving the value when the cell is EMPTY; a written value wins.
  Example `=IF(저널_수>=3,"Y","")`. It may use built-in columns and other added columns (no cycles, not
  itself). Validated before saving; "Rejected (nothing saved)" tells you why.
- 표시이름: label in tables (default = 이름). 긴글: multi-line cell.
- Changing 유형/선택지 is rejected if existing values would become invalid; fix the values first.
- Renaming moves the values; it is rejected if another column's formula uses the old name.

## Typical tasks
- "추천인 열 만들고 ○○, △△ 에게 김OO 넣어줘":
  fields_list → field_add(이름="추천인") → candidates_search to find ids → field_values_get(열="추천인",
  지원자_ID들=[…]) → field_values_set(열="추천인", 값들=[{지원자_ID, 값:"김OO", 이전값:""}, …]) → report
  저장/실패 to the human.
- "면접 일정 선택 열 (예정/완료/취소)": field_add(이름="면접_일정", 유형="선택", 선택지=["예정","완료","취소"],
  구분="채용 현황").
- Values in a column someone else made: allowed — field_values_set works on any added column.

## Results
- field_values_set → {저장:[{지원자_ID, 이전값, 새값}], 그대로:[ids already equal], 실패:[{지원자_ID, 이유}]}.
- Typical 이유: "conflict…" (re-read), "'열' 은 다음 중 하나여야 합니다: …" (선택 value not in 선택지),
  "YYYYMM 6자리" (연월), number format (숫자), "없는 지원자".
"""
