"""뒤에서 도는 CV 분석 대기열과 과제 매칭 실행.
"""

from __future__ import annotations

import os

import queue
import threading
import traceback
from pathlib import Path

from .. import links, projects as projectsmod, review
from ..config import settings
from ..dedup import find_duplicates, fingerprint
from ..extract import extract_cv_from_text
from ..ingestion.parsers import extract_text
from ..matching import candidate_profile, match as match_projects, 점수등급
from ..names import observe_record
from ..timeutil import now_kst

from .state import audit, DATA_DIR, registry, store


_projects_cache: dict = {"mtime": None, "path": None, "목록": [], "오류": ""}


def 다듬은파일() -> Path:
    """필요한 과제·필드만 남겨 저장하는 파일의 위치."""
    if settings.projects_curated:
        return Path(projectsmod.resolve_path(settings.projects_curated))
    return DATA_DIR / "과제_선별.json"


def 가져온과제파일() -> Path:
    """엑셀로 과제를 추가 · 갱신하면 생기는 과제 원본. 생긴 뒤로는 이것이 원본이다."""
    return DATA_DIR / "과제_원본.json"


def 원본과제경로() -> str:
    """과제 원본 경로. 엑셀로 가져온 적이 있으면 그 파일, 아니면 .env 의 CVTOOL_PROJECTS_JSON."""
    가져온 = 가져온과제파일()
    if 가져온.is_file():
        return str(가져온)
    return settings.projects_json


def 쓰는과제파일() -> tuple[str, bool]:
    """(실제로 매칭에 쓰는 경로, 다듬은 파일인지).

    다듬은 파일이 있으면 그것을 쓴다. 원본에는 매칭에 쓸모없는 항목이 많다.
    """
    다듬 = 다듬은파일()
    if 다듬.is_file() and os.access(다듬, os.R_OK):
        return str(다듬), True
    return 원본과제경로(), False


def 과제목록(다시: bool = False) -> tuple[list, str]:
    """(과제 목록, 오류 메시지). 파일이 바뀌면 자동으로 다시 읽는다."""
    경로, _다듬음 = 쓰는과제파일()
    if not 경로:
        return [], ""
    풀린것 = projectsmod.resolve_path(경로)
    mtime = 풀린것.stat().st_mtime if 풀린것 and 풀린것.is_file() else None
    if (다시 or _projects_cache["path"] != str(풀린것)
            or _projects_cache["mtime"] != mtime):
        try:
            _projects_cache["목록"] = projectsmod.load(경로)
            _projects_cache["오류"] = ""
        except projectsmod.ProjectsError as exc:
            _projects_cache["목록"] = []
            _projects_cache["오류"] = str(exc)
        _projects_cache["path"] = str(풀린것)
        _projects_cache["mtime"] = mtime
    return _projects_cache["목록"], _projects_cache["오류"]


#: 사내 코워크(에이전트) 모드일 때 시스템이 LLM 일을 하려 하면 보여 줄 말
에이전트모드말 = ("지금은 «사내 코워크» 가 AI 분석을 하는 모드라 시스템이 LLM 을 부르지 않습니다. "
              "코워크에게 «매칭 대기 처리해줘» 라고 시키세요 (시스템 설정에서 바꿀 수 있습니다).")


def 에이전트모드() -> bool:
    return settings.llm_mode == "agent"


def 매칭실행(rec, *, 사용자: str = "") -> tuple[int, str]:
    """지원자 한 명을 과제와 맞춰 보고 저장한다. (매칭 수, 오류 메시지)"""
    if 에이전트모드():
        return 0, 에이전트모드말
    목록, 오류 = 과제목록()
    if 오류:
        return 0, 오류
    if not 목록:
        return 0, ""
    profile = candidate_profile(rec, registry)
    try:
        결과 = match_projects(profile, 목록, batch=settings.match_batch,
                            embed_client=_embed_client())
    except Exception as exc:  # noqa: BLE001 - 매칭이 실패해도 지원자는 남아야 한다
        return 0, f"{type(exc).__name__}: {exc}"
    store.save_matches(rec.지원자_ID, 결과)
    if 사용자 and 결과:
        audit.record(사용자, "지원자", rec.지원자_ID, 항목="과제 매칭",
                     새값=f"{결과[0].과제명} ({결과[0].등급})")
    return len(결과), ""


def _embed_client():
    """임베딩은 있으면 쓰고 없으면 만다 (후보 좁히기에만 쓴다)."""
    try:
        from ..clients.embedding import EmbeddingClient

        return EmbeddingClient()
    except Exception:  # noqa: BLE001
        return None

_jobs: "queue.Queue[tuple[str, str, str | None]]" = queue.Queue()
#: 대기열 메모가 이것이면 **비어 있는 새 항목만** 채운다 (레코드를 갈아 끼우지 않는다).
채우기메모 = "빈 항목 채우기"

#: 채우기로 채우는 항목. CV 분석에 나중에 들어온 것들이라 예전 지원자는 비어 있다.
채울항목 = ("보유기술", "수상")

_status_lock = threading.Lock()
_status: dict[str, dict] = {}  # filename -> {state, message}


# ---------------------------------------------------------------------------
# 백그라운드 추출 워커
# ---------------------------------------------------------------------------
def _set_status(name: str, state: str, message: str = "", cid: str = "") -> None:
    """처리 현황 한 줄. cid 를 실어 둬야 거기서 바로 상세로 갈 수 있다."""
    with _status_lock:
        옛 = _status.get(name) or {}
        _status[name] = {
            "state": state, "message": message,
            "cid": cid or 옛.get("cid", ""),
            "시각": now_kst().strftime("%H:%M:%S"),
        }


#: 메모리 대기열에 들어 있는 지원자 (모드를 오갈 때 두 번 넣지 않게)
_줄선것: set[str] = set()
#: 사내 코워크 모드에서 분석을 기다리는 상태 이름
코워크대기 = "코워크 대기"


def _줄세우기(filename: str, 지원자_ID: str, 저장_파일명: str, 메모: str) -> None:
    if 에이전트모드():
        _set_status(filename, 코워크대기, "사내 코워크에게 «CV 분석 대기 처리해줘» 라고 시키세요",
                    cid=지원자_ID)
        return
    if 지원자_ID in _줄선것:
        return
    _줄선것.add(지원자_ID)
    _jobs.put((filename, 지원자_ID, 저장_파일명, 메모))


def _enqueue(filename: str, 지원자_ID: str, 저장_파일명: str, 메모: str = "") -> None:
    """분석 대기열에 넣는다. **DB 에 먼저 적는다.**

    메모리 대기열에만 넣으면 서버를 다시 켤 때 대기 중이던 원본이 «DB 에 행이
    없는 파일» 로 보여 `_startup_cleanup` 이 말없이 지운다. 30개를 올려 두고
    재시작하면 나머지가 흔적 없이 사라졌다.
    """
    store.add_job(지원자_ID, filename, 저장_파일명, 메모)
    _set_status(filename, "대기중", 메모, cid=지원자_ID)
    _줄세우기(filename, 지원자_ID, 저장_파일명, 메모)


def _resume_jobs() -> int:
    """지난번에 끝내지 못한 분석을 다시 대기열에 넣는다. 넣은 개수."""
    남은것 = store.pending_jobs()
    for j in 남은것:
        _set_status(j["파일명"], "대기중", "이어서 분석합니다", cid=j["지원자_ID"])
        _줄세우기(j["파일명"], j["지원자_ID"], j["저장_파일명"], j.get("메모") or "")
    return len(남은것)


def _빈칸채우기(지원자_ID: str, 새것, text: str, filename: str, 파일=None) -> None:
    """다시 읽은 결과에서 **비어 있던 새 항목만** 옮긴다.

    재분석은 레코드를 통째로 갈아 끼워서, 사람이 고쳐 둔 학교·경력이 날아간다.
    여러 명을 한꺼번에 돌리는 일이라 그러면 안 된다. 이미 값이 있는 칸, 다른
    칸은 손대지 않는다.
    """
    옛것 = store.get(지원자_ID)
    if 옛것 is None:
        _set_status(filename, "실패", "그사이 지워진 지원자입니다")
        return
    채운것 = []
    for 항목 in 채울항목:
        if not getattr(옛것, 항목) and getattr(새것, 항목):
            setattr(옛것, 항목, getattr(새것, 항목))
            채운것.append(항목)
    if not 옛것.개인_링크 and links.붙이기(옛것, text, 파일):
        채운것.append("개인_링크")
    if 채운것:
        store.save(옛것, 원문_텍스트=text)
        audit.record("시스템", "지원자", 지원자_ID, 비고="빈 항목 채우기: " + ", ".join(채운것))
    store.mark_refilled(지원자_ID)
    _set_status(filename, "완료",
                ("채움: " + ", ".join(채운것)) if 채운것 else "CV 에 채울 내용이 없었습니다",
                cid=지원자_ID)


def _worker() -> None:
    while True:
        filename, 지원자_ID, 저장_파일명, 메모 = _jobs.get()
        넘김 = False
        try:
            if 에이전트모드():            # 줄 서 있는 사이 사내 코워크 모드로 바뀌었다
                넘김 = True
                _set_status(filename, 코워크대기, "사내 코워크에게 맡깁니다", cid=지원자_ID)
                continue
            _set_status(filename, "처리중", cid=지원자_ID)
            path = store.files_dir / 저장_파일명
            # 보관된 원본에서 매번 새로 뽑는다. 그래야 PDF 파서를 개선하면
            # 재분석만으로 반영된다 (텍스트를 캐시하면 옛 추출에 갇힌다).
            text = extract_text(path)
            if not text.strip():
                _set_status(filename, "실패", "텍스트를 추출하지 못했습니다(스캔 PDF?)")
                continue
            rec = extract_cv_from_text(text, 원본_파일명=filename, 지원자_ID=지원자_ID)
            등록마무리(rec, text, filename, 지원자_ID, 저장_파일명, 메모)
        except Exception as exc:  # noqa: BLE001 - 워커가 죽으면 안 된다
            _set_status(filename, "실패", f"{type(exc).__name__}: {exc}")
            traceback.print_exc()
        finally:
            # 실패도 끝난 것이다. 남겨 두면 재시작할 때마다 같은 실패를 되풀이한다.
            # 사내 코워크 모드로 바뀌어 손대지 않은 것은 남겨 둔다 (코워크가 가져간다).
            _줄선것.discard(지원자_ID)
            if not 넘김:
                try:
                    store.finish_job(지원자_ID)
                except Exception:  # noqa: BLE001 - 워커가 죽으면 안 된다
                    traceback.print_exc()
            _jobs.task_done()


#: 옛 지원자 개인 링크 채우기를 한 번 했다는 표시 (데이터 폴더)
링크채움표시 = "링크채움_1.done"


def 링크채우기() -> int:
    """개인 링크가 빈 지원자를 **보관된 원본(없으면 보관 원문)** 에서 채운다. 채운 사람 수.

    링크는 글자 그대로 읽는 것이라 LLM 이 필요 없다 — 재분석 없이 바로 채운다.
    사람이 적은 칸 · 나머지 항목은 건드리지 않는다.
    """
    채움 = 0
    for rec in store.list_all():
        if rec.개인_링크:
            continue
        파일 = store.file_path(rec.지원자_ID)
        try:
            text = extract_text(파일) if 파일 else store.get_text(rec.지원자_ID)
        except Exception:  # noqa: BLE001 - 한 사람 실패로 멈추지 않는다
            text = store.get_text(rec.지원자_ID)
        if not (text or 파일):
            continue
        옛스칼라 = rec.구글_스칼라_링크
        if links.붙이기(rec, text or "", 파일):
            최신 = store.get(rec.지원자_ID)      # 그사이 바뀐 것을 덮지 않게 두 칸만 옮긴다
            if 최신 is None:
                continue
            최신.개인_링크 = rec.개인_링크
            if 최신.구글_스칼라_링크 == 옛스칼라:
                최신.구글_스칼라_링크 = rec.구글_스칼라_링크
            store.save(최신)
            audit.record("시스템", "지원자", rec.지원자_ID, 항목="개인_링크",
                         새값=rec.개인_링크, 비고="CV 에서 개인 링크 채움")
            채움 += 1
    return 채움


def 링크채우기_시작() -> None:
    """처음 한 번만 뒤에서 돈다 (원본 PDF 를 다시 읽으므로 화면을 막지 않는다)."""
    표시 = DATA_DIR / 링크채움표시
    if 표시.exists():
        return

    def 돌기():
        try:
            n = 링크채우기()
            표시.write_text(f"{now_kst().isoformat()} {n}\n", encoding="utf-8")
            if n:
                print(f"옛 지원자 {n}명의 개인 링크를 CV 에서 채웠습니다.")
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    threading.Thread(target=돌기, name="링크채우기", daemon=True).start()


def 검토표시(cid: str, 사유: str, 끝냄: bool, 누가: str) -> bool:
    """검토 항목 하나를 «확인함» 으로 (끝냄=False 면 되돌림). 남은 게 없으면 검토_필요를 내린다.

    화면(검토 카드)과 사내 코워크가 같이 쓴다. 지원자가 없거나 그런 사유가 없으면 False.
    """
    rec = store.get(cid)
    if rec is None or 사유 not in review.split(rec.검토_사유):
        return False
    if 끝냄:
        store.mark_reviewed(cid, 사유, 본사람=누가)
    else:
        store.unmark_reviewed(cid, 사유)
    남은 = review.flagged(rec.검토_사유, store.review_done(cid))
    if rec.검토_필요 != 남은:
        rec.검토_필요 = 남은
        store.save(rec)
    audit.record(누가, "지원자", cid, 항목="검토",
                 이전값="" if 끝냄 else "확인함", 새값="확인함" if 끝냄 else "",
                 비고=review.short(사유, 80))
    return True


def _논문열쇠(p) -> tuple[str, str, str]:
    return ((p.제출처 or "").strip().lower(), (p.연도 or "").strip(), (p.제목 or "").strip().lower())


def 등록마무리(rec, text: str, filename: str, 지원자_ID: str, 저장_파일명: str,
            메모: str = "") -> str:
    """분석 결과(LLM 이든 에이전트든)를 등록한다. 상태 이름을 돌려준다.

    이름 사전 · 중복 검토 · 저장 · (서버 LLM 이면) 자동 매칭까지 — 누가 분석했든 같은 길.
    """
    # 개인 링크 — 본문과 원본 파일 속 하이퍼링크에서 (LLM 이 아니라 글자 그대로 읽는다)
    파일 = (store.files_dir / 저장_파일명) if 저장_파일명 else None
    파일 = 파일 if 파일 is not None and 파일.is_file() else None
    if 메모 == 채우기메모:
        _빈칸채우기(지원자_ID, rec, text, filename, 파일)
        return "완료"
    links.붙이기(rec, text, 파일)
    # 재분석이면 사람이 골라 둔 대표 논문을 이어받는다 (같은 제출처 · 연도 · 제목)
    옛 = store.get(지원자_ID)
    if 옛 is not None:
        고른것 = {_논문열쇠(p) for p in 옛.논문 if p.대표}
        for p in rec.논문:
            if _논문열쇠(p) in 고른것:
                p.대표 = True
    # 이름들을 사전에 등록하고 검토 사유를 받는다. 레코드 값은 건드리지 않는다.
    사전사유 = observe_record(rec, registry)
    if 사전사유:
        rec.검토_사유 = review.join([rec.검토_사유, *사전사유])
        rec.검토_필요 = "Y"

    # 중복 검토
    fp = fingerprint(text)
    후보 = find_duplicates(rec, fp, store.fingerprints())
    메모 = " / ".join(str(m) for m in 후보)
    if 후보:
        확실 = [m for m in 후보 if m.수준 == "확실"]
        말머리 = "중복 확실" if 확실 else "중복 의심"
        rec.검토_사유 = f"{rec.검토_사유} / {말머리}: {메모}" if rec.검토_사유 else f"{말머리}: {메모}"
        rec.검토_필요 = "Y"

    store.save(rec, 원문_텍스트=text, 저장_파일명=저장_파일명, 지문=fp, 중복_메모=메모)

    # 과제 매칭. 실패해도 지원자 등록은 이미 끝났으니 메모만 남긴다.
    매칭메모 = ""
    if settings.match_auto and 원본과제경로() and not 에이전트모드():
        개수, 매칭오류 = 매칭실행(rec)
        if 매칭오류:
            매칭메모 = f" / 과제 매칭 실패: {매칭오류}"
        elif 개수:
            최고 = store.matches(rec.지원자_ID)[0]
            매칭메모 = f" / 과제: {최고['과제명']} ({점수등급(최고['점수'], 최고['평가됨'])})"

    state = "중복의심" if 후보 else ("검토필요" if rec.검토_필요 == "Y" else "완료")
    _set_status(filename, state, (rec.검토_사유 or "") + 매칭메모,
                cid=지원자_ID)
    return state


threading.Thread(target=_worker, daemon=True).start()
