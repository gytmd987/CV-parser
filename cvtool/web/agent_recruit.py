"""에이전트(사내 코워크)용 채용 현황 · 조직(부서 · 과제) 도구.

화면(채용 현황 · 부서/과제 관리 · 표 항목)과 같은 저장 함수를 쓴다:
`recruit.start/stop/set_stage/set_assignment/set_note/move_year`, `auth.add_department …`.

덮어쓰기 방지: 고치는 도구는 «지금 값» 을 같이 받는다 (`이전` 묶음). 그사이 사람이
화면에서 바꿨으면 그 항목은 저장하지 않고 지금 값을 돌려준다.

현업(과제 담당) 토큰이면 자기 과제의 지원자만 다룬다 — 화면과 같다.
"""

from __future__ import annotations

from ..auth import can, User
from ..recruit import STAGES, 올해, _연도
from .state import audit, auth, recruit, store


def _오류(말: str):
    from .agent_tools import 도구오류

    return 도구오류(말)


def _부서명() -> dict:
    return {d["id"]: d["이름"] for d in auth.departments()}


def _과제명() -> dict:
    return {p["id"]: p["이름"] for p in auth.projects()}


def _볼수있나(me: User, cid: str, 연도=None) -> bool:
    보이는 = auth.visible_project_ids(me)
    return 보이는 is None or recruit.get(cid, 연도).project_id in 보이는


def _건(p, 부서, 과제) -> dict:
    return {"연도": p.연도, "채용중": p.시작함, "시작일시": p.채용시작일시,
            "부서_id": p.부서_id, "부서": 부서.get(p.부서_id, ""),
            "과제_id": p.project_id, "과제": 과제.get(p.project_id, ""),
            "단계": {s: p.단계상태.get(s, "") for s in STAGES},
            "최종상태": p.최종상태 if (p.시작함 or p.단계상태) else "미시작",
            "채용_비고": p.채용_비고, "갱신일시": p.갱신일시, "갱신자": p.갱신자}


def _연도값(args: dict, 키: str = "연도", 필수: bool = False):
    값 = args.get(키)
    if 값 in (None, ""):
        if 필수:
            raise _오류(f"'{키}' (입사 목표 연도, e.g. {올해()}) is required.")
        return None
    try:
        return _연도(값)
    except ValueError as exc:
        raise _오류(str(exc)) from None


def _지원자(me: User, args: dict):
    cid = str(args.get("지원자_ID") or "").strip()
    rec = store.get(cid) if cid else None
    if rec is None:
        raise _오류(f"No candidate {cid!r}. Use candidates_search.")
    if not _볼수있나(me, cid):
        raise _오류("This token may not see that candidate (not in its projects).")
    return rec


# --- 읽기 --------------------------------------------------------------------------------
def recruit_guide(me: User, args: dict) -> dict:
    return {"guide": 설명서}


def recruit_list(me: User, args: dict) -> dict:
    연도 = None if str(args.get("연도") or "") == "all" else (_연도값(args) or 올해())
    부서, 과제 = _부서명(), _과제명()
    보이는 = auth.visible_project_ids(me)
    이름 = {r.지원자_ID: (r.한글_이름 or r.영문_이름) for r in store.list_all()}
    줄 = []
    for cid, p in recruit.all(연도).items():
        if not p.시작함 or cid not in 이름:
            continue
        if 보이는 is not None and p.project_id not in 보이는:
            continue
        줄.append({"지원자_ID": cid, "이름": 이름[cid], **_건(p, 부서, 과제)})
    줄.sort(key=lambda x: (x["최종상태"].endswith("불합격"), x["이름"]))
    return {"연도": 연도 or "all", "있는연도": recruit.years(), "올해": 올해(),
            "인원": len(줄), "채용": 줄}


def recruit_get(me: User, args: dict) -> dict:
    rec = _지원자(me, args)
    부서, 과제 = _부서명(), _과제명()
    대표 = recruit.get(rec.지원자_ID)
    return {"지원자_ID": rec.지원자_ID, "이름": rec.한글_이름 or rec.영문_이름,
            "대표건_연도": 대표.연도,
            "건들": [_건(p, 부서, 과제) for p in recruit.건들(rec.지원자_ID)]}


def org_list(me: User, args: dict) -> dict:
    return {"부서": [{"부서_id": d["id"], "이름": d["이름"],
                    "과제": [{"과제_id": p["id"], "이름": p["이름"],
                             "배정된_채용건": recruit.쓰는건수(project_id=p["id"])}
                            for p in auth.projects(d["id"])],
                    "배정된_채용건": recruit.쓰는건수(부서_id=d["id"])}
                   for d in auth.departments()],
            "단계": list(STAGES), "상태": recruit.statuses()}


# --- 채용 시작 · 내리기 · 고치기 ------------------------------------------------------------
def recruit_start(me: User, args: dict) -> dict:
    연도 = _연도값(args, 필수=True)
    결과 = []
    for cid in dict.fromkeys(str(x) for x in (args.get("지원자_ID들") or [])):
        if store.get(cid) is None or not _볼수있나(me, cid):
            결과.append({"지원자_ID": cid, "결과": "없는 지원자"})
            continue
        if recruit.start(cid, me.아이디, 연도):
            audit.record(me.아이디, "채용현황", cid, 항목="채용 절차", 이전값="",
                         새값=f"채용 중 ({연도}년 입사 목표)", 비고="채용 시작 (사내 코워크)")
            결과.append({"지원자_ID": cid, "결과": "시작함"})
        else:
            결과.append({"지원자_ID": cid, "결과": "이미 그 해 채용 중"})
    if not 결과:
        raise _오류("지원자_ID들 is empty.")
    return {"연도": 연도, "결과": 결과}


def recruit_stop(me: User, args: dict) -> dict:
    연도 = _연도값(args)
    결과 = []
    for cid in dict.fromkeys(str(x) for x in (args.get("지원자_ID들") or [])):
        if store.get(cid) is None or not _볼수있나(me, cid):
            결과.append({"지원자_ID": cid, "결과": "없는 지원자"})
            continue
        해들 = [연도] if 연도 else [p.연도 for p in recruit.건들(cid) if p.시작함]
        내림 = [y for y in 해들 if recruit.stop(cid, me.아이디, y)]
        for y in 내림:
            audit.record(me.아이디, "채용현황", cid, 항목="채용 절차",
                         이전값=f"채용 중 ({y}년 입사 목표)", 새값="", 비고="채용 현황에서 내림 (사내 코워크)")
        결과.append({"지원자_ID": cid, "결과": f"내림 {내림}" if 내림 else "채용 중인 건 없음"})
    if not 결과:
        raise _오류("지원자_ID들 is empty.")
    return {"결과": 결과, "알림": "진행 기록은 지우지 않았습니다. 다시 시작하면 이어집니다."}


def recruit_update(me: User, args: dict) -> dict:
    """한 사람의 한 해 채용 건을 고친다. 바꿀 것마다 «이전» 값이 지금과 같아야 한다."""
    rec = _지원자(me, args)
    cid = rec.지원자_ID
    연도 = _연도값(args, 필수=True)
    p = recruit.get(cid, 연도)
    if p.연도 is None or not (p.시작함 or p.단계상태 or p.부서_id or p.채용_비고):
        raise _오류(f"{cid} has no {연도} hiring case. Start it with recruit_start first.")
    if not _볼수있나(me, cid, 연도):
        raise _오류("This token may not change that candidate.")
    이전 = args.get("이전") or {}
    if not isinstance(이전, dict):
        raise _오류("'이전' must be an object with the current values you read via recruit_get.")
    부서, 과제 = _부서명(), _과제명()
    지금 = _건(p, 부서, 과제)
    충돌, 바뀜 = [], []

    def 같나(키: str, 현재) -> bool:
        if 키 not in 이전:
            충돌.append({"항목": 키, "이유": "이전 value missing", "지금값": 현재})
            return False
        if str(이전[키] or "") != str(현재 if 현재 is not None else ""):
            충돌.append({"항목": 키, "이유": "conflict: changed since you read it", "지금값": 현재})
            return False
        return True

    단계들 = args.get("단계") or {}
    if 단계들:
        if not can(me, "채용현황_수정"):
            raise _오류("This token may not change hiring stages.")
        for 단계, 상태 in 단계들.items():
            if 단계 not in STAGES:
                raise _오류(f"Unknown stage {단계!r}. Stages: {list(STAGES)}")
            if 상태 not in recruit.statuses():
                raise _오류(f"상태 must be one of {recruit.statuses()} ('' = not started).")
            if not 같나(단계, 지금["단계"][단계]):
                continue
            전 = recruit.set_stage(cid, 단계, 상태, me.아이디, 연도)
            if 전 != 상태:
                audit.record(me.아이디, "채용현황", cid, 항목=단계, 이전값=전, 새값=상태,
                             비고=f"{연도}년 건 (사내 코워크)")
                바뀜.append(f"{단계}: {전 or '(빈칸)'} → {상태 or '(빈칸)'}")
    if "채용_비고" in args:
        if not can(me, "채용현황_수정"):
            raise _오류("This token may not change 채용_비고.")
        if 같나("채용_비고", 지금["채용_비고"]):
            새 = str(args.get("채용_비고") or "")
            전 = recruit.set_note(cid, 새, me.아이디, 연도)
            if 전 != 새:
                audit.record(me.아이디, "채용현황", cid, 항목="채용_비고", 이전값=전, 새값=새,
                             비고=f"{연도}년 건 (사내 코워크)")
                바뀜.append("채용_비고")
    if "부서_id" in args or "과제_id" in args:
        if not can(me, "지원자_수정"):
            raise _오류("This token may not assign departments/projects.")
        ok = 같나("부서_id", 지금["부서_id"]) & 같나("과제_id", 지금["과제_id"])
        if ok:
            새부서 = args.get("부서_id", p.부서_id)
            새과제 = args.get("과제_id", p.project_id)
            새부서 = int(새부서) if 새부서 not in (None, "") else None
            새과제 = int(새과제) if 새과제 not in (None, "") else None
            if 새부서 is not None and 새부서 not in 부서:
                raise _오류(f"Unknown 부서_id {새부서}. See org_list.")
            if 새과제 is not None:
                소속 = {x["id"] for x in auth.projects(새부서)} if 새부서 else set()
                if 새과제 not in 소속:
                    raise _오류(f"과제_id {새과제} does not belong to 부서_id {새부서}. See org_list.")
            옛 = recruit.set_assignment(cid, 새부서, 새과제, me.아이디, 연도)
            if 옛 != (새부서, 새과제):
                audit.record(me.아이디, "채용현황", cid, 항목="부서/과제",
                             이전값=f"{옛[0]}/{옛[1]}", 새값=f"{새부서}/{새과제}",
                             비고=f"{연도}년 건 (사내 코워크)")
                바뀜.append("부서/과제")
    if args.get("새연도") not in (None, ""):
        새연도 = _연도값(args, "새연도")
        if 새연도 != 연도:
            try:
                recruit.move_year(cid, 연도, 새연도, me.아이디)
            except ValueError as exc:
                raise _오류(f"{exc} (other changes in this call were saved: {바뀜})") from None
            audit.record(me.아이디, "채용현황", cid, 항목="입사 목표 연도", 이전값=str(연도),
                         새값=str(새연도), 비고="사내 코워크")
            바뀜.append(f"연도 {연도} → {새연도}")
            연도 = 새연도
    return {"지원자_ID": cid, "바뀜": 바뀜, "충돌": 충돌,
            "지금": _건(recruit.get(cid, 연도), _부서명(), _과제명())}


# --- 조직 · 설정 ---------------------------------------------------------------------------
def org_update(me: User, args: dict) -> dict:
    """부서 · 과제 추가 / 이름 바꾸기 / 지우기 (쓰는 곳이 있으면 지우지 않는다)."""
    무엇 = str(args.get("무엇") or "")
    try:
        if 무엇 == "부서추가":
            did = auth.add_department(str(args.get("이름") or ""))
            audit.record(me.아이디, "과제", str(args.get("이름")), 비고="부서 추가 (사내 코워크)")
            return {"부서_id": did}
        if 무엇 == "과제추가":
            did = int(args.get("부서_id") or 0)
            if did not in _부서명():
                raise _오류("Unknown 부서_id. See org_list.")
            pid = auth.add_project(did, str(args.get("이름") or ""))
            audit.record(me.아이디, "과제", str(args.get("이름")), 비고="과제 추가 (사내 코워크)")
            return {"과제_id": pid}
        if 무엇 == "부서이름":
            전 = auth.rename_department(int(args.get("부서_id") or 0), str(args.get("이름") or ""))
            audit.record(me.아이디, "과제", str(args.get("이름")), 항목="부서 이름", 이전값=전,
                         새값=str(args.get("이름")), 비고="사내 코워크")
            return {"이전": 전}
        if 무엇 == "과제이름":
            전 = auth.rename_project(int(args.get("과제_id") or 0), str(args.get("이름") or ""))
            audit.record(me.아이디, "과제", str(args.get("이름")), 항목="과제 이름", 이전값=전,
                         새값=str(args.get("이름")), 비고="사내 코워크")
            return {"이전": 전}
        if 무엇 == "부서지우기":
            did = int(args.get("부서_id") or 0)
            if did not in _부서명():
                raise _오류("Unknown 부서_id.")
            if auth.projects(did) or recruit.쓰는건수(부서_id=did):
                raise _오류("Refused: the department still has projects or assigned hiring cases. "
                          "Reassign them first (org_list shows counts).")
            이름 = _부서명()[did]
            auth.delete_department(did)
            audit.record(me.아이디, "과제", 이름, 비고="부서 삭제 (사내 코워크)")
            return {"지움": 이름}
        if 무엇 == "과제지우기":
            pid = int(args.get("과제_id") or 0)
            if pid not in _과제명():
                raise _오류("Unknown 과제_id.")
            if recruit.쓰는건수(project_id=pid):
                raise _오류("Refused: hiring cases are assigned to this project. Reassign them first.")
            if auth.과제사용자수(pid):
                raise _오류("Refused: user accounts (현업) are linked to this project. "
                          "An admin must unlink them in the UI first.")
            이름 = _과제명()[pid]
            auth.delete_project(pid)
            audit.record(me.아이디, "과제", 이름, 비고="과제 삭제 (사내 코워크)")
            return {"지움": 이름}
    except (ValueError, TypeError) as exc:
        raise _오류(str(exc)) from None
    raise _오류("무엇 must be 부서추가 | 과제추가 | 부서이름 | 과제이름 | 부서지우기 | 과제지우기.")


def recruit_statuses_set(me: User, args: dict) -> dict:
    목록 = args.get("상태들")
    if not isinstance(목록, list):
        raise _오류("상태들 must be a list, e.g. [\"\", \"진행중\", \"합격\", \"불합격\", \"보류\"].")
    try:
        전 = recruit.set_statuses([str(x) for x in 목록])
    except ValueError as exc:
        raise _오류(f"Rejected: {exc}") from None
    후 = recruit.statuses()
    if 전 != 후:
        audit.record(me.아이디, "표항목", "단계 상태", 항목="선택지",
                     이전값=" | ".join(x for x in 전 if x), 새값=" | ".join(x for x in 후 if x),
                     비고="사내 코워크")
    return {"상태": 후}


def recruit_columns_set(me: User, args: dict) -> dict:
    from .columns import 열목록

    열들 = args.get("열들")
    아는 = {c for _g, c, _a in 열목록()}
    if not isinstance(열들, list) or not 열들:
        raise _오류("열들 must be a non-empty ordered list of column names.")
    모름 = [c for c in 열들 if c not in 아는]
    if 모름:
        raise _오류(f"Unknown columns: {모름}. See fields_list / dash_reference.")
    전 = recruit.columns()
    recruit.set_columns([str(c) for c in 열들])
    audit.record(me.아이디, "채용현황", "(표 열)", 이전값=", ".join(전), 새값=", ".join(열들),
                 비고="열 구성 변경 (사내 코워크)")
    return {"열": recruit.columns()}


# --- 도구 정의 ---------------------------------------------------------------------------
def 도구목록():
    from .agent_tools import _입력

    def s(d):
        return {"type": "string", "description": d}

    def i(d):
        return {"type": "integer", "description": d}

    ids = {"type": "array", "items": {"type": "string"}, "description": "candidate ids"}
    연도 = {"type": "integer", "description": "입사 목표 연도 (hiring case year), e.g. 2027"}
    return [
        ("recruit_guide", "READ FIRST before hiring-status (채용 현황) or org work: model of hiring cases "
         "per target year, stages, conflict protocol.", _입력(), "지원자_목록", recruit_guide),
        ("recruit_list", "People being hired in one 입사 목표 연도 (default this year; 'all' = each person's "
         "current case) with stages, 최종상태, 부서/과제, 채용_비고.",
         _입력(연도={"description": "year or 'all'", "anyOf": [{"type": "integer"}, {"type": "string"}]}),
         "지원자_목록", recruit_list),
        ("recruit_get", "All hiring cases (every year) of one candidate. Use its values as 이전 for recruit_update.",
         _입력(("지원자_ID",), 지원자_ID=s("candidate id")), "지원자_목록", recruit_get),
        ("org_list", "Departments and their projects (ids, assigned case counts), stage names and allowed statuses.",
         _입력(), "지원자_목록", org_list),
        ("recruit_start", "Start hiring for candidates with a target year (creates that year's case; past "
         "years stay as history).", _입력(("지원자_ID들", "연도"), 지원자_ID들=ids, 연도=연도),
         "채용현황_수정", recruit_start),
        ("recruit_stop", "Remove candidates from 채용 현황 (records kept). With 연도 only that year's case, "
         "otherwise every active case.", _입력(("지원자_ID들",), 지원자_ID들=ids, 연도=연도),
         "채용현황_수정", recruit_stop),
        ("recruit_update", "Change ONE candidate's case of ONE year: stages, 채용_비고, 부서/과제, or move it to "
         "another year (새연도). Every changed item needs its current value in 이전; changed-meanwhile items "
         "are skipped and reported in 충돌.",
         _입력(("지원자_ID", "연도", "이전"), 지원자_ID=s("candidate id"), 연도=연도,
              이전={"type": "object", "description": "current values from recruit_get for the keys you change: "
                    "stage names, 채용_비고, 부서_id, 과제_id"},
              단계={"type": "object", "description": '{"서류 검토": "합격", "전화 면접": "진행중"}'},
              채용_비고=s("new note ('' clears)"), 부서_id=i("department id or null"),
              과제_id=i("project id (must belong to 부서_id) or null"), 새연도=연도),
         "채용현황_수정", recruit_update),
        ("org_update", "Departments/projects used for assignment: 부서추가, 과제추가, 부서이름, 과제이름, "
         "부서지우기, 과제지우기 (deleting is refused while anything uses it).",
         _입력(("무엇",), 무엇={"type": "string", "enum": ["부서추가", "과제추가", "부서이름", "과제이름",
                                                      "부서지우기", "과제지우기"]},
              이름=s("name (add/rename)"), 부서_id=i("department id"), 과제_id=i("project id")),
         "부서과제_관리", org_update),
        ("recruit_statuses_set", "Set the status choices shared by all stages. '', 합격, 불합격 are mandatory; "
         "statuses in use cannot be removed.",
         _입력(("상태들",), 상태들={"type": "array", "items": {"type": "string"}}), "지원자_수정",
         recruit_statuses_set),
        ("recruit_columns_set", "Set which columns the 채용 현황 table shows, in order.",
         _입력(("열들",), 열들={"type": "array", "items": {"type": "string"}}), "지원자_수정",
         recruit_columns_set),
    ]


설명서 = r"""
# Hiring status (채용 현황) & organization — guide for agents

Audience: you, an LLM agent. Served only through `recruit_guide`; humans do not see it.

## Model
- A HIRING CASE = (candidate, 입사 목표 연도 = target joining year). One person can have cases in several years
  (e.g. rejected for 2026, re-applying for 2027). Past cases stay as history.
- A case is "채용 중" (active) once started; `recruit_stop` deactivates it without deleting anything.
- Each case has 4 stages in fixed order: 서류 검토 → 전화 면접 → 기술 면접 → HR 면접. Each stage has a status
  from `org_list.상태` ('' = not started; 합격; 불합격; plus custom ones like 진행중, 보류).
- 최종상태 is derived, never set directly: first 불합격 stage → "<stage> 불합격"; HR 면접 합격 → "최종 합격";
  otherwise "<last stage with a status> <status>"; nothing → "미시작".
- 부서/과제 assignment: 과제 must belong to the chosen 부서 (`org_list`).
- 채용_비고 is a note about THIS hiring case (not about the person; that is the built-in 비고 column).
- When no year is given, screens and other tools use the person's "대표 건" = latest active case.

## Rules
1. Change hiring data only when the human asked, or to record a decision the human stated. Never infer a pass
   or fail yourself.
2. Conflict protocol for `recruit_update`: first `recruit_get`, then send `이전` with the CURRENT values of
   every key you change (stage names, 채용_비고, 부서_id, 과제_id). If a human changed one meanwhile, that item
   is NOT written and appears in `충돌` with `지금값`; re-read and ask the human if unsure.
3. Moving a case to another year (`새연도`) keeps its stages; it fails if the person already has a case
   in that year.
4. Department/project deletion is refused while hiring cases or projects use it. Reassign first.
5. A token of a project member (현업) only sees candidates of its projects; others look nonexistent.
6. Everything goes to the audit log as `agent:<token name>`.

## Typical calls
- "올해 채용 중인 사람 보여줘": recruit_list(연도=<this year>)
- "김OO 서류 합격 처리": candidates_search → recruit_get → recruit_update(지원자_ID, 연도,
  단계={"서류 검토":"합격"}, 이전={"서류 검토": <current>})
- "이 3명 2027년 채용 시작": recruit_start(지원자_ID들=[…], 연도=2027)
- "박OO 은 내년 입사로": recruit_update(…, 연도=2026, 새연도=2027, 이전={})
- "소재분석 부서에 이 사람 배정": org_list → recruit_update(…, 부서_id, 과제_id or null,
  이전={"부서_id": <current>, "과제_id": <current>})
"""
