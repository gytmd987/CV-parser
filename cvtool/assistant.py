"""AI 어시스턴트(사용자 PC 의 CV 에이전트 · 사내 코워크)가 함께 쓰는 것들 — 서버에 둔다.

    스킬      업무 절차서. 이름 · 설명 · 본문(+ 참고 파일 · 스크립트). AI 는 평소 목록만 알고 있다가 필요할 때
              본문을 읽는다. Claude/코워크 스킬(SKILL.md, 또는 그 폴더를 묶은 zip)을 그대로 올릴 수 있다.
              스킬 폴더의 파이썬 스크립트 · 서식 파일도 같이 저장한다. **서버는 실행하지 않는다** — 스크립트는
              스킬을 쓰는 쪽(사용자 PC 의 CV 에이전트, 코워크의 자기 환경)이 받아서 실행한다.
    팀 메모   늘 지킬 팀 규칙 (예: «IF 는 JCR 기준»). 모든 대화의 지시문에 들어간다.
    대화      CV 에이전트의 대화 기록. 토큰(사람)마다 따로. 지원자 정보가 섞이므로 PC 가 아니라 여기 둔다.
    예약      «매주 월요일 9시에 검토 필요 정리» 같은 정해진 일. 실행은 CV 에이전트가 켜져 있을 때 한다.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

from .dbconn import Db, atomic
from .fsutil import secure_dir, secure_file
from .timeutil import now_kst

_SCHEMA = """
CREATE TABLE IF NOT EXISTS skills (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    이름       TEXT NOT NULL UNIQUE,
    설명       TEXT DEFAULT '',
    본문       TEXT DEFAULT '',
    파일_json  TEXT DEFAULT '{}',
    켜짐       INTEGER DEFAULT 1,
    출처       TEXT DEFAULT '',
    고친이      TEXT DEFAULT '',
    고친때      TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS memo (
    키    TEXT PRIMARY KEY,
    글    TEXT DEFAULT '',
    고친이 TEXT DEFAULT '',
    고친때 TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS conversations (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    주인       TEXT NOT NULL,
    제목       TEXT DEFAULT '',
    메시지_json TEXT DEFAULT '[]',
    사건_json  TEXT DEFAULT '[]',
    예약_id    INTEGER,
    읽음       INTEGER DEFAULT 1,
    만든때      TEXT DEFAULT '',
    고친때      TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS conv_owner ON conversations (주인, 고친때);
CREATE TABLE IF NOT EXISTS schedules (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    주인       TEXT NOT NULL,
    이름       TEXT NOT NULL,
    할일       TEXT NOT NULL,
    주기_json  TEXT NOT NULL,
    켜짐       INTEGER DEFAULT 1,
    마지막실행   TEXT DEFAULT '',
    만든때      TEXT DEFAULT '',
    고치기      INTEGER DEFAULT 1
);
"""

#: 스킬 참고 파일로 받는 글 형식
_글파일 = (".md", ".txt", ".json", ".csv", ".yaml", ".yml", ".html", ".xml", ".tsv", ".ini", ".toml", ".cfg",
          ".sql", ".jinja", ".j2", ".tmpl", ".css")
#: 스크립트 — 글로 저장한다. 파이썬(.py)은 CV 에이전트가 사용자 PC 에서 실행할 수 있다
_스크립트 = (".py", ".sh", ".js", ".ts", ".ps1", ".bat", ".rb", ".pl", ".r")
실행되는스크립트 = (".py",)
#: 스크립트가 쓰는 서식 · 그림 파일 — base64 로 저장한다
_이진파일 = (".xlsx", ".xlsm", ".xls", ".docx", ".pptx", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".svg",
           ".ttf", ".otf", ".woff", ".woff2", ".hwp", ".hwpx", ".pkl", ".parquet", ".db", ".sqlite")
_파일한도, _전체한도 = 3_000_000, 10_000_000
#: 저장한 이진 파일 값 앞에 붙이는 표 (글 파일과 구별)
이진표 = "\x00base64:"
#: 한 사람이 남기는 대화 수 (오래된 것부터 지운다)
대화한도 = 200
#: 대화 하나에 담는 크기 (JSON 글자 수)
대화크기한도 = 3_000_000
주기종류 = ("매일", "평일", "매주", "간격")


class SkillError(ValueError):
    pass


def _지금() -> str:
    return now_kst().strftime("%Y-%m-%d %H:%M:%S")


def _따옴표풀기(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"':
        return (v[1:-1].replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t")
                .replace("\\\\", "\\"))
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return v


def 머리말_읽기(머리: str) -> dict[str, str]:
    """SKILL.md 맨 위 YAML 의 최상위 `키: 값` 들. 표준 라이브러리만 쓰는 작은 해석기.

    다루는 모양:
        description: 한 줄
        description: >            (접기 — 줄을 띄어쓰기로 잇고, 빈 줄은 줄바꿈)
          여러 줄 …
        description: |            (그대로 — 줄바꿈 유지. |- · |+ · >- · >+ 도)
          여러 줄 …
        description: "따옴표가
          다음 줄까지 이어지는 것"
        description: 따옴표 없이
          들여 써서 이어지는 줄     (YAML 처럼 띄어쓰기로 잇는다)
    중첩된 값(metadata: 아래 들여 쓴 키들)은 글 그대로 둔다. 주석(#)과 빈 줄은 건너뛴다.
    """
    import textwrap
    줄들 = (머리 or "").replace("\r\n", "\n").split("\n")
    나온: dict[str, str] = {}
    i = 0
    키줄 = re.compile(r"^([A-Za-z_][\w.-]*)\s*:(?:\s+|$)(.*)$")
    while i < len(줄들):
        m = 키줄.match(줄들[i])
        if not m:
            i += 1
            continue
        키, 값 = m.group(1).lower(), m.group(2).rstrip()
        # 줄 끝 주석 (따옴표 밖)
        if 값 and 값[0] not in "\"'" and " #" in 값:
            값 = 값.split(" #", 1)[0].rstrip()
        i += 1
        딸린 = []
        while i < len(줄들) and (not 줄들[i].strip() or 줄들[i][:1] in (" ", "\t")):
            딸린.append(줄들[i])
            i += 1
        while 딸린 and not 딸린[-1].strip():
            딸린.pop()
        블록 = re.fullmatch(r"([|>])([+-]?)\d*([+-]?)", 값)
        if 블록:
            글 = textwrap.dedent("\n".join(딸린))
            if 블록.group(1) == ">":
                문단들 = re.split(r"\n\s*\n", 글)
                글 = "\n".join(" ".join(x.strip() for x in 문단.splitlines() if x.strip()) for 문단 in 문단들)
            나온[키] = 글.strip()
        elif 값[:1] in ("\"", "'") and not (len(값) >= 2 and 값[-1] == 값[0]):
            # 여러 줄에 걸친 따옴표 값
            모음 = [값]
            for 줄 in 딸린:
                모음.append(줄.strip())
                if 줄.rstrip().endswith(값[0]):
                    break
            나온[키] = _따옴표풀기(" ".join(x for x in 모음 if x))
        elif 값:
            이어짐 = [x.split(" #", 1)[0].strip() for x in 딸린 if x.strip() and not x.strip().startswith("#")]
            이어짐 = [x for x in 이어짐 if x]
            if 딸린 and any(키줄.match(x.strip()) for x in 딸린 if x.strip()):
                이어짐 = []          # 중첩된 키들 — 이어지는 글이 아니다
            나온[키] = _따옴표풀기(" ".join([값, *이어짐]))
        else:
            나온[키] = textwrap.dedent("\n".join(딸린)).strip()   # 중첩 값 · 목록은 글 그대로
    return 나온


def SKILL_읽기(글: str) -> dict:
    """SKILL.md → {이름, 설명, 본문}. 맨 위 `---` 사이 YAML 의 name · description 을 읽는다 (여러 줄 값도)."""
    글 = (글 or "").lstrip("\ufeff").replace("\r\n", "\n")
    본문 = 글
    머리 = {}
    m = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)(.*)$", 글, re.S)
    if m:
        머리, 본문 = 머리말_읽기(m.group(1)), m.group(2)
    이름 = (머리.get("name") or "").strip()
    설명 = (머리.get("description") or "").strip()
    if not 이름:
        h = re.search(r"^#\s+(.+)$", 본문, re.M)
        이름 = h.group(1).strip() if h else ""
    return {"이름": 이름[:64], "설명": 설명[:2000], "본문": 본문.strip()}


def zip_읽기(내용: bytes) -> dict:
    """스킬 폴더 zip → {이름, 설명, 본문, 파일: {경로: 글 | 이진표+base64}, 스크립트: [경로], 빠짐: [경로]}."""
    import base64
    try:
        z = zipfile.ZipFile(io.BytesIO(내용))
    except zipfile.BadZipFile:
        raise SkillError("zip 파일을 읽지 못했습니다.") from None
    이름들 = [n for n in z.namelist() if not n.endswith("/") and "__MACOSX" not in n
            and "__pycache__" not in n and not Path(n).name.startswith(".")]
    skill = sorted((n for n in 이름들 if Path(n).name.upper() == "SKILL.MD"), key=lambda n: n.count("/"))
    if not skill:
        raise SkillError("zip 안에 SKILL.md 가 없습니다.")
    뿌리 = str(Path(skill[0]).parent)
    뿌리 = "" if 뿌리 == "." else 뿌리 + "/"
    정보 = SKILL_읽기(z.read(skill[0]).decode("utf-8", "replace"))
    파일, 스크립트, 빠짐, 합 = {}, [], [], 0
    for n in 이름들:
        if n == skill[0] or not n.startswith(뿌리):
            continue
        상대 = n[len(뿌리):]
        if ".." in Path(상대).parts:
            continue
        끝 = Path(n).suffix.lower()
        if 끝 not in _글파일 + _스크립트 + _이진파일:
            빠짐.append(상대)
            continue
        글 = z.read(n)
        if len(글) > _파일한도 or 합 + len(글) > _전체한도:
            빠짐.append(상대)
            continue
        합 += len(글)
        if 끝 in _이진파일:
            파일[상대] = 이진표 + base64.b64encode(글).decode()
        else:
            파일[상대] = 글.decode("utf-8", "replace")
        if 끝 in _스크립트:
            스크립트.append(상대)
    return {**정보, "파일": 파일, "스크립트": 스크립트, "빠짐": 빠짐}


def 스킬파일_정리(경로: str, 값) -> tuple[str, str]:
    """에이전트가 보낸 스킬 파일 하나를 검사해 (경로, 저장값) 으로. 값은 글 또는 {"base64": …}. 틀리면 SkillError."""
    import base64
    import binascii
    경로 = str(경로 or "").replace("\\", "/").strip()
    while 경로.startswith("./"):
        경로 = 경로[2:]
    parts = Path(경로).parts
    if (not 경로 or 경로.startswith("/") or re.match(r"^[A-Za-z]:", 경로) or ".." in parts
            or any(x.startswith(".") or x == "__pycache__" for x in parts)):
        raise SkillError(f"스킬 폴더 안의 상대 경로만 됩니다: {경로!r}")
    끝 = Path(경로).suffix.lower()
    if 끝 not in _글파일 + _스크립트 + _이진파일:
        raise SkillError(f"넣을 수 없는 파일 형식입니다: {경로} (글 · 스크립트 · 서식 파일만)")
    if isinstance(값, dict):
        try:
            내용 = base64.b64decode(str(값.get("base64") or ""), validate=True)
        except (binascii.Error, ValueError):
            raise SkillError(f"base64 가 틀렸습니다: {경로}") from None
        if len(내용) > _파일한도:
            raise SkillError(f"파일이 너무 큽니다 (3MB 까지): {경로}")
        if 끝 in _이진파일:
            return 경로, 이진표 + base64.b64encode(내용).decode()
        return 경로, 내용.decode("utf-8", "replace")
    if 끝 in _이진파일 and 끝 != ".svg":
        raise SkillError(f"{경로} 는 이진 파일이라 {{\"base64\": …}} 로 보내야 합니다.")
    글 = str(값 if 값 is not None else "")
    if len(글.encode("utf-8")) > _파일한도:
        raise SkillError(f"파일이 너무 큽니다 (3MB 까지): {경로}")
    return 경로, 글


def 스킬크기(파일: dict) -> int:
    return sum(len(v) for v in 파일.values())


#: 스킬 파일 전체 크기 상한 (글자 수 — 이진은 base64 로)
스킬전체한도 = _전체한도 * 4 // 3


def 파일종류(경로: str, 값: str) -> str:
    """스킬 파일 하나가 «참고» · «스크립트» · «이진» 중 무엇인가."""
    if str(값).startswith(이진표):
        return "이진"
    return "스크립트" if Path(경로).suffix.lower() in _스크립트 else "참고"


def 주기확인(주기: dict) -> dict:
    """예약 주기를 확인해 정리한다. 틀리면 ValueError.

        {"종류": "매일" | "평일", "시각": "09:00"}
        {"종류": "매주", "요일": [0..6] (월=0), "시각": "09:00"}
        {"종류": "간격", "시간": 1..168}
    """
    if not isinstance(주기, dict) or 주기.get("종류") not in 주기종류:
        raise ValueError(f"주기 종류는 {'/'.join(주기종류)} 중 하나입니다.")
    종류 = 주기["종류"]
    if 종류 == "간격":
        try:
            시간 = int(주기.get("시간"))
        except (TypeError, ValueError):
            raise ValueError("간격 예약은 «시간»(1~168)을 주세요.") from None
        if not 1 <= 시간 <= 168:
            raise ValueError("간격은 1~168 시간입니다.")
        return {"종류": 종류, "시간": 시간}
    시각 = str(주기.get("시각") or "")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", 시각):
        raise ValueError("시각은 HH:MM (예: 09:00) 입니다.")
    if 종류 == "매주":
        요일 = sorted({int(x) for x in (주기.get("요일") or []) if str(x).isdigit() and 0 <= int(x) <= 6})
        if not 요일:
            raise ValueError("매주 예약은 요일(월=0 … 일=6)을 하나 이상 주세요.")
        return {"종류": 종류, "요일": 요일, "시각": 시각}
    return {"종류": 종류, "시각": 시각}


def _스킬(r) -> dict:
    d = dict(r)
    d["파일"] = json.loads(d.pop("파일_json") or "{}")
    d["켜짐"] = bool(d["켜짐"])
    return d


def _예약(r) -> dict:
    d = dict(r)
    d["주기"] = json.loads(d.pop("주기_json") or "{}")
    d["켜짐"] = bool(d["켜짐"])
    d["고치기"] = bool(d.get("고치기", 1))
    return d


class AssistantStore:
    def __init__(self, db_path: str | Path) -> None:
        self.path = Path(db_path)
        secure_dir(self.path.parent)
        self._conn = Db(self.path)
        self._conn.executescript(_SCHEMA)
        # 예전 DB 에 없던 열 (예약 실행 중 시스템을 고쳐도 되나)
        열들 = {r[1] for r in self._conn.execute("PRAGMA table_info(schedules)")}
        if "고치기" not in 열들:
            self._conn.execute("ALTER TABLE schedules ADD COLUMN 고치기 INTEGER DEFAULT 1")
        self._conn.commit()
        for suffix in ("", "-wal", "-shm"):
            secure_file(Path(str(self.path) + suffix))

    # -- 스킬 ------------------------------------------------------------------------------
    def skills(self, 켜진것만: bool = False) -> list[dict]:
        rows = self._conn.execute("SELECT * FROM skills" + (" WHERE 켜짐=1" if 켜진것만 else "")
                                  + " ORDER BY 이름 COLLATE NOCASE")
        return [_스킬(r) for r in rows]

    def skill(self, 이름_또는_id) -> dict | None:
        r = self._conn.execute("SELECT * FROM skills WHERE id=? OR 이름=?",
                               (이름_또는_id if str(이름_또는_id).isdigit() else -1, str(이름_또는_id))).fetchone()
        return _스킬(r) if r else None

    @atomic
    def save_skill(self, 이름: str, 설명: str, 본문: str, *, 파일: dict | None = None, 출처: str = "",
                   누가: str = "", id: int | None = None, 켜짐: bool = True) -> dict:
        이름, 설명, 본문 = (이름 or "").strip(), (설명 or "").strip(), (본문 or "").strip()
        if not 이름 or len(이름) > 64:
            raise SkillError("스킬 이름은 1~64자입니다.")
        if not 본문:
            raise SkillError("스킬 본문이 비어 있습니다.")
        if not 설명:
            raise SkillError("한 줄 설명을 적어 주세요 — AI 가 이걸 보고 언제 쓸지 정합니다.")
        겹침 = self.skill(이름)
        if 겹침 and 겹침["id"] != id:
            raise SkillError(f"같은 이름의 스킬이 있습니다: {이름}")
        파일 = {str(k): str(v) for k, v in (파일 or {}).items()}
        if id:
            self._conn.execute("UPDATE skills SET 이름=?, 설명=?, 본문=?, 파일_json=?, 켜짐=?, 출처=?, 고친이=?, 고친때=?"
                               " WHERE id=?", (이름, 설명, 본문, json.dumps(파일, ensure_ascii=False), int(켜짐),
                                               출처, 누가, _지금(), id))
        else:
            self._conn.execute("INSERT INTO skills (이름, 설명, 본문, 파일_json, 켜짐, 출처, 고친이, 고친때)"
                               " VALUES (?,?,?,?,?,?,?,?)", (이름, 설명, 본문, json.dumps(파일, ensure_ascii=False),
                                                           int(켜짐), 출처, 누가, _지금()))
        self._conn.commit()
        return self.skill(이름)

    def set_skill_on(self, sid: int, 켜짐: bool, 누가: str = "") -> None:
        self._conn.execute("UPDATE skills SET 켜짐=?, 고친이=?, 고친때=? WHERE id=?", (int(켜짐), 누가, _지금(), sid))
        self._conn.commit()

    def delete_skill(self, sid: int) -> str:
        s = self.skill(sid)
        if not s:
            return ""
        self._conn.execute("DELETE FROM skills WHERE id=?", (sid,))
        self._conn.commit()
        return s["이름"]

    # -- 팀 메모 ---------------------------------------------------------------------------
    def memo(self) -> dict:
        r = self._conn.execute("SELECT * FROM memo WHERE 키='팀'").fetchone()
        return dict(r) if r else {"키": "팀", "글": "", "고친이": "", "고친때": ""}

    def set_memo(self, 글: str, 누가: str = "") -> str:
        전 = self.memo()["글"]
        self._conn.execute("INSERT INTO memo (키, 글, 고친이, 고친때) VALUES ('팀',?,?,?)"
                           " ON CONFLICT(키) DO UPDATE SET 글=excluded.글, 고친이=excluded.고친이,"
                           " 고친때=excluded.고친때", ((글 or "").strip()[:20000], 누가, _지금()))
        self._conn.commit()
        return 전

    # -- 대화 ------------------------------------------------------------------------------
    def conversations(self, 주인: str) -> list[dict]:
        return [dict(r) for r in self._conn.execute(
            "SELECT id, 제목, 예약_id, 읽음, 만든때, 고친때 FROM conversations WHERE 주인=?"
            " ORDER BY 고친때 DESC, id DESC", (주인,))]

    def conversation(self, 주인: str, cid: int) -> dict | None:
        r = self._conn.execute("SELECT * FROM conversations WHERE id=? AND 주인=?", (cid, 주인)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["메시지"] = json.loads(d.pop("메시지_json") or "[]")
        d["사건"] = json.loads(d.pop("사건_json") or "[]")
        return d

    @atomic
    def save_conversation(self, 주인: str, *, cid: int | None, 제목: str, 메시지: list, 사건: list,
                          예약_id: int | None = None, 읽음: bool = True) -> int:
        메 = json.dumps(메시지 or [], ensure_ascii=False)
        사 = json.dumps(사건 or [], ensure_ascii=False)
        if len(메) + len(사) > 대화크기한도:
            # 너무 길면 사건(화면 기록)부터 버린다 — 대화 내용은 남긴다
            사 = "[]"
            if len(메) > 대화크기한도:
                raise ValueError("대화가 너무 깁니다. 새 대화를 시작하세요.")
        제목 = (제목 or "").strip()[:120] or "새 대화"
        if cid:
            있음 = self._conn.execute("SELECT 1 FROM conversations WHERE id=? AND 주인=?", (cid, 주인)).fetchone()
            if not 있음:
                raise ValueError("없는 대화입니다.")
            self._conn.execute("UPDATE conversations SET 제목=?, 메시지_json=?, 사건_json=?, 읽음=?, 고친때=?"
                               " WHERE id=?", (제목, 메, 사, int(읽음), _지금(), cid))
        else:
            cur = self._conn.execute(
                "INSERT INTO conversations (주인, 제목, 메시지_json, 사건_json, 예약_id, 읽음, 만든때, 고친때)"
                " VALUES (?,?,?,?,?,?,?,?)", (주인, 제목, 메, 사, 예약_id, int(읽음), _지금(), _지금()))
            cid = cur.lastrowid
            넘침 = self._conn.execute("SELECT id FROM conversations WHERE 주인=? ORDER BY 고친때 DESC, id DESC"
                                    " LIMIT -1 OFFSET ?", (주인, 대화한도)).fetchall()
            for r in 넘침:
                self._conn.execute("DELETE FROM conversations WHERE id=?", (r["id"],))
        self._conn.commit()
        return cid

    def mark_read(self, 주인: str, cid: int) -> None:
        self._conn.execute("UPDATE conversations SET 읽음=1 WHERE id=? AND 주인=?", (cid, 주인))
        self._conn.commit()

    def delete_conversation(self, 주인: str, cid: int) -> bool:
        n = self._conn.execute("SELECT 1 FROM conversations WHERE id=? AND 주인=?", (cid, 주인)).fetchone()
        self._conn.execute("DELETE FROM conversations WHERE id=? AND 주인=?", (cid, 주인))
        self._conn.commit()
        return bool(n)

    # -- 예약 ------------------------------------------------------------------------------
    def schedules(self, 주인: str) -> list[dict]:
        return [_예약(r) for r in self._conn.execute(
            "SELECT * FROM schedules WHERE 주인=? ORDER BY id", (주인,))]

    def schedule(self, 주인: str, sid: int) -> dict | None:
        r = self._conn.execute("SELECT * FROM schedules WHERE id=? AND 주인=?", (sid, 주인)).fetchone()
        return _예약(r) if r else None

    def save_schedule(self, 주인: str, *, sid: int | None, 이름: str, 할일: str, 주기: dict,
                      켜짐: bool = True, 고치기: bool = True) -> dict:
        이름, 할일 = (이름 or "").strip()[:80], (할일 or "").strip()[:4000]
        if not 이름 or not 할일:
            raise ValueError("예약 이름과 할 일을 적어 주세요.")
        주기 = 주기확인(주기)
        if sid:
            if not self.schedule(주인, sid):
                raise ValueError("없는 예약입니다.")
            self._conn.execute("UPDATE schedules SET 이름=?, 할일=?, 주기_json=?, 켜짐=?, 고치기=? WHERE id=?",
                               (이름, 할일, json.dumps(주기, ensure_ascii=False), int(켜짐), int(고치기), sid))
        else:
            sid = self._conn.execute(
                "INSERT INTO schedules (주인, 이름, 할일, 주기_json, 켜짐, 만든때, 고치기) VALUES (?,?,?,?,?,?,?)",
                (주인, 이름, 할일, json.dumps(주기, ensure_ascii=False), int(켜짐), _지금(), int(고치기))).lastrowid
        self._conn.commit()
        return self.schedule(주인, sid)

    def mark_schedule_run(self, 주인: str, sid: int, 때: str) -> None:
        self._conn.execute("UPDATE schedules SET 마지막실행=? WHERE id=? AND 주인=?", (때, sid, 주인))
        self._conn.commit()

    def delete_schedule(self, 주인: str, sid: int) -> bool:
        n = self._conn.execute("SELECT 1 FROM schedules WHERE id=? AND 주인=?", (sid, 주인)).fetchone()
        self._conn.execute("DELETE FROM schedules WHERE id=? AND 주인=?", (sid, 주인))
        self._conn.commit()
        return bool(n)

    def close(self) -> None:
        self._conn.close()
