"""AI 어시스턴트 도구 — 스킬 · 팀 메모 · 예약 (사내 코워크 · PC 의 CV 에이전트가 같이 쓴다) + 대화 저장(내부).

스킬과 팀 메모는 관리자가 «설정 › AI 스킬 · 팀 메모» 화면에서 넣거나, 시스템 설정 «팀 스킬 · 팀 메모 고치기
허용» 이 켜져 있으면 에이전트가 skill_save · team_memo_save 로 만들고 고친다 (지우기는 관리자만).
에이전트가 고친 스킬의 스크립트는 관리자가 «확인함» 을 누르기 전까지 PC 에서 실행할 때마다 묻는다.
예약과 대화는 토큰(사람)마다 따로다 — 남의 것은 보이지 않는다.

`agent_conv_*` · `agent_sched_mark` 는 CV 에이전트 프로그램이 쓰는 내부 도구라 MCP 도구 목록에는
싣지 않는다 (`숨김`). 모델에게도 보이지 않는다.
"""

from __future__ import annotations

from ..assistant import (SKILL_읽기, SkillError, 스킬전체한도, 스킬크기, 스킬파일_정리, 이진표, 실행되는스크립트,
                         파일종류)
from ..config import settings
from ..auth import User
from .state import assistant


def _오류(말: str):
    from .agent_tools import 도구오류

    return 도구오류(말)


def _주인(me: User) -> str:
    return me.아이디


def _스킬요약(s: dict) -> dict:
    return {"이름": s["이름"], "설명": s["설명"]}


# --- 스킬 · 팀 메모 (읽기) -------------------------------------------------------------
def assistant_context(me: User, args: dict) -> dict:
    return {"팀메모": assistant.memo()["글"],
            "스킬": [_스킬요약(s) for s in assistant.skills(켜진것만=True)],
            "알림": "스킬은 할 일이 그 설명에 맞을 때 skill_get(이름) 으로 본문을 읽고 그 절차대로 한다."}


def _나눔(s: dict) -> dict:
    나눔 = {"참고": [], "스크립트": [], "이진": []}
    for 경로, 값 in sorted(s["파일"].items()):
        나눔[파일종류(경로, 값)].append(경로)
    return 나눔


def skills_list(me: User, args: dict) -> dict:
    꺼진것도 = bool(args.get("꺼진것도"))
    return {"스킬": [{**_스킬요약(s), "참고파일": (n := _나눔(s))["참고"], "스크립트": n["스크립트"],
                     "기타파일": n["이진"], **({"켜짐": s["켜짐"], "고친이": s["고친이"], "고친때": s["고친때"]}
                                             if 꺼진것도 else {})}
                    for s in assistant.skills(켜진것만=not 꺼진것도)]}


def _켜진스킬(이름: str, 꺼진것도: bool = False) -> dict:
    s = assistant.skill(str(이름 or "").strip())
    if not s or not (s["켜짐"] or 꺼진것도):
        raise _오류(f"없는(또는 꺼진) 스킬입니다: {이름} — skills_list 의 이름 그대로 주세요.")
    return s


def skill_get(me: User, args: dict) -> dict:
    s = _켜진스킬(args.get("이름"))
    n = _나눔(s)
    알림 = "참고 파일 · 스크립트 내용은 skill_file 로 읽는다."
    if n["스크립트"]:
        알림 += (" 본문이 스크립트를 실행하라고 하면 실행한다 — 사용자 PC 의 CV 에이전트는 skill_run 으로, 그 밖의 "
               "에이전트는 skill_bundle 로 스킬 폴더 전체를 받아 자기 환경에서. 경로는 스킬 폴더 기준이다"
               f" (CV 에이전트가 실행하는 것: {', '.join(실행되는스크립트)}).")
    return {"이름": s["이름"], "설명": s["설명"], "본문": s["본문"], "참고파일": n["참고"],
            "스크립트": n["스크립트"], "기타파일": n["이진"], "알림": 알림}


def skill_file(me: User, args: dict) -> dict:
    s = _켜진스킬(args.get("이름"), bool(args.get("꺼진것도")))
    파일 = str(args.get("파일") or "")
    if 파일 not in s["파일"]:
        raise _오류(f"이 스킬에 없는 파일입니다: {파일} (있는 것: {', '.join(sorted(s['파일'])) or '없음'})")
    값 = s["파일"][파일]
    if 값.startswith(이진표):
        크기 = len(값) - len(이진표)
        return {"이름": s["이름"], "파일": 파일, "내용": f"(이진 파일 약 {크기 * 3 // 4:,}바이트 — 글로 읽을 수 없다. "
                "스크립트를 실행하면 스킬 폴더에 같이 놓인다)"}
    return {"이름": s["이름"], "파일": 파일, "내용": 값}


def _SKILL_md(s: dict) -> str:
    설명 = s["설명"]
    if "\n" in 설명 or 설명.strip() != 설명 or any(c in 설명 for c in ":#'\"{}[]&*!|>%@`"):
        설명 = "|\n" + "\n".join("  " + 줄 for 줄 in 설명.splitlines())
    return f"---\nname: {s['이름']}\ndescription: {설명}\n---\n{s['본문']}\n"


def 에이전트가고침(s: dict) -> bool:
    """마지막으로 고친 것이 에이전트인가 (관리자가 «확인함» 을 누르면 관리자로 바뀐다)."""
    return str(s.get("고친이") or "").startswith("agent:")


def skill_bundle(me: User, args: dict) -> dict:
    """스킬 폴더 전체 — 스크립트를 자기 환경에서 실행하려는 에이전트용. 이진 파일은 {"base64": …}."""
    s = _켜진스킬(args.get("이름"), bool(args.get("꺼진것도")))
    파일 = {"SKILL.md": _SKILL_md(s)}
    for 경로, 값 in s["파일"].items():
        파일[경로] = {"base64": 값[len(이진표):]} if 값.startswith(이진표) else 값
    return {"이름": s["이름"], "파일": 파일, "스크립트": _나눔(s)["스크립트"], "켜짐": s["켜짐"],
            "고친이": s["고친이"], "고친때": s["고친때"], "에이전트가고침": 에이전트가고침(s)}


# --- 스킬 · 팀 메모 (고치기 — 시스템 설정이 허용할 때) ---------------------------------------
def _고치기허용() -> None:
    if not settings.agent_skill_edit:
        raise _오류("시스템 설정 «AI 어시스턴트 · 코워크: 팀 스킬 · 팀 메모 수정 허용» 이 꺼져 있습니다 — "
                  "관리자에게 켜 달라고 하거나 «설정 › AI 스킬 · 팀 메모» 화면에서 고치세요.")


def skill_save(me: User, args: dict) -> dict:
    """스킬 하나를 만들거나 고친다. 파일은 합친다 (안 준 파일은 그대로) — 큰 스킬은 여러 번에 나눠 보낸다."""
    _고치기허용()
    이름 = str(args.get("이름") or "").strip()
    if not 이름:
        raise _오류("이름 을 주세요 (고칠 스킬 이름, 또는 새로 만들 이름).")
    전 = assistant.skill(이름)
    if 전 is None and 이름.isdigit():
        raise _오류("이름 은 숫자만으로 지을 수 없습니다.")
    파일들 = dict(args.get("파일") or {})
    if not isinstance(args.get("파일") or {}, dict):
        raise _오류("파일 은 {경로: 글 | {\"base64\": …}} 입니다.")
    md = args.get("SKILL_md")
    for 키 in [k for k in 파일들 if str(k).replace("\\", "/").lstrip("./").upper() == "SKILL.MD"]:
        md = md or 파일들[키]                      # 폴더째 보낸 경우
        파일들.pop(키)
    설명, 본문 = (전["설명"], 전["본문"]) if 전 else ("", "")
    if md is not None:
        if not isinstance(md, str):
            raise _오류("SKILL_md 는 SKILL.md 의 글 전체입니다.")
        읽음 = SKILL_읽기(md)
        설명 = 읽음["설명"] or 설명
        본문 = 읽음["본문"] or 본문
    if args.get("설명") is not None:
        설명 = str(args["설명"])
    if args.get("본문") is not None:
        본문 = str(args["본문"])
    새파일 = dict(전["파일"]) if 전 else {}
    지움 = []
    for 경로 in args.get("지울파일") or []:
        경로 = str(경로).replace("\\", "/").strip()
        while 경로.startswith("./"):
            경로 = 경로[2:]
        if 경로 not in 새파일:
            raise _오류(f"이 스킬에 없는 파일이라 지울 수 없습니다: {경로}")
        새파일.pop(경로)
        지움.append(경로)
    바뀜 = []
    try:
        for 경로, 값 in 파일들.items():
            경로, 값 = 스킬파일_정리(경로, 값)
            if 새파일.get(경로) != 값:
                바뀜.append(경로)
            새파일[경로] = 값
        if 스킬크기(새파일) > 스킬전체한도:
            raise SkillError("스킬 파일이 합쳐 10MB 를 넘습니다.")
        새이름 = str(args.get("새이름") or "").strip() or (전["이름"] if 전 else 이름)
        if 새이름.isdigit():
            raise SkillError("이름 은 숫자만으로 지을 수 없습니다.")
        켜짐 = bool(args["켜짐"]) if args.get("켜짐") is not None else (전["켜짐"] if 전 else True)
        출처 = (전["출처"] if 전 else f"에이전트: {me.이름}")
        s = assistant.save_skill(새이름, 설명, 본문, 파일=새파일, 출처=출처, 누가=me.아이디,
                                 id=전["id"] if 전 else None, 켜짐=켜짐)
    except SkillError as exc:
        raise _오류(str(exc)) from None
    from .state import audit
    무엇 = []
    if 전 is None:
        무엇.append("새로 만듦")
    else:
        if 전["이름"] != s["이름"]:
            무엇.append(f"이름 {전['이름']} → {s['이름']}")
        if 전["설명"] != s["설명"]:
            무엇.append("설명")
        if 전["본문"] != s["본문"]:
            무엇.append("본문")
        if 전["켜짐"] != s["켜짐"]:
            무엇.append("켬" if s["켜짐"] else "끔")
    if 바뀜:
        무엇.append("파일 " + ", ".join(바뀜[:20]))
    if 지움:
        무엇.append("파일 지움 " + ", ".join(지움[:20]))
    audit.record(me.아이디, "AI 어시스턴트", s["이름"], 항목="스킬",
                 이전값=(전["본문"][:500] if 전 and 전["본문"] != s["본문"] else ""),
                 새값=(s["본문"][:500] if not 전 or 전["본문"] != s["본문"] else ""),
                 비고="에이전트가 스킬 " + ("고침" if 전 else "만듦") + (f" ({'; '.join(무엇)})" if 무엇 else " (바뀐 것 없음)"))
    n = _나눔(s)
    return {"저장": {"이름": s["이름"], "설명": s["설명"], "켜짐": s["켜짐"], "참고파일": n["참고"],
                   "스크립트": n["스크립트"], "기타파일": n["이진"]},
            "새로만듦": 전 is None, "바뀐것": 무엇 or ["없음"],
            "알림": "스크립트는 관리자가 «AI 스킬 · 팀 메모» 화면에서 «확인함» 을 누르기 전까지 PC 에서 실행할 때마다 "
                   "사용자에게 묻는다." if n["스크립트"] else ""}


def team_memo_save(me: User, args: dict) -> dict:
    _고치기허용()
    글 = args.get("글")
    if not isinstance(글, str):
        raise _오류("글 을 주세요 (팀 메모 전체 — 지금 글은 assistant_context 의 팀메모).")
    if len(글) > 20000:
        raise _오류("팀 메모는 20000자까지입니다.")
    전 = assistant.set_memo(글, 누가=me.아이디)
    if 전.strip() != 글.strip():
        from .state import audit
        audit.record(me.아이디, "AI 어시스턴트", "팀 메모", 항목="팀 메모", 이전값=전[:500], 새값=글.strip()[:500],
                     비고="에이전트가 팀 메모 고침")
    return {"저장": True, "글자수": len(글.strip())}


# --- 예약 (자기 것만) -------------------------------------------------------------------
def schedule_list(me: User, args: dict) -> dict:
    return {"예약": assistant.schedules(_주인(me)),
            "알림": "예약은 사용자 PC 의 CV 에이전트가 켜져 있을 때 실행된다. 고치기=true 인 예약은 실행 중에 시스템을 "
                   "고친다 (웹 페이지를 읽은 뒤의 변경은 제안으로만). false 면 제안만 남긴다."}


def schedule_save(me: User, args: dict) -> dict:
    sid = args.get("id")
    try:
        sid = int(sid) if sid not in (None, "", 0) else None
        r = assistant.save_schedule(_주인(me), sid=sid, 이름=str(args.get("이름") or ""),
                                    할일=str(args.get("할일") or ""), 주기=args.get("주기") or {},
                                    켜짐=bool(args.get("켜짐", True)), 고치기=bool(args.get("고치기", True)))
    except (TypeError, ValueError) as exc:
        raise _오류(str(exc)) from None
    from .state import audit
    audit.record(me.아이디, "예약", str(r["id"]), 항목=r["이름"], 새값=r["할일"][:200],
                 비고="AI 어시스턴트 예약 " + ("고침" if sid else "추가"))
    return {"저장": r}


def schedule_delete(me: User, args: dict) -> dict:
    try:
        sid = int(args.get("id"))
    except (TypeError, ValueError):
        raise _오류("id 를 주세요 (schedule_list 의 id).") from None
    s = assistant.schedule(_주인(me), sid)
    if not s:
        raise _오류("없는 예약입니다.")
    assistant.delete_schedule(_주인(me), sid)
    from .state import audit
    audit.record(me.아이디, "예약", str(sid), 항목=s["이름"], 비고="AI 어시스턴트 예약 지움")
    return {"지움": s["이름"]}


# --- 대화 (CV 에이전트 내부용) -----------------------------------------------------------
def _번호(args: dict, 키: str = "id") -> int:
    try:
        return int(args.get(키))
    except (TypeError, ValueError):
        raise _오류(f"{키} 를 주세요.") from None


def agent_conv_list(me: User, args: dict) -> dict:
    return {"대화": assistant.conversations(_주인(me))}


def agent_conv_get(me: User, args: dict) -> dict:
    c = assistant.conversation(_주인(me), _번호(args))
    if not c:
        raise _오류("없는 대화입니다.")
    return c


def agent_conv_save(me: User, args: dict) -> dict:
    cid = args.get("id")
    try:
        cid = assistant.save_conversation(
            _주인(me), cid=int(cid) if cid else None, 제목=str(args.get("제목") or ""),
            메시지=args.get("메시지") or [], 사건=args.get("사건") or [],
            예약_id=int(args["예약_id"]) if args.get("예약_id") else None, 읽음=bool(args.get("읽음", True)))
    except (TypeError, ValueError) as exc:
        raise _오류(str(exc)) from None
    return {"id": cid}


def agent_conv_read(me: User, args: dict) -> dict:
    assistant.mark_read(_주인(me), _번호(args))
    return {"읽음": True}


def agent_conv_delete(me: User, args: dict) -> dict:
    return {"지움": assistant.delete_conversation(_주인(me), _번호(args))}


def agent_sched_mark(me: User, args: dict) -> dict:
    sid = _번호(args)
    if not assistant.schedule(_주인(me), sid):
        raise _오류("없는 예약입니다.")
    assistant.mark_schedule_run(_주인(me), sid, str(args.get("때") or ""))
    return {"ok": True}


#: MCP 도구 목록 · 설명 화면에 싣지 않는 도구 (CV 에이전트 프로그램만 부른다)
숨김 = frozenset({"agent_conv_list", "agent_conv_get", "agent_conv_save", "agent_conv_read",
                "agent_conv_delete", "agent_sched_mark"})
#: 읽기만 하는 도구
읽기 = frozenset({"assistant_context", "skills_list", "skill_get", "skill_file", "skill_bundle", "schedule_list",
                "agent_conv_list", "agent_conv_get"})


def 도구목록():
    from .agent_tools import _입력

    def s(d):
        return {"type": "string", "description": d}

    주기 = {"type": "object", "description":
          '{"종류":"매일"|"평일","시각":"09:00"} · {"종류":"매주","요일":[0..6 (월=0)],"시각":"09:00"} · '
          '{"종류":"간격","시간":1..168}'}
    권한 = "지원자_목록"
    return [
        ("assistant_context", "Team memo (rules the team always follows) and the list of team skills "
         "(name + when to use). Read at the start of a task.", _입력(), 권한, assistant_context),
        ("skills_list", "Team skills (work procedures) with their reference files.",
         _입력(꺼진것도={"type": "boolean", "description": "also list disabled skills (with 켜짐 · 고친이)"}),
         권한, skills_list),
        ("skill_get", "Read one skill's full procedure. Use it when the task matches the skill's description, "
         "then follow it.", _입력(("이름",), 이름=s("skill name from skills_list")), 권한, skill_get),
        ("skill_file", "Read a reference file bundled with a skill.",
         _입력(("이름", "파일"), 이름=s("skill name"), 파일=s("file path from skill_get (참고파일 or 스크립트)"),
             꺼진것도={"type": "boolean", "description": "allow a disabled skill"}),
         권한, skill_file),
        ("skill_bundle", "Every file of a skill (SKILL.md, scripts, templates as base64) so you can run its scripts "
         "in your own environment as the skill's instructions say, or check it before editing.",
         _입력(("이름",), 이름=s("skill name"), 꺼진것도={"type": "boolean", "description": "allow a disabled skill"}),
         권한, skill_bundle),
        ("skill_save", "Create or change a team skill (when the user asks, e.g. to move skills here from another "
         "place). Give the whole SKILL.md as SKILL_md (name/description header + body) or 설명 / 본문, and the "
         "skill folder's other files in 파일 — {relative path: text} for text and scripts, {relative path: "
         "{\"base64\": …}} for .xlsx/.docx/images. Files are MERGED into the existing ones (send a big skill in "
         "several calls; remove files with 지울파일). Only admins delete skills.",
         _입력(("이름",), 이름=s("skill name to change, or the new skill's name"),
             SKILL_md=s("full SKILL.md text (YAML header with name/description, then the body)"),
             설명=s("one-line description: when to use the skill"), 본문=s("procedure (markdown)"),
             파일={"type": "object", "description": "{relative path: text | {\"base64\": \"…\"}} — merged; "
                  "a SKILL.md entry is used as SKILL_md"},
             지울파일={"type": "array", "items": {"type": "string"}, "description": "file paths to remove"},
             새이름=s("rename the skill"), 켜짐={"type": "boolean", "description": "enable/disable"}),
         권한, skill_save),
        ("team_memo_save", "Replace the team memo (rules every conversation follows). Only when the user asks; "
         "read the current memo with assistant_context first and keep what should stay.",
         _입력(("글",), 글=s("the whole new team memo")), 권한, team_memo_save),
        ("schedule_list", "My scheduled tasks (run by the user's CV agent app while it is on).",
         _입력(), 권한, schedule_list),
        ("schedule_save", "Add (no id) or change (id) one of my scheduled tasks. Only when the user asked.",
         _입력(("이름", "할일", "주기"), id={"type": "integer", "description": "schedule id to change (omit to add)"},
             이름=s("short name"), 할일=s("what to do, written as an instruction to the assistant"), 주기=주기,
             켜짐={"type": "boolean", "description": "default true"},
             고치기={"type": "boolean", "description": "allow the scheduled run to change the system and run skill "
                    "scripts (default true). false: changes are only left as proposals"}), 권한, schedule_save),
        ("schedule_delete", "Delete one of my scheduled tasks. Only when the user asked.",
         _입력(("id",), id={"type": "integer", "description": "schedule id"}), 권한, schedule_delete),
        ("agent_conv_list", "(internal) my saved conversations", _입력(), 권한, agent_conv_list),
        ("agent_conv_get", "(internal) one saved conversation",
         _입력(("id",), id={"type": "integer"}), 권한, agent_conv_get),
        ("agent_conv_save", "(internal) save a conversation",
         _입력(("메시지",), id={"type": "integer"}, 제목=s("title"), 메시지={"type": "array"},
             사건={"type": "array"}, 예약_id={"type": "integer"}, 읽음={"type": "boolean"}), 권한, agent_conv_save),
        ("agent_conv_read", "(internal) mark a conversation read",
         _입력(("id",), id={"type": "integer"}), 권한, agent_conv_read),
        ("agent_conv_delete", "(internal) delete a conversation",
         _입력(("id",), id={"type": "integer"}), 권한, agent_conv_delete),
        ("agent_sched_mark", "(internal) record a schedule run",
         _입력(("id", "때"), id={"type": "integer"}, 때=s("YYYY-MM-DD HH:MM")), 권한, agent_sched_mark),
    ]
