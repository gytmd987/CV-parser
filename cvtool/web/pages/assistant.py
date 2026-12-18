"""설정 › AI 스킬 · 팀 메모 — AI 어시스턴트(PC 의 CV 에이전트)와 사내 코워크가 함께 쓰는 것. 관리자만.

- 팀 메모: 늘 지킬 규칙. 모든 대화의 지시문에 들어간다.
- 스킬: 업무 절차서. Claude/코워크 스킬(SKILL.md 또는 그 폴더 zip)을 그대로 올리거나 여기서 쓴다.
  AI 는 목록(이름 · 설명)만 알고 있다가 일이 설명에 맞으면 본문을 읽는다. 폴더의 스크립트 · 서식 파일도
  저장한다 — 서버는 실행하지 않고, 각자 PC 의 CV 에이전트가 (확인을 받고) 실행한다.
"""

from __future__ import annotations

import html
import urllib.parse
from pathlib import Path

from ...assistant import SKILL_읽기, SkillError, zip_읽기, 이진표, 파일종류
from ...auth import User
from ..layout import _page, _알림, _없는주소
from ..multipart import parse_multipart
from ..router import 라우트
from ..agent_assistant import 에이전트가고침
from ..state import assistant, audit

_뒤 = "/admin/assistant"


def _q(handler) -> dict:
    return urllib.parse.parse_qs(urllib.parse.urlparse(handler.path).query)


def _폼(handler) -> dict:
    data = urllib.parse.parse_qs(handler._read_body().decode("utf-8", "replace"), keep_blank_values=True)
    return {k: v[0] for k, v in data.items()}


def _가기(handler, msg: str = "", err: str = "", 덧: str = ""):
    q = ("msg=" + urllib.parse.quote(msg)) if msg else ("err=" + urllib.parse.quote(err)) if err else ""
    return handler._redirect(f"{_뒤}?{q}{덧}")


def _스킬폼(s: dict | None) -> str:
    s = s or {}
    e = html.escape
    return (
        "<form method='post' action='/admin/assistant/skill'>"
        + (f"<input type='hidden' name='id' value='{s['id']}'>" if s.get("id") else "")
        + "<p><label>이름<br><input type='text' name='이름' required maxlength='64' style='width:320px' "
        f"value='{e(s.get('이름', ''))}' placeholder='예: impact-factor'></label></p>"
        "<p><label>설명 <span class='muted'>AI가 이 설명을 보고 언제 사용할지 판단합니다</span><br>"
        f"<input type='text' name='설명' required style='width:100%' value='{e(s.get('설명', ''))}' "
        "placeholder='예: 학회·저널의 임팩트 팩터를 찾아 명칭 사전에 넣을 때'></label></p>"
        "<p><label>내용 (마크다운)<br><textarea name='본문' required rows='14' style='width:100%;font-family:monospace'>"
        f"{e(s.get('본문', ''))}</textarea></label></p>"
        f"<button>{'저장' if s.get('id') else '스킬 추가'}</button></form>")


def _page_html(me: User, msg: str, err: str, 볼것: dict | None, 고칠것: dict | None) -> bytes:
    e = html.escape
    메모 = assistant.memo()
    스킬들 = assistant.skills()
    def _확인필요(s) -> bool:
        return 에이전트가고침(s) and any(파일종류(n, t) == "스크립트" for n, t in s["파일"].items())

    def _확인단추(s) -> str:
        if not _확인필요(s):
            return ""
        return ("<form method='post' action='/admin/assistant/skill/ok' style='display:inline'"
                " onsubmit=\"return confirm('스크립트 내용을 확인하셨나요? 확인 후에는 PC에서 실행할 때 별도 승인 없이 동작합니다.')\">"
                f"<input type='hidden' name='id' value='{s['id']}'><button class='sec'>스크립트 확인함</button></form> ")

    줄 = "".join(
        f"<tr><td class='ctl'><a href='{_뒤}?id={s['id']}'><b>{e(s['이름'])}</b></a>"
        + (" <span class='pill p-검토필요'>AI 수정 · 확인 필요</span>" if _확인필요(s) else "")
        + f"<br><span class='muted'>{e(s['설명'][:200])}</span></td>"
        f"<td class='ctl'>{len(s['파일'])}</td>"
        f"<td class='ctl'>{e(s['고친때'])}<br><span class='muted'>{e(s['고친이'])}</span></td>"
        f"<td class='ctl'>{'<span class=\"pill p-완료\">켜짐</span>' if s['켜짐'] else '<span class=\"pill p-실패\">꺼짐</span>'}</td>"
        "<td class='ctl'><form method='post' action='/admin/assistant/skill/toggle' style='display:inline'>"
        f"<input type='hidden' name='id' value='{s['id']}'><button class='sec'>{'끄기' if s['켜짐'] else '켜기'}</button></form> "
        + _확인단추(s) + f"<a class='btn sec' href='{_뒤}?edit={s['id']}'>편집</a> "
        "<form method='post' action='/admin/assistant/skill/delete' style='display:inline'"
        " onsubmit=\"return confirm('스킬을 삭제합니다.')\">"
        f"<input type='hidden' name='id' value='{s['id']}'><button class='danger'>삭제</button></form></td></tr>"
        for s in 스킬들) or "<tr><td colspan='5' class='muted'>등록된 스킬이 없습니다.</td></tr>"
    보기 = ""
    if 볼것:
        def 한파일(n, t):
            종류 = 파일종류(n, t)
            if 종류 == "이진":
                return (f"<div><code>{e(n)}</code> <span class='muted'>(바이너리 파일 약 "
                        f"{(len(t) - len(이진표)) * 3 // 4:,}바이트)</span></div>")
            딱지 = " <span class='pill p-완료'>스크립트</span>" if 종류 == "스크립트" else ""
            return (f"<details><summary><code>{e(n)}</code>{딱지} <span class='muted'>({len(t):,}자)</span></summary>"
                    f"<pre style='white-space:pre-wrap'>{e(t)}</pre></details>")
        파일들 = "".join(한파일(n, t) for n, t in sorted(볼것["파일"].items()))
        보기 = (f"<div class='card'><h2>스킬 «{e(볼것['이름'])}»</h2><p>{e(볼것['설명'])}</p>"
              + (f"<p class='muted'>{e(볼것['출처'])}</p>" if 볼것["출처"] else "")
              + (f"<p class='muted'>최근 수정: {e(볼것['고친때'])} · {e(볼것['고친이'])}</p>" if 볼것["고친때"] else "")
              + (f"<p><b>AI가 수정한 스크립트가 있습니다.</b> 내용을 확인한 뒤 {_확인단추(볼것)}"
                 "을 눌러 주세요. 확인 전까지는 실행할 때마다 사용자 승인을 받습니다.</p>"
                 if _확인필요(볼것) else "")
              + f"<pre style='white-space:pre-wrap'>{e(볼것['본문'])}</pre>"
              + (f"<h3 style='font-size:15px'>참고 파일</h3>{파일들}" if 파일들 else "")
              + f"<p><a href='{_뒤}'>닫기</a></p></div>")
    고치기 = (f"<div class='card'><h2>스킬 편집 — {e(고칠것['이름'])}</h2>{_스킬폼(고칠것)}"
           f"<p><a href='{_뒤}'>취소</a></p></div>") if 고칠것 else ""
    본문 = (
        _알림(msg=msg, err=err) + 보기 + 고치기
        + "<div class='card'><h2>AI 스킬 · 팀 메모</h2>"
        "<p class='muted'>AI 어시스턴트와 사내 코워크가 함께 사용합니다. 팀 메모는 모든 대화에 적용되고, "
        "스킬은 요청이 설명과 맞을 때 AI가 읽고 그 절차대로 작업합니다.</p>"
        "<h3 style='font-size:15px'>팀 메모</h3>"
        "<form method='post' action='/admin/assistant/memo'>"
        "<textarea name='글' rows='6' style='width:100%' placeholder='예: 임팩트 팩터는 JCR 최신 연도 기준으로 기록한다. "
        "지원자에게 직접 연락하지 않는다.'>" + e(메모["글"]) + "</textarea>"
        + (f"<p class='muted'>최근 수정: {e(메모['고친때'])} · {e(메모['고친이'])}</p>" if 메모["고친때"] else "")
        + "<button>팀 메모 저장</button></form></div>"
        + "<div class='card'><h2>스킬</h2>"
        "<table><tr><th>스킬</th><th style='width:70px'>참고 파일</th><th style='width:150px'>최근 수정</th>"
        "<th style='width:70px'>상태</th><th style='width:230px'></th></tr>" + 줄 + "</table>"
        "<h3 style='font-size:15px;margin-top:18px'>스킬 업로드</h3>"
        "<p class='muted'><code>SKILL.md</code> 파일이나 스킬 폴더를 압축한 <code>.zip</code>을 올리세요. "
        "이름과 설명은 SKILL.md의 <code>name</code> · <code>description</code>에서 읽으며, 같은 이름은 덮어씁니다. "
        "폴더 안의 참고 문서, 파이썬 스크립트, 서식 파일도 함께 저장됩니다.</p>"
        "<p class='muted'>스크립트는 서버가 아닌 각자 PC의 CV 에이전트에서 승인 후 실행됩니다. "
        "필요한 패키지는 해당 PC에 설치되어 있어야 합니다. "
        "코워크에게 '이 스킬 시스템으로 옮겨 줘'라고 요청해도 됩니다 (삭제는 이 화면에서만 가능).</p>"
        "<form method='post' action='/admin/assistant/upload' enctype='multipart/form-data' class='mergebar'>"
        "<input type='file' name='파일' accept='.md,.zip,.txt' required> <button>업로드</button></form>"
        "<h3 style='font-size:15px;margin-top:18px'>직접 작성</h3>" + _스킬폼(None) + "</div>")
    return _page("AI 스킬 · 팀 메모", 본문, me=me)


@라우트("GET", '/admin/assistant', 권한='에이전트_관리', 거부말='AI 스킬 · 팀 메모는 관리자만 바꿀 수 있습니다.')
def get_admin_assistant(self, me, path):
    q = _q(self)

    def 하나(키):
        v = (q.get(키) or [""])[0]
        return assistant.skill(int(v)) if v.isdigit() else None

    return self._send(_page_html(me, (q.get("msg") or [""])[0], (q.get("err") or [""])[0],
                                 하나("id"), 하나("edit")))
    return _없는주소(self)


@라우트("POST", '/admin/assistant/memo', 권한='에이전트_관리')
def post_admin_assistant_memo(self, me, path):
    글 = _폼(self).get("글", "")
    전 = assistant.set_memo(글, 누가=me.아이디)
    if 전.strip() != 글.strip():
        audit.record(me.아이디, "AI 어시스턴트", "팀 메모", 항목="팀 메모", 이전값=전[:500], 새값=글.strip()[:500])
    return _가기(self, msg="팀 메모를 저장했습니다.")
    return _없는주소(self)


def _저장(me: User, 정보: dict, *, sid=None, 출처: str = "") -> dict:
    s = assistant.save_skill(정보["이름"], 정보["설명"], 정보["본문"], 파일=정보.get("파일"), 출처=출처,
                             누가=me.아이디, id=sid)
    audit.record(me.아이디, "AI 어시스턴트", s["이름"], 항목="스킬", 비고="스킬 " + ("고침" if sid else "저장")
                 + (f" ({출처})" if 출처 else ""))
    return s


@라우트("POST", '/admin/assistant/skill', 권한='에이전트_관리')
def post_admin_assistant_skill(self, me, path):
    f = _폼(self)
    sid = int(f["id"]) if f.get("id", "").isdigit() else None
    전 = assistant.skill(sid) if sid else None
    try:
        s = _저장(me, {"이름": f.get("이름", ""), "설명": f.get("설명", ""), "본문": f.get("본문", ""),
                     "파일": 전["파일"] if 전 else None}, sid=sid, 출처=전["출처"] if 전 else "")
    except SkillError as exc:
        return _가기(self, err=str(exc), 덧=f"&edit={sid}" if sid else "")
    return _가기(self, msg=f"스킬 «{s['이름']}» 을 저장했습니다.")
    return _없는주소(self)


@라우트("POST", '/admin/assistant/upload', 권한='에이전트_관리')
def post_admin_assistant_upload(self, me, path):
    form = parse_multipart(self._read_body(), self.headers.get("Content-Type", ""))
    f = next((x for x in form.files if x.content), None)
    if f is None:
        return _가기(self, err="파일을 고르세요.")
    try:
        if Path(f.filename).suffix.lower() == ".zip":
            정보 = zip_읽기(f.content)
            출처 = f"zip: {Path(f.filename).name}"
            if 정보["스크립트"]:
                출처 += " · 스크립트: " + ", ".join(정보["스크립트"][:20])
            if 정보["빠짐"]:
                출처 += " · 넣지 않은 파일(형식 · 크기): " + ", ".join(정보["빠짐"][:20])
        else:
            정보 = SKILL_읽기(f.content.decode("utf-8", "replace"))
            출처 = f"파일: {Path(f.filename).name}"
        if not 정보["이름"]:
            raise SkillError("SKILL.md 맨 위에 name 이 없습니다 (--- name: … description: … ---).")
        if not 정보["설명"]:
            raise SkillError("SKILL.md 맨 위에 description 이 없습니다 — AI 가 언제 쓸지 고르는 데 필요합니다.")
        겹침 = assistant.skill(정보["이름"])
        s = _저장(me, 정보, sid=겹침["id"] if 겹침 else None, 출처=출처)
    except SkillError as exc:
        return _가기(self, err=str(exc))
    스크립트 = sum(1 for n, t in s["파일"].items() if 파일종류(n, t) == "스크립트")
    return _가기(self, msg=f"스킬 «{s['이름']}» 을 {'바꿨' if 겹침 else '넣었'}습니다 (파일 {len(s['파일'])}개"
                         + (f" · 스크립트 {스크립트}개" if 스크립트 else "") + ").")
    return _없는주소(self)


def _sid(self) -> int:
    v = _폼(self).get("id", "")
    return int(v) if v.isdigit() else 0


@라우트("POST", '/admin/assistant/skill/toggle', 권한='에이전트_관리')
def post_admin_assistant_skill_toggle(self, me, path):
    s = assistant.skill(_sid(self))
    if not s:
        return _가기(self, err="없는 스킬입니다.")
    assistant.set_skill_on(s["id"], not s["켜짐"], 누가=me.아이디)
    audit.record(me.아이디, "AI 어시스턴트", s["이름"], 항목="스킬", 비고="스킬 " + ("끔" if s["켜짐"] else "켬"))
    return _가기(self, msg=f"스킬 «{s['이름']}» 을 {'껐' if s['켜짐'] else '켰'}습니다.")
    return _없는주소(self)


@라우트("POST", '/admin/assistant/skill/ok', 권한='에이전트_관리')
def post_admin_assistant_skill_ok(self, me, path):
    s = assistant.skill(_sid(self))
    if not s:
        return _가기(self, err="없는 스킬입니다.")
    assistant.set_skill_on(s["id"], s["켜짐"], 누가=me.아이디)      # 마지막 고친이를 관리자로
    audit.record(me.아이디, "AI 어시스턴트", s["이름"], 항목="스킬", 비고=f"에이전트({s['고친이']})가 고친 스크립트 확인함")
    return _가기(self, msg=f"스킬 «{s['이름']}» 의 스크립트를 확인했습니다.")
    return _없는주소(self)


@라우트("POST", '/admin/assistant/skill/delete', 권한='에이전트_관리')
def post_admin_assistant_skill_delete(self, me, path):
    이름 = assistant.delete_skill(_sid(self))
    if not 이름:
        return _가기(self, err="없는 스킬입니다.")
    audit.record(me.아이디, "AI 어시스턴트", 이름, 항목="스킬", 비고="스킬 지움")
    return _가기(self, msg=f"스킬 «{이름}» 을 지웠습니다.")
    return _없는주소(self)
