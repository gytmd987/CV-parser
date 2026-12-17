"""에이전트(사내 코워크)용 나머지 관리 도구 — 메일 **발송은 없다.**

    지원자 관리 : 재분석 · 빈 항목 채우기 · 등록년도 · 수상 목록 · 대표 논문 · 사전 따라가기 · 첨부파일
    표 모양     : 열의 표시 이름 · 숨김 · 순서 · 긴 글
    명칭 관리   : 표기 지우기 · 등급 열 켜고 끄기
    과제        : 과제 파일 다듬기(쓸 과제 · 필드 고르기) · 다듬기 되돌리기
    메일        : 템플릿 보기 · 만들기 · 고치기 · 지우기(자기가 만든 것만) · 첨부 · 발송 이력 · 안 보낸 사람

화면과 같은 저장 함수 · 검사를 쓴다. 완전히 지우는 일은 자기가 만든 것(첨부 · 메일 템플릿)만.
"""

from __future__ import annotations

import base64

from ..auth import User
from .state import audit, mailing, registry, store


def _오류(말: str):
    from .agent_tools import 도구오류

    return 도구오류(말)


def _지원자(args: dict):
    cid = str(args.get("지원자_ID") or "").strip()
    rec = store.get(cid) if cid else None
    if rec is None:
        raise _오류(f"No candidate {cid!r}. Use candidates_search.")
    return rec


def manage_guide(me: User, args: dict) -> dict:
    return {"guide": 설명서}


# --- 지원자 관리 ---------------------------------------------------------------------------
def candidate_reanalyze(me: User, args: dict) -> dict:
    from .jobs import _enqueue

    rec = _지원자(args)
    meta = store.meta(rec.지원자_ID) or {}
    if not meta.get("원본보유"):
        raise _오류("No stored original file for this candidate; it cannot be re-analyzed. "
                  "Upload the CV again with cv_upload.")
    store.clear_reviews(rec.지원자_ID)
    _enqueue(meta.get("원본_파일명") or rec.지원자_ID, rec.지원자_ID, meta["저장_파일명"], "재분석")
    audit.record(me.아이디, "지원자", rec.지원자_ID, 비고="재분석 요청 (사내 코워크)")
    return {"지원자_ID": rec.지원자_ID, "알림": "재분석 대기열에 올렸습니다. 손으로 고친 값과 검토 확인 "
            "기록은 새 분석 결과로 바뀝니다. AI 분석 모드가 사내 코워크면 cv_pending 에 나옵니다."}


def candidates_fill(me: User, args: dict) -> dict:
    from .jobs import _enqueue, 채우기메모, 채울항목

    남은 = store.fill_targets(채울항목)
    for cid, 파일명, 저장 in 남은:
        _enqueue(파일명, cid, 저장, 채우기메모)
    audit.record(me.아이디, "지원자", f"{len(남은)}명", 비고="빈 항목 채우기 시작 (사내 코워크)")
    return {"올림": len(남은), "항목": list(채울항목),
            "알림": "비어 있는 칸만 채웁니다. 사내 코워크 모드면 cv_pending 에 «빈 항목 채우기» 로 나옵니다."}


def candidate_year(me: User, args: dict) -> dict:
    rec = _지원자(args)
    전 = store.year_of(rec.지원자_ID)
    if str(args.get("이전") or "") != (전 or ""):
        raise _오류(f"Conflict: 등록년도 is now {전!r}, you sent 이전={args.get('이전')!r}.")
    try:
        store.set_year(rec.지원자_ID, str(args.get("년도") or ""))
    except ValueError as exc:
        raise _오류(str(exc)) from None
    새 = store.year_of(rec.지원자_ID)
    if 전 != 새:
        audit.record(me.아이디, "지원자", rec.지원자_ID, 항목="등록년도", 이전값=전, 새값=새, 비고="사내 코워크")
    return {"지원자_ID": rec.지원자_ID, "등록년도": 새}


def candidate_awards_get(me: User, args: dict) -> dict:
    rec = _지원자(args)
    return {"지원자_ID": rec.지원자_ID, "수상": [a.model_dump() for a in rec.수상]}


def candidate_awards_set(me: User, args: dict) -> dict:
    """수상 목록을 통째로 바꾼다. 지금 목록(이전)이 그대로여야 한다."""
    from ..edit import ValidationError, validate_award

    rec = _지원자(args)
    지금 = [a.model_dump() for a in rec.수상]
    if args.get("이전") != 지금:
        raise _오류("Conflict: the award list changed since you read it (or 이전 is missing). "
                  "Call candidate_awards_get and resend with 이전 = that list.")
    새목록 = []
    for i, x in enumerate(args.get("수상") or [], start=1):
        if not isinstance(x, dict):
            raise _오류("수상 items must be {상명, 수여처, 연월}.")
        try:
            상 = validate_award({k: str(x.get(k) or "") for k in ("상명", "수여처", "연월")})
        except ValidationError as exc:
            raise _오류(f"Rejected (nothing saved): 수상 #{i} — {exc}") from None
        if 상 is not None:
            새목록.append(상)
    rec.수상 = 새목록
    store.save(rec)
    audit.record(me.아이디, "지원자", rec.지원자_ID, 항목="수상", 이전값=str(len(지금)) + "건",
                 새값=str(len(새목록)) + "건", 비고="수상 목록 (사내 코워크)")
    return {"지원자_ID": rec.지원자_ID, "수상": [a.model_dump() for a in 새목록]}


def candidate_rep_papers(me: User, args: dict) -> dict:
    """대표 논문 고르기. 번호 없이 부르면 고를 수 있는 논문 목록만 돌려준다."""
    from ..names import LIST_TIERS

    rec = _지원자(args)
    보기 = rec.papers_view(registry)
    목록 = []
    for i, (p, v) in enumerate(zip(rec.논문, 보기), start=1):
        고를수있음 = v["등급"] not in LIST_TIERS and v["주저자"] and v["게재상태"] != "심사중"
        목록.append({"번호": i, "제목": p.제목, "제출처": p.제출처, "연도": p.연도, "등급": v["등급"],
                   "주저자": bool(v["주저자"]), "대표": p.대표, "고를수있음": bool(고를수있음)})
    if args.get("번호들") is None:
        return {"지원자_ID": rec.지원자_ID, "논문": 목록,
                "규칙": "대표 논문은 최우수 · 우수가 아닌 1저자 게재 논문만 고를 수 있습니다."}
    고른 = {int(x) for x in args.get("번호들") or []}
    안됨 = sorted(n for n in 고른 if not any(x["번호"] == n and x["고를수있음"] for x in 목록))
    if 안됨:
        raise _오류(f"These papers cannot be 대표: {안됨} (최우수/우수, not first author, or under review).")
    전 = [x["번호"] for x in 목록 if x["대표"]]
    for x, p in zip(목록, rec.논문):
        if x["고를수있음"]:
            p.대표 = x["번호"] in 고른
    후 = [i for i, p in enumerate(rec.논문, start=1) if p.대표]
    if 전 != 후:
        store.save(rec)
        이름들 = lambda 번호들: ", ".join(rec.논문[i - 1].제출처 for i in 번호들) or "(없음)"
        audit.record(me.아이디, "지원자", rec.지원자_ID, 항목="대표 논문", 이전값=이름들(전), 새값=이름들(후),
                     비고="사내 코워크")
    return {"지원자_ID": rec.지원자_ID, "대표": 후}


def candidate_research_status(me: User, args: dict) -> dict:
    """논문 게재상태 · 특허 상태만 고친다. 목록 없이 부르면 번호 · 지금 상태를 돌려준다."""
    from ..edit import ValidationError, 실적상태_바꾸기
    from ..schemas import 게재상태_ENUM, 특허상태_ENUM

    rec = _지원자(args)

    def 지금():
        return {"지원자_ID": rec.지원자_ID,
                "논문": [{"번호": i, "제목": p.제목, "제출처": p.제출처, "연도": p.연도, "게재상태": p.게재상태}
                       for i, p in enumerate(rec.논문, start=1)],
                "특허": [{"번호": i, "제목": t.제목, "특허번호": t.번호, "국가": t.국가, "연도": t.연도,
                        "상태": t.상태} for i, t in enumerate(rec.특허, start=1)],
                "고를수있는값": {"게재상태": list(게재상태_ENUM), "특허상태": list(특허상태_ENUM)}}

    if args.get("논문") is None and args.get("특허") is None:
        return 지금()

    def 묶음(목록, 키: str) -> dict:
        나온것 = {}
        for x in 목록 or []:
            if not isinstance(x, dict) or "번호" not in x or 키 not in x or "이전" not in x:
                raise _오류(f"Each item needs {{번호, {키}, 이전}} (이전 = the value you read).")
            나온것[int(x["번호"])] = (str(x[키]), str(x["이전"]))
        return 나온것

    try:
        바뀜, 충돌 = 실적상태_바꾸기(rec, 묶음(args.get("논문"), "게재상태"), 묶음(args.get("특허"), "상태"))
    except ValidationError as exc:
        raise _오류(f"Rejected (nothing saved): {exc}") from None
    if 바뀜:
        store.save(rec)
        for 말 in 바뀜:
            audit.record(me.아이디, "지원자", rec.지원자_ID, 항목="논문 · 특허 상태", 새값=말, 비고="사내 코워크")
    return {"바뀜": 바뀜, "충돌": 충돌, **지금()}


def candidate_unpin(me: User, args: dict) -> dict:
    from ..edit import REGISTRY_FIELDS, 사전_따라가기

    rec = _지원자(args)
    항목 = str(args.get("항목") or "")
    if 항목 not in REGISTRY_FIELDS:
        raise _오류(f"항목 must be one of {sorted(REGISTRY_FIELDS)}.")
    전, 후 = 사전_따라가기(rec, 항목, registry)
    if 전 != 후:
        store.save(rec)
        audit.record(me.아이디, "지원자", rec.지원자_ID, 항목=항목, 이전값=전, 새값=후,
                     비고="사전 따라가기 (사내 코워크)")
    return {"지원자_ID": rec.지원자_ID, "항목": 항목, "이전": 전, "지금": 후}


def attachments(me: User, args: dict) -> dict:
    rec = _지원자(args)
    무엇 = str(args.get("무엇") or "목록")
    if 무엇 == "목록":
        return {"첨부": [{"id": a["id"], "파일명": a["파일명"], "올린이": a.get("올린이", ""),
                        "올린때": a.get("올린일시", ""), "내것": a.get("올린이") == me.아이디}
                       for a in store.attachments(rec.지원자_ID)]}
    if 무엇 == "추가":
        from ..fsutil import safe_filename

        이름 = safe_filename(str(args.get("파일명") or ""))
        try:
            내용 = base64.b64decode(str(args.get("내용_base64") or ""), validate=True)
        except ValueError:
            raise _오류("내용_base64 is not valid base64.") from None
        try:
            aid = store.add_attachment(rec.지원자_ID, 이름, 내용, me.아이디)
        except ValueError as exc:
            raise _오류(str(exc)) from None
        audit.record(me.아이디, "지원자", rec.지원자_ID, 항목="첨부파일", 새값=이름, 비고="사내 코워크")
        return {"id": aid, "파일명": 이름}
    if 무엇 == "지우기":
        a = store.attachment(int(args.get("id") or 0))
        if a is None or a["지원자_ID"] != rec.지원자_ID:
            raise _오류("No such attachment for this candidate.")
        if a.get("올린이") != me.아이디:
            raise _오류("You may only delete attachments you uploaded (deletion is permanent).")
        이름 = store.delete_attachment(a["id"])
        audit.record(me.아이디, "지원자", rec.지원자_ID, 항목="첨부파일 삭제", 이전값=이름, 비고="사내 코워크")
        return {"지움": 이름}
    raise _오류("무엇 must be 목록 | 추가 | 지우기.")


# --- 표 모양 · 명칭 ------------------------------------------------------------------------
def columns_config(me: User, args: dict) -> dict:
    """열의 표시 이름 · 숨김 · 순서 · 긴 글. 바꿀 열만 보낸다."""
    from .columns import 열목록

    구분 = {c: g for g, c, _a in 열목록()}
    if not args.get("열들"):
        설정 = store.column_config()
        return {"열": [{"이름": c, "구분": g, "화면이름": store.label(c),
                       "숨김": bool(설정.get(c, {}).get("숨김")),
                       "순서": 설정.get(c, {}).get("순서") or 0, "긴글": c in store.긴글열()}
                      for c, g in 구분.items()]}
    바뀜 = []
    for x in args["열들"]:
        if not isinstance(x, dict) or x.get("이름") not in 구분:
            raise _오류(f"Unknown column {x!r}. Call columns_config without 열들 to list them.")
        c = x["이름"]
        옛 = store.column_config().get(c, {})
        store.set_column(c, 표시이름=str(x["화면이름"]) if "화면이름" in x else None,
                         숨김=bool(x["숨김"]) if "숨김" in x else None,
                         순서=int(x["순서"] or 0) if "순서" in x else None,
                         긴글=bool(x["긴글"]) if "긴글" in x else None)
        새 = store.column_config().get(c, {})
        for 항목, 키 in (("표에 보일 이름", "표시이름"), ("숨김", "숨김"), ("순서", "순서"), ("긴 글", "긴글")):
            if 옛.get(키) != 새.get(키):
                audit.record(me.아이디, "표항목", c, 항목=항목, 이전값=str(옛.get(키) or ""),
                             새값=str(새.get(키) or ""), 비고="사내 코워크")
                바뀜.append(f"{c}:{항목}")
    return {"바뀜": 바뀜}


def names_forget(me: User, args: dict) -> dict:
    try:
        지운 = registry.forget(int(args.get("표기_id") or 0))
    except (ValueError, TypeError):
        지운 = ""
    if not 지운:
        raise _오류("No such spelling id (names_list → 표기[].id).")
    audit.record(me.아이디, "명칭", 지운, 비고="표기 삭제 (사내 코워크)")
    return {"지움": 지운, "알림": "CV 에 다시 나오면 새로 등록됩니다."}


def names_tier_columns(me: User, args: dict) -> dict:
    등급들 = [t["이름"] for t in registry.tiers() if t["이름"] != "미분류"]
    if args.get("켤것") is None:
        return {"등급": [{"이름": t["이름"], "열로_보임": bool(t["표에_표시"])}
                       for t in registry.tiers() if t["이름"] != "미분류"]}
    켤것 = set(args.get("켤것") or [])
    모름 = sorted(켤것 - set(등급들))
    if 모름:
        raise _오류(f"Unknown tiers {모름}. Tiers: {등급들}.")
    for t in 등급들:
        registry.set_tier_column(t, t in 켤것)
    audit.record(me.아이디, "명칭", "등급 열", 새값=", ".join(sorted(켤것)), 비고="사내 코워크")
    return {"켬": sorted(켤것)}


# --- 과제 다듬기 ---------------------------------------------------------------------------
def projects_curate(me: User, args: dict) -> dict:
    from .. import projects as P
    from .jobs import 과제목록, 다듬은파일, 원본과제경로

    무엇 = str(args.get("무엇") or "보기")
    if 무엇 == "되돌리기":
        다듬 = 다듬은파일()
        있었나 = 다듬.is_file()
        다듬.unlink(missing_ok=True)
        과제목록(다시=True)
        if 있었나:
            audit.record(me.아이디, "과제", str(다듬), 비고="다듬은 과제 파일 삭제 (사내 코워크)")
        return {"되돌림": 있었나, "알림": "매칭은 다시 원본 과제 파일을 씁니다."}
    try:
        항목 = P.raw_items(P.read_json(원본과제경로()))
    except P.ProjectsError as exc:
        raise _오류(str(exc)) from None
    if 무엇 == "보기":
        메타 = P.curated_meta(다듬은파일())
        return {"과제": [{"키": P.item_key(k, x), "이름": (p.이름 if p else ""), "담당": (p.담당 if p else "")}
                       for k, x in 항목 for p in [P.to_project(x, k)]],
                "필드": [{"이름": f.이름, "라벨": f.라벨, "채운수": f.채운수, "전체수": f.전체수, "필수": f.필수}
                       for f in P.field_stats(항목)],
                "지금_다듬은것": 메타 or None}
    if 무엇 == "저장":
        키들 = set(args.get("키들") or [])
        필드 = set(args.get("필드들") or [])
        if not 키들:
            raise _오류("키들 (projects to keep) must not be empty.")
        고른것 = P.curate(항목, 키들, 필드 or None)
        if not 고른것:
            raise _오류("Nothing would remain with these keys/fields.")
        원본 = P.resolve_path(원본과제경로())
        위치 = P.save_curated(다듬은파일(), 고른것, 출처=str(원본 or ""), 만든이=me.아이디)
        과제목록(다시=True)
        audit.record(me.아이디, "과제", str(위치), 항목="과제 파일 다듬기",
                     새값=f"과제 {len(고른것)}개 · 필드 {len(필드)}종", 비고="사내 코워크")
        return {"남긴_과제": len(고른것),
                "알림": "이제 매칭은 다듬은 파일을 씁니다. 이미 맞춰본 지원자는 match_task 로 다시 맞추세요."}
    raise _오류("무엇 must be 보기 | 저장 | 되돌리기.")


# --- 메일 (발송 없음) ------------------------------------------------------------------------
def _템플릿(tid) -> object:
    try:
        t = mailing.template(int(tid or 0))
    except (TypeError, ValueError):
        t = None
    if t is None:
        raise _오류("No such template (mail_templates).")
    return t


def _템플릿요약(me: User, t) -> dict:
    return {"id": t.id, "이름": t.이름, "제목": t.제목, "받는대상": t.받는대상, "탈락메일": t.탈락메일,
            "보내야_하는_때": t.조건들, "만든이": t.만든이, "내것": t.만든이 == me.아이디,
            "수정일시": t.수정일시}


def mail_templates(me: User, args: dict) -> dict:
    from .pages.mail import MAIL_VAR_NOTES, _mail_var_names
    from .state import recruit

    if args.get("id"):
        t = _템플릿(args["id"])
        return {**_템플릿요약(me, t), "본문": t.본문, "참조": t.참조, "CV첨부": t.CV첨부,
                "지원자첨부": t.지원자첨부, "그림방식": t.그림보내기,
                "첨부": [{"id": a["id"], "파일명": a["파일명"]} for a in mailing.attachments(t.id)],
                "자리표시자": t.placeholders()}
    return {"템플릿": [_템플릿요약(me, t) for t in mailing.templates()],
            "쓸수있는_자리표시자": _mail_var_names(), "자리표시자_설명": MAIL_VAR_NOTES,
            "보내야_하는_때_선택지": recruit.발송조건들()}


def mail_template_save(me: User, args: dict) -> dict:
    """새 템플릿(id 없음) 또는 자기가 만든 템플릿 고치기. 발송은 하지 않는다."""
    from ..mailing import RECIPIENT_KINDS
    from .pages.mail import _고른조건

    조건 = args.get("보내야_하는_때")
    if 조건 is not None:
        if not isinstance(조건, list):
            raise _오류("보내야_하는_때 must be a list (see mail_templates.보내야_하는_때_선택지).")
        걸러짐 = _고른조건([str(x) for x in 조건])
        모름 = [x for x in 조건 if x not in 걸러짐.splitlines()]
        if 모름:
            raise _오류(f"Unknown 보내야_하는_때 values {모름}.")
    if args.get("받는대상") and args["받는대상"] not in RECIPIENT_KINDS:
        raise _오류(f"받는대상 must be one of {list(RECIPIENT_KINDS)}.")
    if not args.get("id"):
        try:
            tid = mailing.add_template(str(args.get("이름") or ""), 제목=str(args.get("제목") or ""),
                                       본문=str(args.get("본문") or ""), 탈락메일=bool(args.get("탈락메일")),
                                       만든이=me.아이디, 참조=str(args.get("참조") or ""),
                                       받는대상=args.get("받는대상") or "지원자",
                                       CV첨부=bool(args.get("CV첨부")), 지원자첨부=bool(args.get("지원자첨부")),
                                       발송조건=_고른조건(조건 or []))
        except ValueError as exc:
            raise _오류(str(exc)) from None
        audit.record(me.아이디, "메일", str(args.get("이름")), 비고="템플릿 추가 (사내 코워크)")
        return _템플릿요약(me, mailing.template(tid))
    t = _템플릿(args["id"])
    if t.만든이 != me.아이디:
        raise _오류(f"Template '{t.이름}' was created by {t.만든이 or 'unknown'!r}; you may only change "
                  "templates you created. Make a new one instead.")
    if str(args.get("이전_수정일시") or "") != t.수정일시:
        raise _오류(f"Conflict: template changed at {t.수정일시}. Re-read with mail_templates(id) and "
                  "send 이전_수정일시 = that value.")
    try:
        새 = mailing.update_template(
            t.id, 이름=args.get("이름"), 제목=args.get("제목"), 본문=args.get("본문"),
            탈락메일=args.get("탈락메일"), 참조=args.get("참조"), 받는대상=args.get("받는대상"),
            CV첨부=args.get("CV첨부"), 지원자첨부=args.get("지원자첨부"),
            발송조건=None if 조건 is None else _고른조건(조건))
    except ValueError as exc:
        raise _오류(str(exc)) from None
    audit.record(me.아이디, "메일", 새.이름, 비고="템플릿 수정 (사내 코워크)")
    return _템플릿요약(me, 새)


def mail_template_delete(me: User, args: dict) -> dict:
    t = _템플릿(args.get("id"))
    if t.만든이 != me.아이디:
        raise _오류("You may only delete templates you created.")
    이름 = mailing.delete_template(t.id)
    audit.record(me.아이디, "메일", 이름, 비고="템플릿 삭제 (사내 코워크, 발송 기록은 유지)")
    return {"지움": 이름}


def mail_template_attachment(me: User, args: dict) -> dict:
    from ..fsutil import safe_filename

    t = _템플릿(args.get("id"))
    if t.만든이 != me.아이디:
        raise _오류("You may only change attachments of templates you created.")
    if args.get("지울_첨부_id"):
        이름 = mailing.delete_attachment(int(args["지울_첨부_id"]))
        audit.record(me.아이디, "메일", t.이름, 항목="첨부 삭제", 이전값=이름, 비고="사내 코워크")
        return {"지움": 이름}
    try:
        내용 = base64.b64decode(str(args.get("내용_base64") or ""), validate=True)
        aid = mailing.add_attachment(t.id, safe_filename(str(args.get("파일명") or "")), 내용, me.아이디)
    except ValueError as exc:
        raise _오류(str(exc)) from None
    audit.record(me.아이디, "메일", t.이름, 항목="첨부", 새값=str(args.get("파일명")), 비고="사내 코워크")
    return {"첨부_id": aid}


def mail_history(me: User, args: dict) -> dict:
    from .mail_targets import _안보낸것

    tid = int(args.get("id") or 0)
    결과: dict = {"기록": [{k: r.get(k) for k in ("보낸일시", "지원자_ID", "받는사람", "템플릿이름", "상태",
                                                "오류", "보낸이")}
                        for r in mailing.history(str(args.get("지원자_ID") or ""),
                                                 limit=min(500, int(args.get("개수") or 100)),
                                                 template_id=tid)]}
    if tid:
        t = _템플릿(tid)
        결과["안_보낸_사람"] = [{"지원자_ID": cid, "걸린_조건": 조건}
                          for cid, 조건 in _안보낸것(t, me).items()] if t.조건들 else None
    return 결과


# --- 도구 정의 ---------------------------------------------------------------------------
def 도구목록():
    from .agent_tools import _입력

    def s(d):
        return {"type": "string", "description": d}

    def i(d):
        return {"type": "integer", "description": d}

    b = {"type": "boolean"}
    cid = s("candidate id")
    return [
        ("manage_guide", "READ FIRST before using any tool below (candidate maintenance, column display, "
         "names cleanup, project curation, mail templates).", _입력(), "지원자_목록", manage_guide),
        ("candidate_reanalyze", "Re-run CV analysis from the stored original (replaces extracted values).",
         _입력(("지원자_ID",), 지원자_ID=cid), "지원자_등록", candidate_reanalyze),
        ("candidates_fill", "Queue every candidate whose newer fields (보유기술, 수상) are empty to fill ONLY "
         "those empty fields.", _입력(), "지원자_등록", candidates_fill),
        ("candidate_year", "Change 등록년도 (registration year, YYYY).",
         _입력(("지원자_ID", "년도", "이전"), 지원자_ID=cid, 년도=s("YYYY"), 이전=s("current 등록년도")),
         "지원자_수정", candidate_year),
        ("candidate_awards_get", "Award list of a candidate.", _입력(("지원자_ID",), 지원자_ID=cid),
         "지원자_목록", candidate_awards_get),
        ("candidate_awards_set", "Replace the award list (send 이전 = list from candidate_awards_get).",
         _입력(("지원자_ID", "수상", "이전"), 지원자_ID=cid,
              수상={"type": "array", "items": {"type": "object"}, "description": "[{상명, 수여처, 연월}]"},
              이전={"type": "array", "items": {"type": "object"}}), "지원자_수정", candidate_awards_set),
        ("candidate_rep_papers", "List papers (without 번호들) or set the 대표 논문 numbers.",
         _입력(("지원자_ID",), 지원자_ID=cid,
              번호들={"type": "array", "items": {"type": "integer"}, "description": "papers to mark 대표"}),
         "지원자_수정", candidate_rep_papers),
        ("candidate_research_status", "Change ONLY the status of papers (게재상태: 게재|심사중) and patents "
         "(상태: 등록|출원|불명). Without 논문/특허: list them with numbers and current status. Every item needs 이전.",
         _입력(("지원자_ID",), 지원자_ID=cid,
              논문={"type": "array", "items": {"type": "object"}, "description": "[{번호, 게재상태, 이전}]"},
              특허={"type": "array", "items": {"type": "object"}, "description": "[{번호, 상태, 이전}]"}),
         "지원자_수정", candidate_research_status),
        ("candidate_unpin", "Drop a hand-set value so the column follows the names registry again.",
         _입력(("지원자_ID", "항목"), 지원자_ID=cid, 항목=s("column, e.g. 현재_소속, 박사_학교")),
         "지원자_수정", candidate_unpin),
        ("attachments", "Candidate attachments: 목록, 추가 (base64), 지우기 (only files you uploaded).",
         _입력(("지원자_ID",), 지원자_ID=cid, 무엇={"type": "string", "enum": ["목록", "추가", "지우기"]},
              파일명=s("file name with extension"), 내용_base64=s("file content"), id=i("attachment id")),
         "지원자_수정", attachments),
        ("columns_config", "Without 열들: list every column with label/hidden/order/long-text. With 열들: "
         "change those columns' 화면이름, 숨김, 순서, 긴글 (affects every user's tables).",
         _입력(열들={"type": "array", "items": {"type": "object"},
                   "description": "[{이름, 화면이름?, 숨김?, 순서?, 긴글?}]"}), "지원자_수정", columns_config),
        ("names_forget", "Delete one spelling from the names registry (it is re-added if a CV contains it again).",
         _입력(("표기_id",), 표기_id=i("names_list 표기 id")), "명칭_관리", names_forget),
        ("names_tier_columns", "Without 켤것: which venue tiers have their own table columns. With 켤것: set them.",
         _입력(켤것={"type": "array", "items": {"type": "string"}}), "명칭_관리", names_tier_columns),
        ("projects_curate", "Project file curation for matching: 보기 (projects + fields), 저장 (keep 키들 × "
         "필드들), 되돌리기 (use the original file again).",
         _입력(무엇={"type": "string", "enum": ["보기", "저장", "되돌리기"]},
              키들={"type": "array", "items": {"type": "string"}},
              필드들={"type": "array", "items": {"type": "string"}}), "지원자_등록", projects_curate),
        ("mail_templates", "Mail templates (no id: list + placeholders + send-condition choices; id: full "
         "template incl. HTML body). Sending is NOT available to agents.",
         _입력(id=i("template id")), "메일_템플릿", mail_templates),
        ("mail_template_save", "Create a template (no id) or change one YOU created (id + 이전_수정일시). "
         "Never sends anything.",
         _입력(id=i("template id to change"), 이전_수정일시=s("수정일시 you read"), 이름=s("name"),
              제목=s("subject, may contain {{자리표시자}}"), 본문=s("HTML body, may contain {{자리표시자}}"),
              참조=s("cc addresses, comma separated"), 받는대상={"type": "string", "enum": ["지원자", "내부"]},
              탈락메일=b, CV첨부=b, 지원자첨부=b,
              보내야_하는_때={"type": "array", "items": {"type": "string"}}), "메일_템플릿", mail_template_save),
        ("mail_template_delete", "Delete a template YOU created (send history is kept).",
         _입력(("id",), id=i("template id")), "메일_템플릿", mail_template_delete),
        ("mail_template_attachment", "Add (파일명 + 내용_base64) or delete (지울_첨부_id) a file attached to a "
         "template YOU created.", _입력(("id",), id=i("template id"), 파일명=s("file name"),
                                      내용_base64=s("content"), 지울_첨부_id=i("attachment id")),
         "메일_템플릿", mail_template_attachment),
        ("mail_history", "Send history (optionally per template / candidate). With a template id that has "
         "send conditions, also who should have received it but has not (안_보낸_사람).",
         _입력(id=i("template id"), 지원자_ID=cid, 개수=i("max rows (default 100)")), "메일_템플릿",
         mail_history),
    ]


설명서 = r"""
# Maintenance tools — guide for agents

Audience: you, an LLM agent. Served only through `manage_guide`; humans do not see it.

## General rules
- Act only on what the human asked. Report results (including failures) back to the human.
- Everything is recorded in the audit log as `agent:<token name>`.
- Permanent deletion is limited to things YOU created (attachments you uploaded, mail templates you made).
- You CANNOT send mail. You can prepare templates; a human sends from the UI. Do not claim mail was sent.

## Candidate maintenance
- candidate_reanalyze: re-extracts everything from the stored original. Hand-edited extracted values and
  review confirmations are replaced. Ask the human before using it on a candidate someone edited by hand.
- candidates_fill: fills ONLY empty newer fields (보유기술, 수상) for everyone missing them; safe.
- candidate_year (등록년도): send 이전 = current value.
- Awards: candidate_awards_get → edit the list → candidate_awards_set(수상, 이전=<list you read>).
  연월 accepts 2023.5 / 2023년 5월 / 202305 / 2023 and is normalized.
- 대표 논문: candidate_rep_papers(지원자_ID) lists papers with 고를수있음; then send 번호들 = the full set
  you want marked (unlisted selectable papers are unmarked). 최우수/우수 papers are shown separately and cannot be 대표.
- candidate_research_status: papers and patents are read-only CV data EXCEPT their status. 게재상태 심사중
  (under review) papers are not counted in 저널_수 / 학회_수 / tier columns; patents count only when 등록.
  Change a status only when the human tells you (e.g. "그 논문 게재 확정됐어", "특허 등록됐어"). List first,
  then send [{번호, 게재상태|상태, 이전}]; items changed meanwhile come back in 충돌 and are not written.
- candidate_unpin: a person may have typed their own value into a registry-backed column (school,
  affiliation, venue…); unpin makes it follow the names registry again.
- attachments: 추가 needs 파일명 with an allowed extension and base64 content.

## Column display (columns_config)
Changes labels / hidden / order / long-text for EVERY user's tables. List first, change only what was asked.
순서 is a positive integer position; 0 = default position.

## Names registry
- names_forget(표기_id): removes a typo spelling; it comes back if a CV contains it again.
- names_tier_columns: which venue tiers get their own columns (1저자_해외논문_<tier>, 1저자_<tier>_제출처).

## Project curation (projects_curate)
Matching can use a curated copy of the project file with only some projects and fields. 보기 → choose 키들
(project keys) and 필드들 → 저장. 되돌리기 removes the curated copy. Re-run matching afterwards if needed.

## Mail templates (no sending)
- mail_templates() lists templates, allowed placeholders ({{한글_이름}}, {{이름}}, {{부서}}, {{과제}},
  {{최종상태}}, {{입사_목표연도}}, …) and the allowed 보내야_하는_때 values (hiring states such as
  "서류 검토 합격", "최종 합격", "채용 시작").
- Body is HTML (use <p>, <br>, <b>). Placeholders are written {{column name}} and filled per person.
- 받는대상: 지원자 (to the candidate) or 내부 (internal, e.g. interviewers; recipients typed at send time).
- 탈락메일: true marks a rejection mail; people who received one are blocked from further candidate mails.
- 보내야_하는_때: hiring states when this mail is due; drives the "not yet sent" list (mail_history with id).
- You may change or delete ONLY templates you created; to change a human's template, create a new one and
  tell the human. Changing requires 이전_수정일시 (the 수정일시 you read).
"""
