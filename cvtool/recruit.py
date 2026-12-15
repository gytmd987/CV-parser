"""채용 현황 — 단계별 진행 상태 · 부서/과제 배정 · 채용 비고.

지원자 DB 는 하나만 쓴다. 여기에는 채용 진행에 관한 것만 담고,
지원자 정보 자체는 candidates 쪽에 그대로 둔다.

단계는 순서가 고정돼 있고, 각 단계마다 상태를 고른다.
    서류 검토 -> 전화 면접 -> 기술 면접 -> HR 면접
    각 단계: 진행중 / 합격 / 불합격 / 보류 (빈칸 = 아직 시작 안 함)

정렬 기본값은 **불합격자를 맨 아래로** 내린다. 현재 보고 있어야 할 사람이
위로 오는 게 실무에 맞기 때문이다.

**채용 건은 입사 목표 연도별로 따로다.** (지원자, 연도) 하나가 채용 건 하나다.
같은 사람이 2026 년에 떨어지고 2027 년에 다시 진행하면 건이 둘이고, 지난 건의
단계 기록은 그대로 남는다. 연도를 안 주고 부르면 그 사람의 **대표 건** —
채용 중인 건 가운데 가장 늦은 연도 (없으면 가장 늦은 연도) — 을 본다.
그래서 전체 명단 · 메일 · 할 일처럼 «이 사람 지금 어디까지 왔나» 만 보는 곳은
예전처럼 부르면 된다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .dbconn import Db, atomic
from .fsutil import secure_dir, secure_file
from .timeutil import now_kst

#: 채용 단계 (순서 고정)
STAGES = ("서류 검토", "전화 면접", "기술 면접", "HR 면접")

#: 각 단계에서 고를 수 있는 상태. 빈 문자열은 '아직 시작 안 함'
#: 처음 값일 뿐이고, 관리자가 `표 항목` 화면에서 바꿀 수 있다.
STATUSES = ("", "진행중", "합격", "불합격", "보류")

#: **바꿀 수 없는 상태.** 최종상태·탈락 판정·정렬이 이 값에 걸려 있다.
#: 빈칸은 '아직 시작 안 함', 합격/불합격은 다음 단계로 갈지 끝났는지를 정한다.
FIXED_STATUSES = ("", "합격", "불합격")

#: 채용 현황 표에만 있는 열 (지원자 DB 열과 합쳐서 보여준다)
#: 채용을 시작한 사람인가. 전체 명단 표 맨 앞에 뱃지로 나오던 것인데, 열로
#: 두지 않으면 **표 항목 탭에서 이름을 바꾸거나 숨길 수가 없다** (화면에는
#: 보이는데 관리 목록에는 없는 열이 된다).
STARTED_COLUMN = "채용"

#: 채용 건의 입사 목표 연도 (채용 현황을 연도별로 나누는 기준)
YEAR_COLUMN = "입사_목표연도"

RECRUIT_COLUMNS = (STARTED_COLUMN, YEAR_COLUMN, "부서", "과제", *STAGES, "최종상태", "채용_비고")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS recruit (
    지원자_ID    TEXT NOT NULL,
    연도         INTEGER NOT NULL,  -- 입사 목표 연도
    부서_id      INTEGER,
    project_id  INTEGER,
    비고         TEXT DEFAULT '',   -- 밖에서는 '채용_비고'. 지원자 쪽 '비고' 와 다르다
    갱신일시      TEXT DEFAULT '',
    갱신자        TEXT DEFAULT '',
    채용시작일시   TEXT DEFAULT '',  -- 비면 채용 현황에서 내린 건
    PRIMARY KEY (지원자_ID, 연도)
);
CREATE TABLE IF NOT EXISTS stages (
    지원자_ID    TEXT NOT NULL,
    연도         INTEGER NOT NULL,
    단계         TEXT NOT NULL,
    상태         TEXT DEFAULT '',
    갱신일시      TEXT DEFAULT '',
    갱신자        TEXT DEFAULT '',
    PRIMARY KEY (지원자_ID, 연도, 단계)
);
CREATE TABLE IF NOT EXISTS view_columns (
    열이름       TEXT PRIMARY KEY,
    순서         INTEGER DEFAULT 99,
    표시         INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS stage_statuses (
    순서         INTEGER PRIMARY KEY,
    상태         TEXT NOT NULL
);
"""


@dataclass
class Progress:
    지원자_ID: str
    #: 입사 목표 연도. 아직 채용 건이 없으면 None
    연도: int | None = None
    부서_id: int | None = None
    project_id: int | None = None
    #: 이번 채용에 대한 메모. 지원자 자체에 대한 메모는 지원자 DB 의 `비고` 다.
    #: (SQLite 열 이름은 `비고` 그대로다 — 밖으로 드러나는 이름만 바꿨다.)
    채용_비고: str = ""
    갱신일시: str = ""
    갱신자: str = ""
    채용시작일시: str = ""
    단계상태: dict[str, str] = field(default_factory=dict)

    @property
    def 시작함(self) -> bool:
        """채용 절차를 시작한 사람인가. 아니면 전체 명단에만 있다."""
        return bool(self.채용시작일시)

    @property
    def 최종상태(self) -> str:
        """지금 이 사람이 어디까지 왔는지 한 줄로.

        한 단계라도 불합격이면 그 시점에서 끝난 것으로 본다.
        """
        for 단계 in STAGES:
            상태 = self.단계상태.get(단계, "")
            if 상태 == "불합격":
                return f"{단계} 불합격"
        진행 = [s for s in STAGES if self.단계상태.get(s)]
        if not 진행:
            return "미시작"
        마지막 = 진행[-1]
        상태 = self.단계상태[마지막]
        if 마지막 == STAGES[-1] and 상태 == "합격":
            return "최종 합격"
        return f"{마지막} {상태}"

    @property
    def 끝남(self) -> bool:
        """결론이 난 건인가 (어느 단계든 불합격, 또는 최종 합격)."""
        return self.탈락 or self.최종상태 == "최종 합격"

    @property
    def 탈락(self) -> bool:
        return any(self.단계상태.get(s) == "불합격" for s in STAGES)

    def 정렬키(self) -> tuple:
        """불합격은 맨 아래, 그 다음은 진행이 많이 된 순서."""
        진행수 = sum(1 for s in STAGES if self.단계상태.get(s))
        보류 = any(self.단계상태.get(s) == "보류" for s in STAGES)
        return (1 if self.탈락 else 0, 1 if 보류 else 0, -진행수)


def _건(row) -> Progress:
    return Progress(
        지원자_ID=row["지원자_ID"],
        연도=row["연도"],
        부서_id=row["부서_id"],
        project_id=row["project_id"],
        채용_비고=row["비고"] or "",
        갱신일시=row["갱신일시"] or "",
        갱신자=row["갱신자"] or "",
        채용시작일시=row["채용시작일시"] or "",
    )


def 올해() -> int:
    return now_kst().year


def _연도(값) -> int:
    """연도 값을 숫자로. 이상하면 ValueError."""
    try:
        y = int(str(값).strip())
    except (TypeError, ValueError):
        raise ValueError(f"연도가 이상합니다: {값}") from None
    if not 2000 <= y <= 2100:
        raise ValueError(f"연도가 이상합니다: {값}")
    return y


class RecruitStore:
    def __init__(self, db_path: str | Path) -> None:
        self.path = Path(db_path)
        secure_dir(self.path.parent)
        self._conn = Db(self.path)
        self._conn.executescript(_SCHEMA)
        self._migrate()
        self._연도로_나누기()
        self._rename_note_column()
        self._conn.commit()
        for suffix in ("", "-wal", "-shm"):
            secure_file(Path(str(self.path) + suffix))

    #: 한 번만 도는 이관 표시 (`PRAGMA user_version`).
    #: 1 = 표에 보일 열 설정의 `비고` 를 `채용_비고` 로 옮겼다.
    SCHEMA_VERSION = 1

    @atomic
    def _rename_note_column(self) -> None:
        """채용 현황 표에 보일 열 설정에서 `비고` → `채용_비고`.

        지원자 쪽에 `비고` 가 새로 생기면서 이름이 겹쳤다. 이관 시점에 `비고`
        라는 이름을 쓰는 것은 채용 쪽 하나뿐이라 이 바꿔치기는 맞다.
        **딱 한 번만** 돈다 — 두 번 돌면 그 사이에 사람이 채용 현황 표에 올린
        지원자 `비고` 열까지 끌어간다.
        """
        판 = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if 판 >= self.SCHEMA_VERSION:
            return
        있는것 = {r["열이름"] for r in
                self._conn.execute("SELECT 열이름 FROM view_columns")}
        if "비고" in 있는것 and "채용_비고" not in 있는것:
            self._conn.execute(
                "UPDATE view_columns SET 열이름='채용_비고' WHERE 열이름='비고'")
        self._conn.execute(f"PRAGMA user_version = {self.SCHEMA_VERSION}")

    @atomic
    def _migrate(self) -> None:
        """예전 DB 에 없던 열을 붙인다.

        채용시작일시가 없던 시절에는 전체 명단에 있는 사람이 모두 채용 현황에
        나왔다. 그때 이미 손댄 사람(부서·과제 배정, 채용 비고, 단계 상태)은 채용을
        시작한 것으로 봐야 화면에서 갑자기 사라지지 않는다.
        """
        있는열 = {r["name"] for r in self._conn.execute("PRAGMA table_info(recruit)")}
        if "채용시작일시" in 있는열:
            return
        self._conn.execute("ALTER TABLE recruit ADD COLUMN 채용시작일시 TEXT DEFAULT ''")
        지금 = now_kst().strftime("%Y-%m-%d %H:%M:%S")
        # 단계 상태만 있고 recruit 줄이 없는 사람도 있다 (줄은 손댈 때 생긴다).
        self._conn.execute(
            "INSERT OR IGNORE INTO recruit (지원자_ID) SELECT DISTINCT 지원자_ID"
            " FROM stages WHERE 상태 != ''"
        )
        self._conn.execute(
            "UPDATE recruit SET 채용시작일시=? WHERE 부서_id IS NOT NULL"
            " OR project_id IS NOT NULL OR 비고 != ''"
            " OR 지원자_ID IN (SELECT 지원자_ID FROM stages WHERE 상태 != '')",
            (지금,),
        )

    @atomic
    def _연도로_나누기(self) -> None:
        """사람마다 하나였던 채용 기록을 (사람, 입사 목표 연도) 건으로 옮긴다.

        예전 기록의 연도는 **채용을 시작한 해**로 넣는다 (없으면 마지막으로
        고친 해, 그것도 없으면 올해). 내년 입사가 목표인 사람은 채용 현황에서
        연도만 바꾸면 된다 — 단계 기록은 그대로 따라간다.
        """
        있는열 = {r["name"] for r in self._conn.execute("PRAGMA table_info(recruit)")}
        if "연도" in 있는열:
            return
        올 = 올해()
        self._conn.execute("ALTER TABLE recruit RENAME TO recruit_옛")
        self._conn.execute("ALTER TABLE stages RENAME TO stages_옛")
        self._conn.executescript(_SCHEMA)
        # 단계만 있고 recruit 줄이 없는 사람도 건으로 만든다
        self._conn.execute(
            "INSERT OR IGNORE INTO recruit_옛 (지원자_ID) SELECT DISTINCT 지원자_ID"
            " FROM stages_옛")
        해 = {}
        for r in self._conn.execute("SELECT * FROM recruit_옛"):
            y = 올
            for 때 in (r["채용시작일시"], r["갱신일시"]):
                if 때 and str(때)[:4].isdigit():
                    y = int(str(때)[:4])
                    break
            해[r["지원자_ID"]] = y
            self._conn.execute(
                "INSERT INTO recruit (지원자_ID, 연도, 부서_id, project_id, 비고,"
                " 갱신일시, 갱신자, 채용시작일시) VALUES (?,?,?,?,?,?,?,?)",
                (r["지원자_ID"], y, r["부서_id"], r["project_id"], r["비고"] or "",
                 r["갱신일시"] or "", r["갱신자"] or "", r["채용시작일시"] or ""))
        for r in self._conn.execute("SELECT * FROM stages_옛"):
            self._conn.execute(
                "INSERT OR REPLACE INTO stages (지원자_ID, 연도, 단계, 상태, 갱신일시, 갱신자)"
                " VALUES (?,?,?,?,?,?)",
                (r["지원자_ID"], 해.get(r["지원자_ID"], 올), r["단계"], r["상태"] or "",
                 r["갱신일시"] or "", r["갱신자"] or ""))
        self._conn.execute("DROP TABLE recruit_옛")
        self._conn.execute("DROP TABLE stages_옛")

    # -- 조회 -------------------------------------------------------------
    def _대표연도(self, 지원자_ID: str) -> int | None:
        """그 사람의 대표 건 연도 — 채용 중인 건 중 가장 늦은 해, 없으면 가장 늦은 해."""
        row = self._conn.execute(
            "SELECT 연도 FROM recruit WHERE 지원자_ID=?"
            " ORDER BY (채용시작일시 != '') DESC, 연도 DESC LIMIT 1", (지원자_ID,)
        ).fetchone()
        return row["연도"] if row else None

    def _쓸연도(self, 지원자_ID: str, 연도) -> int:
        """고칠 건의 연도. 안 주면 대표 건, 건이 없으면 올해."""
        if 연도 not in (None, ""):
            return _연도(연도)
        y = self._대표연도(지원자_ID)
        return 올해() if y is None else y

    def get(self, 지원자_ID: str, 연도: int | None = None) -> Progress:
        """한 사람의 채용 건. 연도를 안 주면 대표 건."""
        y = self._대표연도(지원자_ID) if 연도 in (None, "") else _연도(연도)
        if y is None:
            return Progress(지원자_ID=지원자_ID)
        row = self._conn.execute(
            "SELECT * FROM recruit WHERE 지원자_ID=? AND 연도=?", (지원자_ID, y)
        ).fetchone()
        p = _건(row) if row else Progress(지원자_ID=지원자_ID, 연도=y)
        for r in self._conn.execute(
            "SELECT 단계, 상태 FROM stages WHERE 지원자_ID=? AND 연도=?", (지원자_ID, y)
        ):
            p.단계상태[r["단계"]] = r["상태"] or ""
        return p

    def 건들(self, 지원자_ID: str) -> list[Progress]:
        """한 사람의 채용 건 전부 (연도 순)."""
        return [self.get(지원자_ID, r["연도"]) for r in self._conn.execute(
            "SELECT 연도 FROM recruit WHERE 지원자_ID=? ORDER BY 연도", (지원자_ID,))]

    def all(self, 연도: int | None = None) -> dict[str, Progress]:
        """{지원자_ID: 채용 건}. 연도를 주면 그 해 건만, 안 주면 사람마다 대표 건."""
        out: dict[str, Progress] = {}
        if 연도 not in (None, ""):
            y = _연도(연도)
            for row in self._conn.execute("SELECT * FROM recruit WHERE 연도=?", (y,)):
                out[row["지원자_ID"]] = _건(row)
        else:
            for row in self._conn.execute(
                "SELECT * FROM recruit ORDER BY 지원자_ID, (채용시작일시 != ''), 연도"
            ):
                out[row["지원자_ID"]] = _건(row)   # 뒤에 오는 것(대표)이 이긴다
        for r in self._conn.execute("SELECT 지원자_ID, 연도, 단계, 상태 FROM stages"):
            p = out.get(r["지원자_ID"])
            if p is not None and p.연도 == r["연도"]:
                p.단계상태[r["단계"]] = r["상태"] or ""
        return out

    def years(self) -> list[int]:
        """채용 건이 있는 연도 (채용 중인 건 기준, 오름차순)."""
        return [r["연도"] for r in self._conn.execute(
            "SELECT DISTINCT 연도 FROM recruit WHERE 채용시작일시 != '' ORDER BY 연도")]

    def last_moved(self, 연도: int | None = None) -> dict[str, str]:
        """{지원자_ID: 마지막으로 단계가 움직인 때}. 채용 시작도 움직임으로 친다.

        연도를 안 주면 사람마다 대표 건을 본다.

        `recruit.갱신일시` 는 비고만 고쳐도 바뀌므로 쓰지 않는다 — 메모를 적었다고
        그 사람이 앞으로 나아간 것은 아니다.
        """
        건연도 = {cid: p.연도 for cid, p in self.all(연도).items()}
        나온것: dict[str, str] = {}
        for r in self._conn.execute(
            "SELECT 지원자_ID, 연도, 채용시작일시 FROM recruit WHERE 채용시작일시 != ''"
        ):
            if 건연도.get(r["지원자_ID"]) == r["연도"]:
                나온것[r["지원자_ID"]] = r["채용시작일시"]
        for r in self._conn.execute(
            "SELECT 지원자_ID, 연도, MAX(갱신일시) m FROM stages WHERE 상태 != ''"
            " GROUP BY 지원자_ID, 연도"
        ):
            if (건연도.get(r["지원자_ID"]) == r["연도"] and r["m"]
                    and r["m"] > 나온것.get(r["지원자_ID"], "")):
                나온것[r["지원자_ID"]] = r["m"]
        return 나온것

    # -- 수정 -------------------------------------------------------------
    def _touch(self, 지원자_ID: str, 연도: int, 사용자: str) -> None:
        self._conn.execute(
            "INSERT INTO recruit (지원자_ID, 연도, 갱신일시, 갱신자) VALUES (?,?,?,?)"
            " ON CONFLICT(지원자_ID, 연도) DO UPDATE SET 갱신일시=excluded.갱신일시,"
            " 갱신자=excluded.갱신자",
            (지원자_ID, 연도, now_kst().strftime("%Y-%m-%d %H:%M:%S"), 사용자),
        )

    def start(self, 지원자_ID: str, 사용자: str, 연도: int | None = None) -> bool:
        """그 해(입사 목표 연도) 채용을 시작한다. 그 해 건이 이미 채용 중이면 False.

        전체 명단에 등록만 된 사람과 실제로 뽑고 있는 사람을 나눈다.
        채용 현황 표에는 **시작한 건만** 올라온다. 연도를 안 주면 올해.
        """
        y = 올해() if 연도 in (None, "") else _연도(연도)
        if self.get(지원자_ID, y).시작함:
            return False
        self._touch(지원자_ID, y, 사용자)
        self._conn.execute(
            "UPDATE recruit SET 채용시작일시=? WHERE 지원자_ID=? AND 연도=?",
            (now_kst().strftime("%Y-%m-%d %H:%M:%S"), 지원자_ID, y),
        )
        self._conn.commit()
        return True

    def stop(self, 지원자_ID: str, 사용자: str, 연도: int | None = None) -> bool:
        """채용 현황에서 내린다 (연도를 안 주면 대표 건). **진행 상황은 지우지
        않는다** — 다시 시작하면 그대로 이어진다. 사람 판단으로 지운 기록을
        시스템이 날리면 안 된다.
        """
        p = self.get(지원자_ID, 연도)
        if not p.시작함:
            return False
        self._touch(지원자_ID, p.연도, 사용자)
        self._conn.execute(
            "UPDATE recruit SET 채용시작일시='' WHERE 지원자_ID=? AND 연도=?",
            (지원자_ID, p.연도),
        )
        self._conn.commit()
        return True

    def started(self, 연도: int | None = None) -> set[str]:
        """채용 중인 지원자 ID. 연도를 주면 그 해 건이 채용 중인 사람만."""
        if 연도 not in (None, ""):
            return {r["지원자_ID"] for r in self._conn.execute(
                "SELECT 지원자_ID FROM recruit WHERE 채용시작일시 != '' AND 연도=?",
                (_연도(연도),))}
        return {
            r["지원자_ID"] for r in self._conn.execute(
                "SELECT DISTINCT 지원자_ID FROM recruit WHERE 채용시작일시 != ''"
            )
        }

    @atomic
    def move_year(self, 지원자_ID: str, 옛연도: int, 새연도: int, 사용자: str) -> bool:
        """채용 건의 입사 목표 연도를 바꾼다. 단계 · 배정 · 비고가 그대로 따라간다.

        새 연도에 이미 건이 있으면 ValueError (두 건을 합치지 않는다 — 어느 쪽
        기록이 맞는지는 사람이 정할 일이다).
        """
        옛연도, 새연도 = _연도(옛연도), _연도(새연도)
        if 옛연도 == 새연도:
            return False
        if self._conn.execute("SELECT 1 FROM recruit WHERE 지원자_ID=? AND 연도=?",
                              (지원자_ID, 새연도)).fetchone():
            raise ValueError(f"{지원자_ID}: {새연도}년 채용 건이 이미 있어 옮길 수 없습니다.")
        if not self._conn.execute("SELECT 1 FROM recruit WHERE 지원자_ID=? AND 연도=?",
                                  (지원자_ID, 옛연도)).fetchone():
            return False
        self._conn.execute("UPDATE recruit SET 연도=? WHERE 지원자_ID=? AND 연도=?",
                           (새연도, 지원자_ID, 옛연도))
        self._conn.execute("UPDATE stages SET 연도=? WHERE 지원자_ID=? AND 연도=?",
                           (새연도, 지원자_ID, 옛연도))
        self._touch(지원자_ID, 새연도, 사용자)
        return True

    def set_stage(self, 지원자_ID: str, 단계: str, 상태: str, 사용자: str,
                  연도: int | None = None) -> str:
        """단계 상태를 바꾸고 이전 상태를 돌려준다 (연도를 안 주면 대표 건)."""
        if 단계 not in STAGES:
            raise ValueError(f"없는 단계입니다: {단계}")
        고를수있는것 = self.statuses()
        if 상태 not in 고를수있는것:
            raise ValueError(
                f"상태는 {'/'.join(s or '(빈칸)' for s in 고를수있는것)} 중 하나여야 합니다"
            )
        y = self._쓸연도(지원자_ID, 연도)
        이전 = self.get(지원자_ID, y).단계상태.get(단계, "")
        self._conn.execute(
            "INSERT INTO stages (지원자_ID, 연도, 단계, 상태, 갱신일시, 갱신자)"
            " VALUES (?,?,?,?,?,?)"
            " ON CONFLICT(지원자_ID, 연도, 단계) DO UPDATE SET 상태=excluded.상태,"
            " 갱신일시=excluded.갱신일시, 갱신자=excluded.갱신자",
            (지원자_ID, y, 단계, 상태, now_kst().strftime("%Y-%m-%d %H:%M:%S"), 사용자),
        )
        self._touch(지원자_ID, y, 사용자)
        self._conn.commit()
        return 이전

    def set_assignment(
        self, 지원자_ID: str, 부서_id: int | None, project_id: int | None, 사용자: str,
        연도: int | None = None,
    ) -> tuple[int | None, int | None]:
        y = self._쓸연도(지원자_ID, 연도)
        before = self.get(지원자_ID, y)
        self._touch(지원자_ID, y, 사용자)
        self._conn.execute(
            "UPDATE recruit SET 부서_id=?, project_id=? WHERE 지원자_ID=? AND 연도=?",
            (부서_id, project_id, 지원자_ID, y),
        )
        self._conn.commit()
        return before.부서_id, before.project_id

    def set_note(self, 지원자_ID: str, 채용_비고: str, 사용자: str,
                 연도: int | None = None) -> str:
        y = self._쓸연도(지원자_ID, 연도)
        before = self.get(지원자_ID, y).채용_비고
        self._touch(지원자_ID, y, 사용자)
        self._conn.execute(
            "UPDATE recruit SET 비고=? WHERE 지원자_ID=? AND 연도=?",
            (채용_비고 or "", 지원자_ID, y)
        )
        self._conn.commit()
        return before

    def 쓰는건수(self, *, 부서_id: int | None = None, project_id: int | None = None) -> int:
        """그 부서 · 과제가 배정된 채용 건 수 (연도 상관없이). 지우기 전에 본다."""
        if 부서_id is not None:
            return self._conn.execute("SELECT COUNT(*) c FROM recruit WHERE 부서_id=?",
                                      (부서_id,)).fetchone()["c"]
        return self._conn.execute("SELECT COUNT(*) c FROM recruit WHERE project_id=?",
                                  (project_id,)).fetchone()["c"]

    @atomic
    def delete(self, 지원자_ID: str) -> None:
        self._conn.execute("DELETE FROM recruit WHERE 지원자_ID=?", (지원자_ID,))
        self._conn.execute("DELETE FROM stages WHERE 지원자_ID=?", (지원자_ID,))
        self._conn.commit()

    # -- 단계 상태 목록 (관리자) -------------------------------------------
    def statuses(self) -> list[str]:
        """각 단계에서 고를 수 있는 상태. 안 정했으면 기본값."""
        rows = self._conn.execute(
            "SELECT 상태 FROM stage_statuses ORDER BY 순서"
        ).fetchall()
        return [r["상태"] for r in rows] if rows else list(STATUSES)

    def 발송조건묶음(self) -> list[tuple[str, list[str]]]:
        """메일을 보내야 하는 때 — 단계별로 묶어서.

        따로 적어 두지 않고 :attr:`Progress.최종상태` 와 **같은 규칙으로 만들어
        낸다.** 목록을 손으로 적어 두면 단계나 상태 이름을 바꿨을 때 조용히
        어긋나서, 조건은 그대로인데 아무도 걸리지 않는 일이 생긴다.

        그래서 여기서 나오는 말은 채용 현황 표에 뜨는 말과 늘 같다 —
        `서류 검토 불합격` · `최종 합격` 처럼.
        """
        묶음: list[tuple[str, list[str]]] = [("시작", ["채용 시작"])]
        for 단계 in STAGES:
            것들 = []
            for 상태 in self.statuses():
                if not 상태:
                    continue
                if 상태 == "불합격":
                    말 = f"{단계} 불합격"
                elif 단계 == STAGES[-1] and 상태 == "합격":
                    말 = "최종 합격"
                else:
                    말 = f"{단계} {상태}"
                if 말 not in 것들:
                    것들.append(말)
            if 것들:
                묶음.append((단계, 것들))
        return 묶음

    def 발송조건들(self) -> list[str]:
        """메일을 보내야 하는 때로 고를 수 있는 상태 목록 (묶음을 편 것)."""
        return [c for _묶음, 것들 in self.발송조건묶음() for c in 것들]

    @atomic
    def set_statuses(self, 목록: list[str]) -> list[str]:
        """상태 목록을 바꾸고 이전 목록을 돌려준다.

        합격·불합격·빈칸은 뺄 수 없다. 최종상태와 탈락 판정이 이 값을 보고
        돌아가서, 이름이 바뀌면 이미 저장된 진행 상황이 통째로 뜻을 잃는다.
        쓰고 있는 상태도 뺄 수 없다 — 빼면 그 사람 진행 상황이 사라진다.
        """
        깨끗한 = [""]
        for 값 in 목록:
            값 = (값 or "").strip()
            if 값 and 값 not in 깨끗한:
                깨끗한.append(값)
        빠진고정 = [s for s in FIXED_STATUSES if s not in 깨끗한]
        if 빠진고정:
            raise ValueError(
                "다음 상태는 뺄 수 없습니다: "
                + ", ".join(s or "(빈칸)" for s in 빠진고정)
                + " — 최종상태·탈락 판정이 이 값에 걸려 있습니다."
            )
        쓰는중 = {
            r["상태"] for r in self._conn.execute(
                "SELECT DISTINCT 상태 FROM stages WHERE 상태 != ''"
            )
        }
        사라지는것 = sorted(쓰는중 - set(깨끗한))
        if 사라지는것:
            raise ValueError(
                "지금 쓰고 있는 상태라 뺄 수 없습니다: " + ", ".join(사라지는것)
                + " — 그 지원자들 상태를 먼저 바꾸세요."
            )
        이전 = self.statuses()
        self._conn.execute("DELETE FROM stage_statuses")
        for i, 상태 in enumerate(깨끗한):
            self._conn.execute(
                "INSERT INTO stage_statuses (순서, 상태) VALUES (?,?)", (i, 상태)
            )
        self._conn.commit()
        return 이전

    # -- 표시 열 구성 (관리자) ---------------------------------------------
    @atomic
    def set_columns(self, 열목록: list[str]) -> None:
        """채용 현황 표에 보일 열과 순서를 정한다."""
        self._conn.execute("DELETE FROM view_columns")
        for i, 이름 in enumerate(열목록):
            self._conn.execute(
                "INSERT OR REPLACE INTO view_columns (열이름, 순서, 표시) VALUES (?,?,1)",
                (이름, i),
            )
        self._conn.commit()

    def columns(self, 기본: list[str] | None = None) -> list[str]:
        rows = self._conn.execute(
            "SELECT 열이름 FROM view_columns WHERE 표시=1 ORDER BY 순서"
        ).fetchall()
        if rows:
            return [r["열이름"] for r in rows]
        return list(기본 or ["한글_이름", "현재_신분", "박사_학교", *RECRUIT_COLUMNS])

    def close(self) -> None:
        self._conn.close()
