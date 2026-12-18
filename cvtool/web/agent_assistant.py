"""AI 도우미 도구 — 스킬 · 팀 메모 · 예약 (사내 코워크 · PC 의 CV 에이전트가 같이 쓴다) + 대화 저장(내부).

스킬과 팀 메모는 관리자가 «설정 › AI 스킬 · 팀 메모» 화면에서 넣는다. 에이전트는 읽기만 한다.
예약과 대화는 토큰(사람)마다 따로다 — 남의 것은 보이지 않는다.

`agent_conv_*` · `agent_sched_mark` 는 CV 에이전트 프로그램이 쓰는 내부 도구라 MCP 도구 목록에는
싣지 않는다 (`숨김`). 모델에게도 보이지 않는다.
"""

from __future__ import annotations

from ..assistant import 이진표, 실행되는스크립트, 파일종류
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
    return {"스킬": [{**_스킬요약(s), "참고파일": (n := _나눔(s))["참고"], "스크립트": n["스크립트"],
                     "기타파일": n["이진"]} for s in assistant.skills(켜진것만=True)]}


def _켜진스킬(이름: str) -> dict:
    s = assistant.skill(str(이름 or "").strip())
    if not s or not s["켜짐"]:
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
    s = _켜진스킬(args.get("이름"))
    파일 = str(args.get("파일") or "")
    if 파일 not in s["파일"]:
        raise _오류(f"이 스킬에 없는 파일입니다: {파일} (있는 것: {', '.join(sorted(s['파일'])) or '없음'})")
    값 = s["파일"][파일]
    if 값.startswith(이진표):
        크기 = len(값) - len(이진표)
        return {"이름": s["이름"], "파일": 파일, "내용": f"(이진 파일 약 {크기 * 3 // 4:,}바이트 — 글로 읽을 수 없다. "
                "스크립트를 실행하면 스킬 폴더에 같이 놓인다)"}
    return {"이름": s["이름"], "파일": 파일, "내용": 값}


def skill_bundle(me: User, args: dict) -> dict:
    """스킬 폴더 전체 — 스크립트를 자기 환경에서 실행하려는 에이전트용. 이진 파일은 {"base64": …}."""
    s = _켜진스킬(args.get("이름"))
    파일 = {"SKILL.md": f"---\nname: {s['이름']}\ndescription: {s['설명']}\n---\n{s['본문']}\n"}
    for 경로, 값 in s["파일"].items():
        파일[경로] = {"base64": 값[len(이진표):]} if 값.startswith(이진표) else 값
    return {"이름": s["이름"], "파일": 파일, "스크립트": _나눔(s)["스크립트"]}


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
                 비고="AI 도우미 예약 " + ("고침" if sid else "추가"))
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
    audit.record(me.아이디, "예약", str(sid), 항목=s["이름"], 비고="AI 도우미 예약 지움")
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
        ("skills_list", "Team skills (work procedures) with their reference files.", _입력(), 권한, skills_list),
        ("skill_get", "Read one skill's full procedure. Use it when the task matches the skill's description, "
         "then follow it.", _입력(("이름",), 이름=s("skill name from skills_list")), 권한, skill_get),
        ("skill_file", "Read a reference file bundled with a skill.",
         _입력(("이름", "파일"), 이름=s("skill name"), 파일=s("file path from skill_get (참고파일 or 스크립트)")),
         권한, skill_file),
        ("skill_bundle", "Every file of a skill (scripts, templates as base64) so you can run its scripts in "
         "your own environment, as the skill's instructions say.",
         _입력(("이름",), 이름=s("skill name")), 권한, skill_bundle),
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
