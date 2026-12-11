"""채용 현황.
"""

from __future__ import annotations

import html
import json
import urllib.parse

from ... import normalize as N
from ...auth import can, User
from ...edit import custom_field_spec, validate_custom, ValidationError
from ...export import build_xlsx
from ...recruit import STAGES, YEAR_COLUMN, 올해
from ...timeutil import now_kst

from ..state import audit, auth, recruit, registry, store
from ..columns import 연도글, 열이름도움, _표값맵, MANAGE_COLUMNS, 라벨, 머리글, 열목록, 열폭
from ..layout import _page, _알림, _없는주소, _정적JS
from ..router import 라우트, 로그인만


#: 채용 현황 화면 전용 — 부서를 바꾸면 과제 목록이 따라 바뀐다
_RECRUIT_JS = _정적JS("recruit.js")


def 고른연도(params: dict) -> int | None:
    """주소의 `year` — 입사 목표 연도. 안 주면 올해, `all` 이면 전체(None)."""
    값 = (params.get("year") or [""])[0].strip()
    if 값 == "all":
        return None
    try:
        y = int(값)
        return y if 2000 <= y <= 2100 else 올해()
    except ValueError:
        return 올해()


def 연도주소(연도: int | None) -> str:
    return f"/recruit?year={연도 if 연도 else 'all'}"


def _recruit_rows(me: User, sort: str = "", 연도: int | None = None):
    """채용 현황 표에 나갈 (레코드, 진행, 값 함수) 를 만든다.

    화면과 엑셀이 같은 데이터를 보게 하려고 한 곳에서 만든다.
    연도(입사 목표 연도)를 주면 그 해 채용 건만, None 이면 사람마다 대표 건.
    """
    보이는과제 = auth.visible_project_ids(me)      # None 이면 전부
    진행맵 = recruit.all(연도)
    부서명 = {d["id"]: d["이름"] for d in auth.departments()}
    과제명 = {p["id"]: p["이름"] for p in auth.projects()}

    # **채용을 시작한 사람만** 채용 현황에 올라온다. 전체 명단에 등록만 된
    # 사람까지 여기 있으면, 지금 뽑고 있는 사람이 몇 명인지 알 수가 없다.
    시작한사람 = recruit.started(연도)
    records = [r for r in store.list_all() if r.지원자_ID in 시작한사람]
    if 보이는과제 is not None:
        records = [
            r for r in records
            if (진행맵.get(r.지원자_ID) and 진행맵[r.지원자_ID].project_id in 보이는과제)
        ]

    사용자값맵 = store.custom_map()
    사용자열이름 = set(store.field_names())
    관리값맵 = store.meta_map()
    수식들 = store.field_formulas()
    수식표값 = _표값맵() if 수식들 else {}

    def 값(rec, col: str, 보임: bool = True) -> str:
        """칸 값. `보임` 이면 수식 열의 빈칸은 수식 값으로 (고치는 칸에는 False)."""
        p = 진행맵.get(rec.지원자_ID)
        if col in MANAGE_COLUMNS:
            return 관리값맵.get(rec.지원자_ID, {}).get(col, "")
        if col == "부서":
            return 부서명.get(p.부서_id, "") if p else ""
        if col == "과제":
            return 과제명.get(p.project_id, "") if p else ""
        if col == "최종상태":
            return p.최종상태 if p else "미시작"
        if col == "채용_비고":
            return p.채용_비고 if p else ""
        if col == YEAR_COLUMN:
            return 연도글(p)
        if col in STAGES:
            return (p.단계상태.get(col, "") if p else "")
        if col in 사용자열이름:
            v = 사용자값맵.get(rec.지원자_ID, {}).get(col, "")
            if 보임 and col in 수식들 and not v.strip():
                v = 수식표값.get(rec.지원자_ID, {}).get(col, "")
            return v
        return str(rec.to_row(registry).get(col, "") or "")

    def 정렬키(rec):
        p = 진행맵.get(rec.지원자_ID)
        기본 = p.정렬키() if p else (0, 0, 0)
        if sort:
            return (기본[0], 값(rec, sort).lower())   # 불합격은 어떤 정렬에서도 아래로
        return 기본

    records.sort(key=정렬키)
    return records, 진행맵, 값


def _연도칸들(지금: int | None) -> list[int]:
    """고를 수 있는 입사 목표 연도 — 작년 ~ 3년 뒤, 그리고 건이 있는 해."""
    올 = 올해()
    return sorted(set(range(올 - 1, 올 + 3)) | set(recruit.years())
                  | ({지금} if 지금 else set()))


def _연도탭(me: User, 연도: int | None) -> str:
    """채용 현황 위쪽 연도 고르기. 해마다 채용 중인 사람 수를 붙인다."""
    보이는과제 = auth.visible_project_ids(me)

    def 몇명(y: int | None) -> int:
        진행 = recruit.all(y)
        return sum(1 for p in 진행.values()
                   if p.시작함 and (보이는과제 is None or p.project_id in 보이는과제))

    올 = 올해()
    해들 = sorted(set(recruit.years()) | {올, 올 + 1} | ({연도} if 연도 else set()))
    조각 = []
    for y in [*해들, None]:
        n = 몇명(y)
        켬 = (y == 연도)
        조각.append(
            f"<a class='btn sec' href='{연도주소(y)}'"
            + (" style='border-color:var(--accent);color:var(--accent);font-weight:700'"
               if 켬 else "")
            + f">{(str(y) + '년') if y else '전체'}"
            + (f" <span class='muted'>{n}</span>" if n else "") + "</a>")
    return ("<div class='bar' style='margin:0 0 8px;display:flex;flex-wrap:wrap;gap:4px;"
            "align-items:center'><b style='margin-right:6px'>입사 목표 연도</b>"
            + " ".join(조각)
            + "<span class='tip' tabindex='0' data-tip='채용 건은 입사 목표 연도별로 따로 관리합니다.\n"
              "연도 칸을 바꿔 저장하면 그 건이 단계 기록째로 다른 해로 옮겨 갑니다.\n"
              "«전체» 는 사람마다 지금 진행 중인 건(가장 늦은 해)을 보여 줍니다.'>i</span></div>")


def _recruit_page(me: User, sort: str = "", error: str = "", msg: str = "",
                  연도: int | None = None) -> bytes:
    """채용 현황 관리.

    현업은 배정된 과제의 지원자만 보인다. 기본 정렬은 불합격을 맨 아래로 내린다.

    화면 규칙:
      - **저장 버튼은 맨 위 하나뿐이다.** 여러 사람 상태를 바꾸고 한 번에 저장한다.
      - **지원자 정보 열은 여기서 못 고친다.** 채용 상태를 보는 화면이라
        지원자 정보까지 고칠 수 있으면 실수로 덮어쓰기 쉽다.
        고칠 일이 있으면 전체 명단이나 상세 화면에서 한다.
    """
    records, 진행맵, 값 = _recruit_rows(me, sort, 연도)
    수식들 = store.field_formulas()
    보이는과제 = auth.visible_project_ids(me)
    depts = auth.departments()
    projects = auth.projects()

    표열 = store.arrange(recruit.columns())
    if YEAR_COLUMN not in 표열:
        # 연도를 옮기는 칸이라 늘 보인다 (열 구성을 예전에 정해 둔 화면에도)
        자리 = 표열.index("한글_이름") + 1 if "한글_이름" in 표열 else 0
        표열 = 표열[:자리] + [YEAR_COLUMN] + 표열[자리:]
    이름표 = 라벨(표열)
    고를수있는상태 = recruit.statuses()
    메일가능 = can(me, "메일_발송")
    # '채용 현황' 으로 만든 추가 열은 **여기서** 고친다. 그 열의 자리가 여기니까.
    채용사용자열 = {f["이름"]: f for f in store.fields()
                if (f.get("구분") or "지원자 정보") == "채용 현황"}
    열번호 = {c: n for n, c in enumerate(표열) if c in 채용사용자열}
    수정가능 = can(me, "채용현황_수정")
    담당자 = can(me, "지원자_수정")
    긴글열 = store.긴글열()

    부서옵션전체 = "".join(
        f"<option value='{d['id']}'>{html.escape(d['이름'])}</option>" for d in depts
    )
    과제_by_부서: dict[int, list] = {}
    for pr in projects:
        과제_by_부서.setdefault(pr["부서_id"], []).append(pr)
    # 부서를 바꾸면 과제 목록이 따라 바뀌어야 한다 (페이지를 새로 그리지 않고)
    과제표 = json.dumps(
        {str(k): [[pr["id"], pr["이름"]] for pr in v] for k, v in 과제_by_부서.items()},
        ensure_ascii=False,
    )

    rows = []
    for rec in records:
        p = 진행맵.get(rec.지원자_ID)
        cid = rec.지원자_ID
        cells = []
        for col in 표열:
            v = html.escape(값(rec, col))
            if col == YEAR_COLUMN and 수정가능 and p is not None and p.연도:
                opts = "".join(
                    f"<option value='{y}'{' selected' if y == p.연도 else ''}>{y}</option>"
                    for y in _연도칸들(p.연도))
                cells.append(
                    f"<td class='ctl'><select form='recruitform'"
                    f" name='연도_{html.escape(cid)}' data-orig='{p.연도}'"
                    f" title='바꿔 저장하면 이 채용 건이 단계 기록째로 그 해로 옮겨 갑니다'"
                    f" onchange='markDirty(this)'>{opts}</select></td>")
                continue
            if col in STAGES and 수정가능:
                opts = "".join(
                    f"<option value='{html.escape(st)}'"
                    f"{' selected' if st == 값(rec, col) else ''}>{html.escape(st) or '-'}</option>"
                    for st in 고를수있는상태
                )
                cells.append(
                    f"<td class='ctl'><select form='recruitform' class='stsel'"
                    f" name='단계_{html.escape(cid)}_{html.escape(col)}' data-v='{v}'"
                    f" data-orig='{v}' onchange='markDirty(this);this.dataset.v=this.value'>"
                    f"{opts}</select></td>"
                )
            elif col == "부서" and 담당자:
                현재부서 = p.부서_id if p else None
                옵션 = "".join(
                    f"<option value='{d['id']}'{' selected' if d['id'] == 현재부서 else ''}>"
                    f"{html.escape(d['이름'])}</option>" for d in depts
                )
                cells.append(
                    f"<td class='ctl'><select form='recruitform'"
                    f" name='부서_{html.escape(cid)}' data-orig='{v}'"
                    f" onchange=\"markDirty(this);syncProjects(this)\""
                    f" data-cid='{html.escape(cid)}'>"
                    f"<option value=''>-</option>{옵션}</select></td>"
                )
            elif col == "과제" and 담당자:
                현재부서 = p.부서_id if p else None
                현재과제 = p.project_id if p else None
                과제옵션 = "".join(
                    f"<option value='{pr['id']}'{' selected' if pr['id'] == 현재과제 else ''}>"
                    f"{html.escape(pr['이름'])}</option>"
                    for pr in 과제_by_부서.get(현재부서, [])
                )
                cells.append(
                    f"<td class='ctl'><select form='recruitform'"
                    f" name='과제_{html.escape(cid)}' id='proj-{html.escape(cid)}'"
                    f" data-orig='{v}' onchange='markDirty(this)'>"
                    f"<option value=''>-</option>{과제옵션}</select></td>"
                )
            elif col == "채용_비고" and 수정가능:
                칸 = (
                    f"<textarea form='recruitform' rows='2'"
                    f" name='채용비고_{html.escape(cid)}'"
                    f" style='width:180px;resize:vertical'"
                    f" data-orig='{v}' oninput='markDirty(this)'>{v}</textarea>"
                    if "채용_비고" in 긴글열 else
                    f"<input type='text' form='recruitform'"
                    f" name='채용비고_{html.escape(cid)}' value='{v}' style='width:180px'"
                    f" data-orig='{v}' oninput='markDirty(this)'>"
                )
                cells.append(f"<td class='ctl'>{칸}</td>")
            elif col in 채용사용자열 and 수정가능:
                spec = custom_field_spec(채용사용자열[col], col in 긴글열)
                이름 = f"사용자_{열번호[col]}_{html.escape(cid)}"
                # 고치는 칸에는 **사람이 적은 값**만. 수식 값은 흐린 안내로.
                원 = 값(rec, col, 보임=False)
                수식값 = 값(rec, col) if col in 수식들 and not 원.strip() else ""
                v = html.escape(원)
                안내 = html.escape(f"비워 두면 수식 값 ({수식값})" if col in 수식들
                                 else spec.도움말)
                if spec.입력 == "select":
                    옵션 = "".join(
                        f"<option{' selected' if o == 원 else ''}>"
                        f"{html.escape(o) or (f'(수식: {수식값})' if col in 수식들 else '')}"
                        "</option>" for o in spec.선택지
                    )
                    칸 = (f"<select form='recruitform' name='{이름}' data-orig='{v}'"
                         f" onchange='markDirty(this)'>{옵션}</select>")
                elif spec.입력 == "긴글":
                    칸 = (f"<textarea form='recruitform' name='{이름}' rows='2'"
                         f" style='width:140px;resize:vertical' data-orig='{v}'"
                         f" oninput='markDirty(this)'"
                         f" title='{안내}' placeholder='{안내}'>{v}</textarea>")
                else:
                    칸 = (f"<input type='text' form='recruitform' name='{이름}'"
                         f" value='{v}' style='width:140px' data-orig='{v}'"
                         f" oninput='markDirty(this)'"
                         f" title='{안내}' placeholder='{안내}'>")
                cells.append(f"<td class='ctl'>{칸}</td>")
            elif col == "최종상태":
                cells.append(f"<td><span class='stv' data-v='{v}'>{v}</span></td>")
            elif col in STAGES:
                cells.append(f"<td><span class='stv' data-v='{v}'>{v or '-'}</span></td>")
            elif col == "한글_이름":
                # 이름을 누르면 상세 — '상세' 열을 따로 두지 않는다 (전체 명단과 같다).
                cells.append(f"<td class='{열폭(col)} pname2'><a href='/candidate?id="
                             f"{urllib.parse.quote(cid)}'>{v or '(이름 없음)'}</a></td>")
            else:
                # 지원자 정보 열은 보기만 한다 (고치려면 전체 명단/상세에서)
                cells.append(f"<td class='{열폭(col)}' title='{v}'>{v}</td>")
        체크 = (f"<td><input type='checkbox' form='mailform' name='ids'"
              f" value='{html.escape(cid)}'></td>" if 메일가능 else "")
        # 이름 열을 숨겨 둔 표에서도 상세로 갈 수 있게, 그때만 '상세' 칸을 둔다.
        링크 = ("" if "한글_이름" in 표열 else
              f"<td><a href='/candidate?id={urllib.parse.quote(cid)}'>상세</a></td>")
        단계값 = " ".join(f"st{i}-{(p.단계상태.get(st, '') if p else '') or '없음'}"
                       for i, st in enumerate(STAGES))
        묶음 = ("dup " if p and p.탈락 else "") + 단계값
        # 이 줄이 어느 해 건인지 — 저장할 때 그 건을 고친다 (전체 보기에서도)
        건 = (f"<input type='hidden' form='recruitform' name='건_{html.escape(cid)}'"
             f" value='{p.연도}'>" if p is not None and p.연도 else "")
        if 건 and cells and cells[-1].endswith("</td>"):
            cells[-1] = cells[-1][:-len("</td>")] + 건 + "</td>"
        rows.append(f"<tr class='{html.escape(묶음)}'>{체크}{링크}{''.join(cells)}</tr>")

    체크머리 = ("<th><input type='checkbox' onclick='selectVisible(this)'"
             " title='보이는 줄만 선택합니다'></th>" if 메일가능 else "")
    머리 = 체크머리 + ("" if "한글_이름" in 표열 else "<th class='w-xs'></th>") + "".join(
        f"<th class='{열폭(c)}' title='{html.escape(열이름도움(c))}'>{머리글(이름표[c])}</th>" for c in 표열)
    알림 = _알림(msg=msg)
    오류 = _알림(err=error)
    안내 = (
        "배정된 과제의 지원자만 보입니다."
        if 보이는과제 is not None
        else "열 제목을 눌러 정렬하고, 표 위 칸으로 걸러 봅니다. 불합격자는 항상 아래로 갑니다."
    )
    if not (수정가능 or 담당자):
        안내 += " 보기 전용입니다."
    else:
        안내 += (" 지원자 정보 열은 여기서 고칠 수 없습니다 (전체 명단에서 고치세요)."
              " <b>채용_비고</b>는 이번 채용에 대한 메모입니다 — 그 사람 자체에 대한"
              " 메모는 전체 명단·상세의 <b>비고</b>에 적으세요.")
    열이름칸 = "".join(
        f"<input type='hidden' form='recruitform' name='사용자열_{n}'"
        f" value='{html.escape(c)}'>" for c, n in 열번호.items()
    )
    # 파란 띠를 두 개 쌓으면 화면이 무겁다. 띠는 하나로 두고 그 안에 단추를
    # 나란히 놓는다. 폼은 표 밖에 두고 form= 로 잇는다 (폼 중첩 금지).
    메일폼 = (
        "<form method='post' action='/mail/compose' id='mailform'>"
        f"<input type='hidden' name='back' value='{연도주소(연도)}'></form>"
        if rows and 메일가능 else ""
    )
    저장폼 = (
        "<form method='post' action='/recruit/save' id='recruitform'>"
        f"<input type='hidden' name='year' value='{연도 or 'all'}'>"
        + 열이름칸 + "</form>"
        if rows and (수정가능 or 담당자) else ""
    )
    단추들 = []
    if 저장폼:
        단추들.append("<button type='submit' form='recruitform'>고친 내용 저장</button>")
    if 메일폼:
        단추들.append("<button type='submit' form='mailform' class='sec'>"
                    "선택한 사람에게 메일</button>")
    저장바 = (
        메일폼 + 저장폼
        + "<div class='mergebar'>" + " ".join(단추들)
        + "<span class='muted'>"
        + ("여러 줄을 고친 뒤 <b>한 번만</b> 누르세요. " if 저장폼 else "")
        + ("메일은 체크한 사람에게만 가요." if 메일폼 else "")
        + "</span></div>"
        if 단추들 else ""
    )
    메일바 = ""
    열구성 = (
        "<a class='btn sec' href='/recruit/columns'>표 열 구성</a> "
        if can(me, "열_구성") else ""
    )
    빈화면 = (
        (f"<p class='muted'><b>{연도}년 입사 목표</b>로 채용 중인 사람이 없습니다.</p>"
         if 연도 else "")
        + "<p class='muted'>여기에는 <b>채용을 시작한 사람만</b> 나옵니다. "
        + ("<a href='/'>전체 명단</a> 에서 `채용 시작` 을 누르세요.</p>"
           if can(me, "지원자_목록") else "채용담당자가 시작하면 보입니다.</p>")
    )
    표 = (
        "<div class='scroll'><table data-name='채용현황'"
        f" data-export='/recruit/export.xlsx?year={연도 or 'all'}'>"
        f"<tr>{머리}</tr>{''.join(rows)}</table></div>"
        if rows else 빈화면
    )
    # 표가 비어 있을 때는 빈 화면 안내가 같은 말을 하므로 두 번 쓰지 않는다.
    출처 = (
        " <a href='/'>전체 명단</a> 에서 <b>채용 시작</b>을 누른 사람만 여기 올라옵니다."
        if rows and can(me, "지원자_목록") else ""
    )
    # 단계 요약 — 단계마다 몇 명이 어느 상태인지. 누르면 그 사람만 보인다.
    요약 = []
    if records:
        세기 = lambda i, st: sum(
            1 for r in records
            if ((진행맵.get(r.지원자_ID).단계상태.get(STAGES[i], "")
                 if 진행맵.get(r.지원자_ID) else "") or "없음") == st)
        for i, 단계 in enumerate(STAGES):
            조각 = []
            for 상태 in [x for x in 고를수있는상태 if x] :
                n = 세기(i, 상태)
                if n:
                    조각.append(f"<button type='button' class='stchip' data-v='{html.escape(상태)}'"
                              f" data-f='st{i}-{html.escape(상태)}' onclick='stFilter(this)'>"
                              f"{html.escape(상태)} {n}</button>")
            시작안함 = 세기(i, "없음")
            요약.append(
                f"<div class='stg'><b>{html.escape(단계)}</b>"
                + ("".join(조각) or "<span class='muted'>아직 없음</span>")
                + (f"<span class='muted' style='margin-left:4px'>· 시작 전 {시작안함}</span>"
                   if 시작안함 and 조각 else "") + "</div>")
    요약줄 = ("<div class='stsum'>" + "<span class='stg-arrow'>→</span>".join(요약)
             + "<button type='button' class='stchip all' data-f='' onclick='stFilter(this)'"
               " style='display:none'>전체 보기</button></div>") if 요약 else ""
    도움 = html.escape(" ".join(x for x in (
        안내.replace("<b>", "").replace("</b>", ""),
        출처.replace("<a href='/'>", "").replace("</a>", "").replace("<b>", "")
           .replace("</b>", "")) if x))
    return _page(
        "채용 현황",
        f"""{알림}{오류}
        <h1 class='pt'>채용 현황 <span class='sub'>{(str(연도) + '년 입사 목표 · ') if 연도 else ''}{len(records)}명</span>
          <span class='tip' tabindex='0' data-tip='{도움}'>i</span>
          <span style='flex:1'></span>{열구성}</h1>
        {_연도탭(me, 연도)}
        {요약줄}
        <div class='card'>
        {메일바}{저장바}{표}</div>
        <script>var 과제표 = {과제표};{_RECRUIT_JS}</script>""",
        me=me,
    )


def _recruit_columns_page(me: User) -> bytes:
    """관리자가 채용 현황 표에 보일 열과 순서를 정한다."""
    전체 = [c for _, c, _ in 열목록()]
    현재 = recruit.columns()
    항목 = "".join(
        f"<label style='display:block;padding:3px 0'>"
        f"<input type='checkbox' name='col' value='{html.escape(c)}'"
        f"{' checked' if c in 현재 else ''}> {html.escape(c)}</label>"
        for c in 전체
    )
    순서 = ", ".join(현재)
    return _page(
        "표 열 구성",
        f"""<div class='card'><h2>채용 현황 표에 보일 열</h2>
        <p class='muted'>체크한 열만 보입니다. 순서는 아래 칸에 쉼표로 적은 순서를 따릅니다.</p>
        <form method='post' action='/recruit/columns'>
          <div style='columns:3'>{항목}</div>
          <p>순서(쉼표 구분, 비우면 체크 순서대로):<br>
          <input type='text' name='order' value='{html.escape(순서)}' style='width:100%'></p>
          <button type='submit'>저장</button>
          <a class='btn sec' href='/recruit'>취소</a>
        </form></div>""",
        me=me,
    )


@라우트("GET", '/recruit', 권한=로그인만)
def get_recruit(self, me, path):
    params = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
    return self._send(
        _recruit_page(me, (params.get("sort") or [""])[0],
                      (params.get("err") or [""])[0],
                      (params.get("msg") or [""])[0],
                      고른연도(params))
    )
    return _없는주소(self)


@라우트("GET", '/recruit/export.xlsx', 권한=('채용현황_수정', '지원자_조회'))
def get_recruit_export_xlsx(self, me, path):
    if not (can(me, "채용현황_수정") or can(me, "지원자_조회")):
        return self._deny()
    # 이름을 표열 로 두면 이 함수 안에서 모듈 함수 표열() 을 가린다
    # (파이썬은 함수 어디서든 대입이 있으면 그 이름을 지역으로 본다).
    채용열 = store.arrange(recruit.columns())
    이름표 = 라벨(채용열)
    물음 = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
    연도 = 고른연도(물음)
    if YEAR_COLUMN not in 채용열:
        채용열 = [YEAR_COLUMN, *채용열]
        이름표 = 라벨(채용열)
    records, _진행, 값 = _recruit_rows(me, (물음.get("sort") or [""])[0], 연도)
    rows = [{이름표[c]: 값(rec, c) for c in 채용열} for rec in records]
    stamp = now_kst().strftime("%Y%m%d_%H%M")
    return self._send(
        build_xlsx(rows, [이름표[c] for c in 채용열]),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        extra={"Content-Disposition":
               f'attachment; filename="recruit_{연도 or "all"}_{stamp}.xlsx"'},
    )
    return _없는주소(self)


@라우트("GET", '/recruit/columns', 권한='열_구성', 거부말='표 열 구성은 관리자만 바꿀 수 있습니다.')
def get_recruit_columns(self, me, path):
    return self._send(_recruit_columns_page(me))
    return _없는주소(self)


@라우트("POST", '/recruit/save', 권한=('채용현황_수정', '지원자_수정'))
def post_recruit_save(self, me, path):
    # 표 전체가 한 번에 온다. 실제로 값이 달라진 것만 저장한다.
    data = urllib.parse.parse_qs(
        self._read_body().decode("utf-8", "replace"), keep_blank_values=True
    )
    보이는 = auth.visible_project_ids(me)
    바뀐것: list[str] = []
    긴글열 = store.긴글열()
    이름맵 = {r.지원자_ID: (r.한글_이름 or r.영문_이름 or r.지원자_ID)
             for r in store.list_all()}

    뷰 = (data.get("year") or [""])[0]
    돌아갈 = 연도주소(None if 뷰 == "all" else 고른연도({"year": [뷰]}))

    def 건연도(cid: str) -> int | None:
        """이 줄이 고치는 채용 건의 연도 (화면이 보낸 것). 없으면 대표 건."""
        값 = (data.get(f"건_{cid}") or [""])[0]
        return int(값) if 값.isdigit() else None

    def 볼수있나(cid: str) -> bool:
        return 보이는 is None or recruit.get(cid, 건연도(cid)).project_id in 보이는

    # 1) 단계 상태
    if can(me, "채용현황_수정"):
        for key, 값들 in data.items():
            if not key.startswith("단계_"):
                continue
            몸통 = key[len("단계_"):]
            for 단계 in STAGES:
                if 몸통.endswith("_" + 단계):
                    cid = 몸통[: -(len(단계) + 1)]
                    break
            else:
                continue
            if not 볼수있나(cid):
                continue
            try:
                이전 = recruit.set_stage(cid, 단계, 값들[0], me.아이디, 건연도(cid))
            except ValueError as exc:
                return self._redirect(돌아갈 + "&err=" + urllib.parse.quote(str(exc)))
            if 이전 != 값들[0]:
                audit.record(me.아이디, "채용현황", cid, 항목=단계,
                             이전값=이전, 새값=값들[0])
                바뀐것.append(f"{이름맵.get(cid, cid)} {단계} {값들[0] or '(빈칸)'}")

        # 2) 채용 비고 (지원자 쪽 '비고' 와 다른 값이다)
        for key, 값들 in data.items():
            if not key.startswith("채용비고_"):
                continue
            cid = key[len("채용비고_"):]
            if not 볼수있나(cid):
                continue
            새비고 = (N.paragraph(값들[0]) if "채용_비고" in 긴글열
                    else N.text(값들[0]))
            이전 = recruit.set_note(cid, 새비고, me.아이디, 건연도(cid))
            if 이전 != 새비고:
                audit.record(me.아이디, "채용현황", cid, 항목="채용_비고",
                             이전값=이전, 새값=새비고)
                바뀐것.append(f"{이름맵.get(cid, cid)} 채용_비고")

        # 3) '채용 현황' 으로 만든 추가 열
        for 키, 열이름들 in data.items():
            if not 키.startswith("사용자열_"):
                continue
            n = 키[len("사용자열_"):]
            열이름 = 열이름들[0]
            정의 = store.field(열이름)
            if 정의 is None or (정의.get("구분") or "지원자 정보") != "채용 현황":
                continue
            앞머리 = f"사용자_{n}_"
            for k2, 값들2 in data.items():
                if not k2.startswith(앞머리):
                    continue
                cid = k2[len(앞머리):]
                if not 볼수있나(cid):
                    continue
                try:
                    새값 = validate_custom(정의, 값들2[0], 열이름 in 긴글열)
                except ValidationError as exc:
                    return self._redirect(
                        돌아갈 + "&err=" + urllib.parse.quote(str(exc)))
                이전 = store.set_custom(cid, 열이름, 새값)
                if 이전 != 새값:
                    audit.record(me.아이디, "채용현황", cid, 항목=열이름,
                                 이전값=이전, 새값=새값)
                    바뀐것.append(f"{이름맵.get(cid, cid)} {열이름}")

    # 4) 부서 / 과제 (지원자 수정 권한이 있어야 배정할 수 있다)
    if can(me, "지원자_수정"):
        for key, 값들 in data.items():
            if not key.startswith("부서_"):
                continue
            cid = key[len("부서_"):]
            dept = 값들[0]
            proj = (data.get(f"과제_{cid}") or [""])[0]
            부서_id = int(dept) if dept.isdigit() else None
            project_id = int(proj) if proj.isdigit() else None
            # 부서를 바꾸면 그 부서에 속하지 않는 과제는 떨어뜨린다
            if project_id is not None:
                소속 = {pr["id"] for pr in auth.projects(부서_id)} if 부서_id else set()
                if project_id not in 소속:
                    project_id = None
            옛부서, 옛과제 = recruit.set_assignment(cid, 부서_id, project_id, me.아이디,
                                                  건연도(cid))
            if (옛부서, 옛과제) != (부서_id, project_id):
                audit.record(me.아이디, "채용현황", cid, 항목="부서/과제",
                             이전값=f"{옛부서}/{옛과제}", 새값=f"{부서_id}/{project_id}")
                바뀐것.append(f"{이름맵.get(cid, cid)} 부서/과제")

    # 5) 입사 목표 연도 옮기기 — 맨 끝에 한다 (위에서 고친 것이 옛 연도 건에 들어간 뒤)
    if can(me, "채용현황_수정"):
        for key, 값들 in data.items():
            if not key.startswith("연도_"):
                continue
            cid = key[len("연도_"):]
            옛 = 건연도(cid)
            새 = (값들[0] or "").strip()
            if 옛 is None or not 새.isdigit() or int(새) == 옛 or not 볼수있나(cid):
                continue
            try:
                옮김 = recruit.move_year(cid, 옛, int(새), me.아이디)
            except ValueError as exc:
                return self._redirect(돌아갈 + "&err=" + urllib.parse.quote(
                    f"{이름맵.get(cid, cid)}: {int(새)}년 채용 건이 이미 있어 옮기지 못했습니다."
                    if "이미" in str(exc) else str(exc)))
            if 옮김:
                audit.record(me.아이디, "채용현황", cid, 항목="입사 목표 연도",
                             이전값=str(옛), 새값=새)
                바뀐것.append(f"{이름맵.get(cid, cid)} {옛}→{새}년")

    if not 바뀐것:
        return self._redirect(돌아갈 + "&msg=" + urllib.parse.quote("바뀐 내용이 없습니다."))
    보임 = ", ".join(바뀐것[:5]) + (" 외" if len(바뀐것) > 5 else "")
    return self._redirect(돌아갈 + "&msg=" + urllib.parse.quote(
        f"{len(바뀐것)}건 저장했습니다 — {보임}"))
    return _없는주소(self)


@라우트("POST", '/recruit/statuses', 권한='열_구성', 거부말='표 항목 설정은 관리자만 바꿀 수 있습니다.')
def post_recruit_statuses(self, me, path):
    # 단계에서 고를 수 있는 상태 목록. 네 단계가 같은 목록을 쓴다.
    data = urllib.parse.parse_qs(
        self._read_body().decode("utf-8", "replace"), keep_blank_values=True
    )
    목록 = [v.strip() for v in (data.get("choices") or [""])[0].split("|")]
    try:
        이전 = recruit.set_statuses(목록)
    except ValueError as exc:
        return self._redirect("/fields?err=" + urllib.parse.quote(str(exc)))
    지금 = recruit.statuses()
    if 지금 != 이전:
        audit.record(me.아이디, "표항목", "단계 상태", 항목="선택지",
                     이전값=" | ".join(x for x in 이전 if x),
                     새값=" | ".join(x for x in 지금 if x))
    return self._redirect("/fields?msg=" + urllib.parse.quote(
        "단계 상태 목록을 바꿨습니다: "
        + ", ".join(x or "(빈칸)" for x in 지금)))
    return _없는주소(self)


@라우트("POST", '/recruit/columns', 권한='열_구성', 거부말='표 열 구성은 관리자만 바꿀 수 있습니다.')
def post_recruit_columns(self, me, path):
    data = urllib.parse.parse_qs(self._read_body().decode("utf-8", "replace"))
    고른것 = data.get("col") or []
    순서문 = (data.get("order") or [""])[0]
    if 순서문.strip():
        원하는 = [c.strip() for c in 순서문.split(",") if c.strip()]
        최종 = [c for c in 원하는 if c in 고른것] + [c for c in 고른것 if c not in 원하는]
    else:
        최종 = 고른것
    recruit.set_columns(최종)
    audit.record(me.아이디, "채용현황", "(표 열)", 비고=f"열 구성 변경: {', '.join(최종)}")
    return self._redirect("/recruit")
    return _없는주소(self)
