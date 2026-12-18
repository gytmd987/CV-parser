"""팀 스킬에 딸린 파이썬 스크립트를 이 PC 에서 실행한다 (skill_run 도구).

    1. 시스템에서 스킬 폴더 전체를 받는다 (skill_bundle — 스크립트 · 참고 문서 · 서식 파일)
    2. 임시 폴더에 스킬 폴더 그대로 풀고, 모델이 준 입력 파일을 쓴다
    3. 그 폴더에서 `python <스크립트> <args…>` 를 돌린다 (시간 제한)
    4. 새로 생기거나 바뀐 파일은 ~/.cvagent/outputs/<때>_<스킬>/ 로 옮기고, 출력과 함께 돌려준다

스크립트는 관리자가 «AI 스킬» 화면에 올린 것만 실행한다 (서버는 실행하지 않는다). 실행 전에 사용자 확인을
받는 것은 에이전트 쪽 (_확인받기) 이 한다. 스크립트에는 이 앱의 비밀값(CVAGENT_* 환경변수 — 시스템 토큰 ·
LLM 키)을 넘기지 않는다.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

#: 실행하는 스크립트 종류
실행되는끝 = (".py",)
#: 돌려줄 표준출력 · 표준오류 · 결과 파일 글의 상한
_출력한도, _오류한도, _파일글한도, _파일글전체 = 12000, 4000, 6000, 16000
_입력한도 = 2_000_000
_글끝 = {".txt", ".md", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".xml", ".html", ".htm", ".log",
        ".ini", ".cfg", ".toml", ".py", ".sql", ".tex", ".bib"}


class SkillRunError(ValueError):
    pass


def _안전경로(뿌리: Path, 상대: str) -> Path:
    """스킬 폴더 안의 경로만 (절대 경로 · .. · 드라이브 문자 거절)."""
    상대 = str(상대 or "").replace("\\", "/").strip()
    p = PurePosixPath(상대)
    if not 상대 or p.is_absolute() or ".." in p.parts or re.match(r"^[A-Za-z]:", 상대):
        raise SkillRunError(f"스킬 폴더 밖의 경로는 쓸 수 없습니다: {상대!r}")
    return 뿌리.joinpath(*p.parts)


def _스냅샷(뿌리: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(뿌리)).replace("\\", "/"): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in 뿌리.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


def 환경() -> dict[str, str]:
    """스크립트에 줄 환경변수 — 이 앱의 설정 · 비밀값은 뺀다."""
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith("CVAGENT_") and k.upper() not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")}
    env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    return env


def _자르기(글: str, 한도: int) -> str:
    return 글 if len(글) <= 한도 else 글[:한도] + f"\n…(잘림 — 전체 {len(글):,}자)"


def 실행(묶음: dict, 스크립트: str, args: list | None = None, stdin: str | None = None,
        files: dict | None = None, *, 출력폴더: Path, python: str = "", 제한시간: float = 120.0) -> dict:
    """스킬 묶음(skill_bundle 결과)의 스크립트 하나를 실행한다. → {code, stdout, stderr, 결과파일: [...], 폴더}"""
    파일들 = 묶음.get("파일") or {}
    스크립트 = str(스크립트 or "").replace("\\", "/").strip().lstrip("./") if 스크립트 else ""
    if 스크립트 not in 파일들:
        후보 = [n for n in 파일들 if n.lower().endswith(실행되는끝)]
        raise SkillRunError(f"스킬에 «{스크립트}» 가 없습니다. 실행할 수 있는 것: {', '.join(sorted(후보)) or '없음'}")
    if not 스크립트.lower().endswith(실행되는끝):
        raise SkillRunError(f"{', '.join(실행되는끝)} 스크립트만 실행합니다: {스크립트}")
    args = [str(a) for a in (args or [])]
    if len(args) > 50 or sum(len(a) for a in args) > 20000:
        raise SkillRunError("args 가 너무 많거나 깁니다 — 긴 자료는 files 로 넘기세요.")
    files = files or {}
    if not isinstance(files, dict) or sum(len(str(v)) for v in files.values()) > _입력한도:
        raise SkillRunError("files 는 {경로: 글} 이고, 합쳐 2MB 까지입니다.")

    임시 = Path(tempfile.mkdtemp(prefix="cvskill_"))
    뿌리 = 임시 / "skill"
    try:
        뿌리.mkdir()
        for 경로, 값 in 파일들.items():
            p = _안전경로(뿌리, 경로)
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(값, dict):
                p.write_bytes(base64.b64decode(값.get("base64") or ""))
            else:
                p.write_text(str(값), encoding="utf-8", newline="")
        for 경로, 값 in files.items():
            p = _안전경로(뿌리, 경로)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(str(값), encoding="utf-8")
        전 = _스냅샷(뿌리)
        시작 = time.monotonic()
        try:
            r = subprocess.run([python or sys.executable, str(_안전경로(뿌리, 스크립트)), *args], cwd=뿌리,
                               input=stdin if stdin is not None else "", capture_output=True, text=True,
                               encoding="utf-8", errors="replace", env=환경(), timeout=제한시간)
            code, out, err = r.returncode, r.stdout or "", r.stderr or ""
        except subprocess.TimeoutExpired as exc:
            def _글(b):
                return b.decode("utf-8", "replace") if isinstance(b, bytes) else (b or "")
            code, out = None, _글(exc.stdout)
            err = _글(exc.stderr) + f"\n(시간 제한 {제한시간:.0f}초를 넘어 멈췄습니다)"
        except FileNotFoundError as exc:
            raise SkillRunError(f"파이썬을 찾지 못했습니다 ({exc}). 설정 CVAGENT_SKILL_PYTHON 을 확인하세요.") from None
        걸린 = time.monotonic() - 시작
        후 = _스냅샷(뿌리)
        바뀐 = sorted(n for n, v in 후.items() if 전.get(n) != v and n not in files)

        결과파일, 폴더 = [], None
        if 바뀐:
            이름 = re.sub(r"[^\w.-]+", "_", str(묶음.get("이름") or "skill"))[:40]
            폴더 = Path(출력폴더) / f"{time.strftime('%Y%m%d-%H%M%S')}_{이름}"
            n = 1
            while 폴더.exists():
                n += 1
                폴더 = Path(출력폴더) / f"{time.strftime('%Y%m%d-%H%M%S')}_{이름}_{n}"
            남은 = _파일글전체
            for 상대 in 바뀐:
                원본 = _안전경로(뿌리, 상대)
                대상 = 폴더.joinpath(*PurePosixPath(상대).parts)
                대상.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(원본, 대상)
                항목 = {"경로": 상대, "저장": str(대상), "크기": 대상.stat().st_size}
                if 원본.suffix.lower() in _글끝 and 남은 > 0:
                    글 = 원본.read_text(encoding="utf-8", errors="replace")
                    항목["내용"] = _자르기(글, min(_파일글한도, 남은))
                    남은 -= len(항목["내용"])
                결과파일.append(항목)
        return {"스킬": 묶음.get("이름"), "스크립트": 스크립트, "code": code, "초": round(걸린, 1),
                "stdout": _자르기(out, _출력한도), "stderr": _자르기(err, _오류한도),
                "결과파일": 결과파일, "폴더": str(폴더) if 폴더 else ""}
    finally:
        shutil.rmtree(임시, ignore_errors=True)


def 글로(r: dict) -> str:
    """모델에게 줄 결과 글."""
    줄 = [f"[{r['스킬']} · {r['스크립트']}] 종료 코드 {r['code'] if r['code'] is not None else '없음(시간 초과)'}"
         f" · {r['초']}초"]
    if r["stdout"].strip():
        줄.append("[표준출력]\n" + r["stdout"].rstrip())
    if r["stderr"].strip():
        줄.append("[표준오류]\n" + r["stderr"].rstrip())
    if r["결과파일"]:
        줄.append(f"[만든 파일 — 사용자 PC 의 {r['폴더']} 에 저장]")
        for f in r["결과파일"]:
            줄.append(f"- {f['경로']} ({f['크기']:,}바이트) → {f['저장']}")
            if "내용" in f:
                줄.append(f["내용"].rstrip())
    if not (r["stdout"].strip() or r["stderr"].strip() or r["결과파일"]):
        줄.append("(출력 없음)")
    return "\n".join(줄)
