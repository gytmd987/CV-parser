"""CV 구조화 스키마 (확정본).

한 번에 전부 뽑지 않고 4개 섹션으로 나눠 호출한다.
  - 출력이 길어져 잘리는 것을 막고
  - 모델이 한 번에 한 가지에 집중해 정확도가 올라간다

개인정보 주의: 이름/생년월일/연락처/이메일은 Postgres(또는 로컬 DB)에만 두고,
벡터 DB payload 에는 지원자_ID 만 넣는다.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# 엑셀 열 순서 (이 순서 그대로 시트에 나간다)
# ---------------------------------------------------------------------------
COLUMNS: list[str] = [
    # A. 식별·기본
    # 지원자_ID 는 내부 키라서 표·엑셀에 내지 않는다 (레코드에는 그대로 있다).
    "한글_이름",
    "영문_이름",
    "생년월일",
    "전화번호",
    "이메일",
    # B. 현재
    "현재_신분",
    "현재_소속",
    "현재_소속_상세",
    "현재_지도교수",
    # C. 박사
    "박사_석박통합",
    "박사_학교",
    "박사_전공",
    "박사_지도교수",
    "박사_시작",
    "박사_졸업",
    "박사_학위상태",
    # D. 석사
    "석사_학교",
    "석사_전공",
    "석사_지도교수",
    "석사_시작",
    "석사_졸업",
    # E. 학사
    "학사_학교",
    "학사_전공",
    "학사_시작",
    "학사_졸업",
    # F. 연구
    "1저자_해외논문_제출처",
    "저널_수",
    "저널_주저자_수",
    "학회_수",
    "학회_주저자_수",
    # 같은 발명을 여러 나라에 등록하면 이력서에 여러 줄로 적힌다. 나라 수가
    # 아니라 **발명 수**를 세려고 국내·해외로 갈라 각각 제목으로 중복을 뺀다
    # (`특허_수`). 출원은 열로 안 센다 — 등록만이 실적이다.
    "특허_등록_국내_수",
    "특허_등록_해외_수",
    "연구분야_키워드",
    # 직접 다룰 줄 아는 장비·기법·도구 (최대 10개). 연구분야(무엇을 연구하나)와
    # 갈라 둔다 — 현업이 찾는 것은 대개 «이 장비를 쓸 줄 아나» 다.
    "보유기술",
    # 수상 목록을 한 칸으로: `무슨 상, 대회명 ('yy.m)` 을 최근 것부터. 명칭 관리는
    # 안 한다 — 이력서에 적힌 이름 그대로. 고치는 건 상세 화면의 수상 목록에서.
    "수상실적",
    # 1저자 해외 저널 중 **가장 높은** IF. 명칭 관리에서 IF 를 고치면 여기도
    # 곧바로 따라온다 (저장된 값이 아니라 볼 때마다 사전에서 다시 읽는다).
    "임팩트_팩터",
    "구글_스칼라_링크",
    # CV 에 적힌 개인 링크 (홈페이지 · 구글 스칼라 프로필 · GitHub · LinkedIn · ORCID …).
    # `이름표 주소 | 이름표 주소`. 분석할 때 본문 · 문서 속 하이퍼링크에서 찾는다 (links.py).
    "개인_링크",
    # G. 경력 (가장 최근 것 하나. 6개월 미만·인턴은 빼고 센다)
    "경력_요약",
    "경력_회사",
    "직책",
    "경력_시작",
    "경력_종료",
    # H. 검토
    "검토_필요",
    "검토_사유",
    # I. 사람이 적는 메모. 맨 뒤에 둔다 — 엑셀 열 순서라 중간에 끼우면
    #    쓰던 파일과 어긋난다.
    "비고",
]

#: 열 이름과 **표에 보일 기본 이름**이 다른 것.
#: 열 이름은 코드가 쓰는 값이라 괄호·공백을 넣지 않는다. 화면에 보이는 이름만
#: 사람이 읽기 좋은 쪽으로 둔다 (표 항목 탭에서 더 고칠 수 있다).
DEFAULT_LABELS: dict[str, str] = {
    "한글_이름": "이름",
    "경력_회사": "경력 회사(학교)",
    "박사_석박통합": "석박통합",
    "임팩트_팩터": "IF(최고)",
    "구글_스칼라_링크": "구글 스칼라",
    "개인_링크": "개인 링크",
    "특허_등록_국내_수": "특허 등록(국내)",
    "특허_등록_해외_수": "특허 등록(해외)",
    "1저자_해외논문_제출처": "1저자 해외논문",
    "현재_소속_상세": "소속 상세",
    "현재_지도교수": "현재 지도교수",
    "연구분야_키워드": "연구분야",
    "검토_필요": "검토",
}


def 기본표시이름(열이름: str) -> str:
    """표에 보일 기본 이름 — 정해 둔 것이 없으면 밑줄을 띄어쓰기로.

    `현재_신분` 같은 이름은 수식·메일 자리표시자가 쓰는 **내부 이름**이라 그대로
    두고, 화면에만 `현재 신분` 으로 보인다. 표 항목 탭에서 더 고칠 수 있다.
    """
    return DEFAULT_LABELS.get(열이름) or 열이름.replace("_", " ")

#: 명칭 사전으로 대표명을 붙일 열 (열 이름 -> 사전 종류)
NAME_COLUMNS: dict[str, str] = {
    "현재_소속": "소속",
    "박사_학교": "소속",
    "석사_학교": "소속",
    "학사_학교": "소속",
    "박사_전공": "전공",
    "석사_전공": "전공",
    "학사_전공": "전공",
    # 「소속」사전은 학교와 회사를 함께 담는다 (names.py 맨 앞). 경력 회사도
    # 같은 곳이라 같은 사전을 쓴다 — 포닥 자리는 학교이기도 하다.
    "경력_회사": "소속",
}

#: 등급별 논문 수 열의 접두사
TIER_COLUMN_PREFIX = "1저자_해외논문_"

#: 등급별 **제출처 목록** 열의 이름 규칙. `1저자_최우수_제출처` 처럼 된다.
#: 개수만 세는 위 열과 달리 어디에 냈는지를 그대로 적는다 — 숫자만 보고는
#: 그 사람이 어디에 냈는지 알 수가 없어서 결국 상세를 열어 봐야 했다.
def tier_venue_column(등급: str) -> str:
    return f"1저자_{등급}_제출처"


def is_tier_venue(col: str) -> bool:
    """등급별 제출처 열인가. **계산 결과라 사람이 못 고친다.**

    `1저자_해외논문_제출처`(옛 열)는 이미 `TIER_COLUMN_PREFIX` 로 걸리므로
    여기서는 뺀다 — 두 군데서 잡으면 어느 쪽이 참인지 헷갈린다.
    """
    return (col.startswith("1저자_") and col.endswith("_제출처")
            and not col.startswith(TIER_COLUMN_PREFIX))


#: 대표 논문 제출처 열 — 최우수 · 우수 열과 같은 모양으로, 사람이 고른 대표 논문만
REP_VENUE_COLUMN = "1저자_대표_제출처"


def columns(registry=None) -> list[str]:
    """표에 나갈 열 목록.

    등급별 논문 수·제출처 열은 담당자가 켠 등급만 나온다(기본 최우수·우수).
    registry 가 없으면 기본 열만 돌려준다.
    """
    if registry is None:
        return list(COLUMNS)
    tiers = registry.column_tiers()
    out: list[str] = []
    for col in COLUMNS:
        out.append(col)
        if col == "1저자_해외논문_제출처":
            out.extend(f"{TIER_COLUMN_PREFIX}{t}" for t in tiers)
            out.extend(tier_venue_column(t) for t in tiers)
            out.append(REP_VENUE_COLUMN)
    return out


# 엑셀에서 반드시 텍스트로 써야 하는 열 (앞자리 0 보존, 날짜 자동변환 방지)
TEXT_COLUMNS: set[str] = {
    "생년월일",
    "전화번호",
    "경력_시작",
    "경력_종료",
    "박사_시작",
    "박사_졸업",
    "석사_시작",
    "석사_졸업",
    "학사_시작",
    "학사_졸업",
}

# "불명" 이 반드시 있어야 한다. guided_json 은 문법을 강제하므로, 이 값이 없으면
# 모델이 판단이 안 서도 목록에서 하나를 억지로 찍는다 (그럴듯한 오답이 나온다).
현재_신분_ENUM = ["포닥", "박사", "석박통합", "석사", "학사", "타사재직", "기타", "불명"]
학위상태_ENUM = ["졸업", "수료", "재학", "예정", ""]
#: 박사 과정이 석박사 통합과정이었는지. 빈칸이 '아님' 이다 (Y/N 로 두면
#: 아직 안 본 것과 아니라고 본 것이 구분되지 않는다).
석박통합_ENUM = ["", "석박통합"]

#: 그 값이 이력서에 **적혀 있었나, 우리가 추정했나.**
#: 추정한 값은 검토 필요로 올려 사람이 원문과 대조한다. 이름에 이 칸을 두고
#: 나서 한글명 정확도가 눈에 띄게 올라서, 지도교수에도 같은 것을 둔다 —
#: "원문인가 추정인가" 에 답하려면 근거를 실제로 찾아봐야 하기 때문이다.
출처_ENUM = ["원문", "추정", "없음"]
#: 논문에서 이 사람의 위치. 주저자 = 제1저자(공동 1저자 포함) 또는 교신저자
저자구분_ENUM = ["주저자", "공저자"]
#: 특허 진행 상태
특허상태_ENUM = ["등록", "출원", "불명"]
#: 그 특허를 **어디에** 냈나. 이력서는 보통 나라를 적어 준다.
#: 논문의 국내해외는 «그 저널이 국내 것이냐» 라 명칭 사전에 붙지만, 특허는
#: 같은 발명을 나라별로 따로 내는 것이라 **줄마다** 붙는다.
특허지역_ENUM = ["국내", "해외", "불명"]
#: 논문이 실제로 실렸나. **기본은 «게재» 다.**
#:
#: 이력서 대부분은 그냥 `CVPR 2024` 라고만 적고 상태를 안 밝힌다. 기본이
#: 심사중이면 그 논문들이 전부 개수에서 사라진다. 이 칸이 없던 시절의 옛
#: 레코드도 같은 이유로 «게재» 로 읽혀야 숫자가 안 흔들린다.
게재상태_ENUM = ["게재", "심사중"]

#: 계산해서 나오는 열 (사람이 표에서 직접 못 고친다)
COUNT_COLUMNS: tuple[str, ...] = (
    "저널_수", "저널_주저자_수", "학회_수", "학회_주저자_수",
    "특허_등록_국내_수", "특허_등록_해외_수", "수상실적",
)

# ---------------------------------------------------------------------------
# 섹션별 JSON 스키마 (guided_json 에 그대로 들어간다)
# ---------------------------------------------------------------------------

SECTION_BASIC: dict = {
    "type": "object",
    "properties": {
        "한글_이름": {"type": "string"},
        "영문_이름": {"type": "string"},
        "한글_이름_출처": {"type": "string", "enum": ["원문", "추정", "없음"]},
        "영문_이름_출처": {"type": "string", "enum": ["원문", "추정", "없음"]},
        "생년월일": {"type": "string"},
        "전화번호": {"type": "string"},
        "이메일": {"type": "string"},
        "현재_신분": {"type": "string", "enum": 현재_신분_ENUM},
        "현재_소속": {"type": "string"},
        "현재_소속_상세": {"type": "string"},
        # 지도교수는 **칸을 나눠서** 받는다. 예전에는 `이길호(Gil-Ho Lee)` 라는
        # 복합 형식을 한 칸에 넣으라고 했는데, 그러면 모델이 둘 중 하나로
        # 무너진다(한글만, 또는 영문만). 표에 넣을 때 우리가 합친다.
        "현재_지도교수_한글": {"type": "string"},
        "현재_지도교수_원문": {"type": "string"},
        "현재_지도교수_출처": {"type": "string", "enum": 출처_ENUM},
    },
    "required": ["한글_이름", "영문_이름", "한글_이름_출처", "영문_이름_출처",
                 "현재_신분", "현재_지도교수_출처"],
}

SECTION_EDUCATION: dict = {
    "type": "object",
    "properties": {
        "박사_학교": {"type": "string"},
        "박사_전공": {"type": "string"},
        "박사_지도교수_한글": {"type": "string"},
        "박사_지도교수_원문": {"type": "string"},
        "박사_지도교수_출처": {"type": "string", "enum": 출처_ENUM},
        "박사_시작": {"type": "string"},
        "박사_졸업": {"type": "string"},
        "박사_학위상태": {"type": "string", "enum": 학위상태_ENUM},
        "석사_학교": {"type": "string"},
        "석사_전공": {"type": "string"},
        "석사_지도교수_한글": {"type": "string"},
        "석사_지도교수_원문": {"type": "string"},
        "석사_지도교수_출처": {"type": "string", "enum": 출처_ENUM},
        "석사_시작": {"type": "string"},
        "석사_졸업": {"type": "string"},
        "학사_학교": {"type": "string"},
        "학사_전공": {"type": "string"},
        "학사_시작": {"type": "string"},
        "학사_졸업": {"type": "string"},
        "석박통합_여부": {"type": "boolean"},
    },
    # 출처를 반드시 답하게 한다. 답하려면 근거를 찾아봐야 해서, 빈칸으로
    # 넘어가던 것이 줄어든다 (이름에서 이미 효과를 본 방식이다).
    "required": ["박사_지도교수_출처", "석사_지도교수_출처"],
}

SECTION_RESEARCH: dict = {
    "type": "object",
    "properties": {
        # 예전에는 제1저자 논문만 받았다. 이제 **전부** 받고 저자구분으로 나눈다.
        # 저널/학회 총 편수를 세려면 공저자 논문도 있어야 한다.
        "논문": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    # 제목이 그 사람의 분야를 가장 잘 알려준다. 연구분야 키워드와
                    # 과제 매칭이 이걸 읽는다.
                    "제목": {"type": "string"},
                    "제출처": {"type": "string"},
                    "연도": {"type": "string"},
                    "유형": {"type": "string", "enum": ["학회", "저널", "기타"]},
                    "국내해외": {"type": "string", "enum": ["국내", "해외", "불명"]},
                    "저자구분": {"type": "string", "enum": 저자구분_ENUM},
                    "게재상태": {"type": "string", "enum": 게재상태_ENUM},
                },
                # 게재상태는 **필수가 아니다.** 안 채우면 모델 기본값 «게재» 로
                # 떨어지는데, 그게 맞다 — 이력서는 보통 상태를 안 밝힌다.
                "required": ["제출처", "저자구분"],
            },
        },
        "특허": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "제목": {"type": "string"},
                    "상태": {"type": "string", "enum": 특허상태_ENUM},
                    "연도": {"type": "string"},
                    "번호": {"type": "string"},
                    # 이력서는 보통 어느 나라에 냈는지 적는다. 나라 이름을
                    # 그대로 받고(국가), 그것을 국내/해외로 가르게 한다.
                    "국가": {"type": "string"},
                    "국내해외": {"type": "string", "enum": 특허지역_ENUM},
                },
                "required": ["상태"],
            },
        },
        # required 에 넣어야 guided_json 이 이 키를 **반드시** 내게 만든다.
        # 안 넣으면 모델이 조용히 빼먹고, 열이 빈 채로 저장된다.
        "연구분야_키워드": {"type": "array", "items": {"type": "string"}},
        # 최대 10개는 안내문과 조립(`extract._assemble`)에서 지킨다. maxItems 를
        # 스키마에 넣지 않는 까닭: guided_json 백엔드마다 지원이 달라 통째로 실패할 수 있다.
        "보유기술": {"type": "array", "items": {"type": "string"}},
        # 받은 상. 이름은 이력서에 적힌 그대로 — 명칭 관리를 안 한다.
        "수상": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "상명": {"type": "string"},
                    # 대회 이름, 없으면 상을 준 곳 (학회·기관·재단)
                    "수여처": {"type": "string"},
                    "연월": {"type": "string"},
                },
                "required": ["상명"],
            },
        },
    },
    "required": ["논문", "연구분야_키워드", "보유기술", "수상"],
}

SECTION_CAREER: dict = {
    "type": "object",
    "properties": {
        "경력": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "회사": {"type": "string"},
                    "직무": {"type": "string"},
                    "시작": {"type": "string"},
                    "종료": {"type": "string"},
                    "인턴여부": {"type": "boolean"},
                },
                "required": ["회사"],
            },
        }
    },
    "required": ["경력"],
}


#: 네 섹션을 한 덩어리로 — **한 번의 호출로 전부** 뽑을 때 쓴다.
#:
#: 섹션을 나눠 부르면 2~5번째 호출이 매번 CV 전문을 다시 보낸다. CV 가 8천
#: 토큰이면 입력만 4만 토큰이고, 느린 원인의 대부분이 여기다. 하나로 합치면
#: 원문을 한 번만 보낸다.
#:
#: 여기서 **새 항목을 만들지 않는다.** 위 네 스키마를 그대로 물려받아서,
#: 나눠 부르든 한 번에 부르든 나오는 모양이 같도록 한다. 한쪽만 고치면
#: 두 길이 조용히 어긋난다.
SECTION_ALL: dict = {
    "type": "object",
    "properties": {
        "basic": SECTION_BASIC,
        "education": SECTION_EDUCATION,
        "research": SECTION_RESEARCH,
        "career": SECTION_CAREER,
    },
    "required": ["basic", "education", "research", "career"],
}


# ---------------------------------------------------------------------------
# Pydantic 모델
# ---------------------------------------------------------------------------
class Paper(BaseModel):
    제목: str = ""
    제출처: str = ""
    연도: str = ""
    유형: str = ""
    국내해외: str = "불명"
    #: 예전 레코드에는 제1저자 논문만 들어 있었다. 그래서 기본이 주저자다 —
    #: 값을 안 채우고 저장된 옛 데이터가 갑자기 공저자로 바뀌면 안 된다.
    저자구분: str = "주저자"
    #: 아직 안 실린 논문(under review)은 실적으로 세지 않는다. 같은 까닭으로
    #: 기본이 «게재» 다 — 옛 레코드가 갑자기 심사중이 되면 개수가 무너진다.
    게재상태: str = "게재"
    #: 사람이 상세 화면에서 고른 «대표 논문». 최우수 · 우수가 아닌 1저자 논문 중에서만 —
    #: 표의 `1저자_대표_제출처` 열에 들어간다. LLM 은 채우지 않는다.
    대표: bool = False

    @property
    def 주저자(self) -> bool:
        return self.저자구분 != "공저자"

    @property
    def 실렸나(self) -> bool:
        return self.게재상태 != "심사중"


def _제출처_한마디(v: dict, registry) -> tuple[str, str]:
    """(연도, «CVPR ('24) 1저자» · «Nano Energy ('23, IF 17.9) 1저자»)."""
    연도 = str(v.get("연도") or "").strip()
    안 = f"'{연도[-2:]}" if len(연도) >= 2 else ""
    if v.get("유형") == "저널" and registry is not None:
        found = registry.lookup("저널", v.get("원문") or v["표시명"])
        IF = (found.IF or "").strip() if found else ""
        if IF:
            안 = f"{안}, IF {IF}" if 안 else f"IF {IF}"
    return 연도, (f"{v['표시명']} ({안}) 1저자" if 안 else f"{v['표시명']} 1저자")


def _최근부터(것들: list[tuple[str, str]]) -> str:
    """가장 최근부터. 연도가 없는 것은 맨 뒤로."""
    return ", ".join(글 for _연도, 글 in sorted(것들, key=lambda x: x[0] or "", reverse=True))


class Patent(BaseModel):
    제목: str = ""
    상태: str = "불명"          # 등록 / 출원 / 불명
    연도: str = ""
    번호: str = ""
    #: 이력서에 적힌 나라 그대로 (예: 한국, 미국, 중국, PCT). **세는 데는 안
    #: 쓴다** — 담당자가 국내해외 판별을 눈으로 확인할 수 있게 두는 칸이다.
    국가: str = ""
    국내해외: str = "불명"      # 국내 / 해외 / 불명


class Award(BaseModel):
    """받은 상 하나. 이름은 이력서에 적힌 그대로 둔다 (명칭 관리 안 함)."""

    상명: str = ""
    #: 대회 이름, 없으면 상을 준 곳 (학회·기관·재단)
    수여처: str = ""
    #: YYYYMM (월을 모르면 YYYY00), 모르면 빈칸
    연월: str = ""

    def 한줄(self) -> str:
        """`무슨 상, 대회명 ('yy.m)` — 모르는 조각은 뺀다."""
        글 = ", ".join(x for x in (self.상명.strip(), self.수여처.strip()) if x)
        연, 월 = self.연월[:4], self.연월[4:6]
        if len(연) == 4 and 연.isdigit():
            때 = f"'{연[2:]}" + (f".{int(월)}" if 월.isdigit() and int(월) else "")
            글 = f"{글} ({때})" if 글 else f"({때})"
        return 글


class Career(BaseModel):
    회사: str = ""
    직무: str = ""
    시작: str = ""
    종료: str = ""
    인턴여부: bool = False


def 경력_요약_만들기(경력들: list[Career], registry=None) -> str:
    """`회사/직무(시작-종료) | …`.

    `registry` 를 주면 회사 이름을 사전 이름으로 바꿔서 만든다. 추출과 표시가
    **같은 함수**를 쓰는 것이 핵심이다 — 둘이 갈라지면 「사람이 고친 요약인가」
    를 가릴 수가 없어진다 (`CVRecord.경력_요약_보기` 가 그 비교를 한다).
    """
    def 회사(c: Career) -> str:
        return registry.display("소속", c.회사) if registry is not None else c.회사

    return " | ".join(f"{회사(c)}/{c.직무}({c.시작}-{c.종료})" for c in 경력들)


class CVRecord(BaseModel):
    """엑셀 한 줄에 대응하는 지원자 레코드."""

    지원자_ID: str = ""
    한글_이름: str = ""
    영문_이름: str = ""
    생년월일: str = ""
    전화번호: str = ""
    이메일: str = ""

    현재_신분: str = ""
    현재_소속: str = ""
    현재_소속_상세: str = ""
    현재_지도교수: str = ""

    박사_석박통합: str = ""     # "석박통합" 또는 빈칸
    박사_학교: str = ""
    박사_전공: str = ""
    박사_지도교수: str = ""
    박사_시작: str = ""
    박사_졸업: str = ""
    박사_학위상태: str = ""

    석사_학교: str = ""
    석사_전공: str = ""
    석사_지도교수: str = ""
    석사_시작: str = ""
    석사_졸업: str = ""

    학사_학교: str = ""
    학사_전공: str = ""
    학사_시작: str = ""
    학사_졸업: str = ""

    논문: list[Paper] = Field(default_factory=list)
    특허: list[Patent] = Field(default_factory=list)
    연구분야_키워드: str = ""
    보유기술: str = ""
    #: 받은 상 전부. 옛 레코드에는 없다 — 빈 목록으로 읽힌다.
    수상: list[Award] = Field(default_factory=list)
    #: 경력 **전부**. 요약 글자만 들고 있으면 어디부터 어디까지가 회사 이름인지
    #: 알 수 없어 명칭 사전을 먹일 수가 없다 (논문·특허와 같은 이유로 목록이다).
    #: 옛 레코드에는 없다 — 그때는 빈 목록으로 읽히고 저장된 요약을 그대로 쓴다.
    경력: list[Career] = Field(default_factory=list)
    경력_요약: str = ""
    # 가장 최근 경력 하나를 열로도 뽑아 둔다 (6개월 미만·인턴 제외)
    경력_회사: str = ""
    직책: str = ""
    경력_시작: str = ""
    경력_종료: str = ""

    #: 구글 스칼라 검색 링크. 추출할 때 만들어 두고 **사람이 고칠 수 있다** —
    #: 동명이인이 많은 이름은 검색어를 손봐야 쓸모가 있다.
    구글_스칼라_링크: str = ""
    #: CV 에 적힌 개인 링크 — `홈페이지 https://… | GitHub https://…` (links.py)
    개인_링크: str = ""
    #: 사람이 손으로 정한 값 {열 이름: 적은 값}. 여기 있는 열은 **사전을 안
    #: 따라간다.** 같은 학교라도 이 지원자만 다르게 적어야 할 때가 있다.
    #:
    #: 열 자체(원표기)는 안 덮는다 — 이력서에 적힌 표기는 그대로 남는다.
    #: 그래야 «사전 따라가기» 가 이 칸을 지우는 것만으로 끝나고, names.py 맨
    #: 앞의 약속("원문 표기는 절대 바꾸지 않는다")도 안 깨진다.
    #: 옛 레코드에는 없다 — 빈 dict 로 읽힌다.
    직접입력: dict[str, str] = Field(default_factory=dict)
    검토_필요: str = ""
    검토_사유: str = ""

    #: 그 사람에 대한 메모. **사람만 적는다** — 추출 스키마(SECTION_*)에 없어서
    #: LLM 이 채울 길이 없다. 이번 채용에 대한 이야기는 채용 현황의 `채용_비고`
    #: 에 따로 적는다 (거기 것은 채용 DB 에, 이건 지원자 DB 에 남는다).
    비고: str = ""

    # 엑셀에는 안 나가지만 DB/화면에서는 유지하는 항목
    원본_파일명: str = ""
    추출_일시: str = ""

    def papers_view(self, registry=None) -> list[dict]:
        """논문을 화면에 보일 형태로 푼다.

        ⚠️ 저장된 값을 고치지 않는다. 대표명·등급·국내해외를 **볼 때마다**
        사전에서 다시 읽는다. 그래야 관리화면에서 등급을 바꾸면 이미 등록된
        지원자 표에도 곧바로 반영된다.
        """
        out = []
        for p in self.논문:
            종류 = "저널" if p.유형 == "저널" else "학회"
            표시명, 등급, 국내해외 = p.제출처, "", p.국내해외
            found = (registry.lookup(종류, p.제출처)
                     if registry is not None and p.제출처 else None)
            if found is not None:
                표시명 = found.표시명
                등급 = found.등급
                # 담당자가 판별한 값이 LLM 추측을 이긴다
                if found.국내해외 in ("국내", "해외"):
                    국내해외 = found.국내해외
                # 학회/저널 구분도 담당자가 판별한 값이 LLM 추측을 이긴다
                if found.유형 in ("학회", "저널"):
                    종류 = found.유형
            out.append(
                {"제목": p.제목, "표시명": 표시명, "연도": p.연도, "등급": 등급,
                 "국내해외": 국내해외, "유형": 종류, "주저자": p.주저자,
                 "게재상태": p.게재상태, "대표": p.대표,
                 # 사전을 다시 찾을 때 쓴다 (표시명이 아니라 CV 에 적힌 그대로여야
                 # 사전이 찾는다)
                 "원문": p.제출처}
            )
        return out

    def 실적논문(self, registry=None) -> list[dict]:
        """개수·IF·제출처 열이 **세는** 논문. 심사중은 빠진다.

        `papers_view` 와 갈라 두는 까닭: 상세 화면의 논문 목록은 심사중까지
        **보여줘야** 한다 (그 사람이 무엇을 냈는지가 정보다). 보여주는 것과
        세는 것은 다른 일이다.

        세는 자리가 다섯이라 여기 한 군데서 정한다 — 나중에 «심사중도 세자» 로
        바뀌어도 고칠 데가 하나다.
        """
        return [v for v in self.papers_view(registry) if v["게재상태"] != "심사중"]

    def 논문_수(self, registry=None) -> dict[str, int]:
        """저널·학회를 전체와 주저자로 나눠 센다.

        주저자 = 제1저자(공동 1저자 포함) 또는 교신저자. 옛 레코드에는 제1저자
        논문만 들어 있어 전부 주저자로 잡힌다 — 그게 맞다.
        """
        센것 = {"저널_수": 0, "저널_주저자_수": 0, "학회_수": 0, "학회_주저자_수": 0}
        for v in self.실적논문(registry):
            머리 = "저널" if v["유형"] == "저널" else "학회"
            센것[f"{머리}_수"] += 1
            if v["주저자"]:
                센것[f"{머리}_주저자_수"] += 1
        return 센것

    def 특허_수(self) -> dict[str, int]:
        """**등록**된 특허를 국내·해외로 나눠 센다. 같은 제목은 한 번만.

        같은 발명을 한국·미국·중국에 등록하면 이력서에 세 줄로 적힌다. 그걸
        3건으로 세면 **발명 하나가 셋으로 부풀어** 실적이 왜곡된다. 국내 1 ·
        해외 1 이 맞다. 그래서 국내·해외 안에서 제목이 같은 것을 한 건으로 묶는다
        (미국·중국은 둘 다 해외라 하나가 된다).

        제목이 비면 묶을 근거가 없으므로 **줄마다 따로** 센다 — 제목 없는 두
        줄을 같은 발명으로 단정하면 있는 실적이 사라진다.

        출원은 세지 않는다. 상태나 국내해외를 모르는 것도 어느 쪽에도 안 넣는다
        — 추측해서 넣으면 아무도 틀린 줄 모른다. 대신 추출 단계에서 검토 필요로
        올린다(`extract.py`).
        """
        본것: dict[str, set[str]] = {"국내": set(), "해외": set()}
        for i, pt in enumerate(self.특허):
            if pt.상태 != "등록" or pt.국내해외 not in 본것:
                continue
            # 띄어쓰기·대소문자만 맞춘다. 더 세게 뭉개면 다른 발명이 하나로 묶인다.
            제목 = " ".join((pt.제목 or "").split()).casefold()
            본것[pt.국내해외].add(제목 or f"\x00{i}")
        return {"특허_등록_국내_수": len(본것["국내"]),
                "특허_등록_해외_수": len(본것["해외"])}

    def 특허_출원_건수(self) -> int:
        """출원 중인 특허 줄 수. **열이 아니다** — 상세 화면에만 보여준다.

        출원은 실적으로 세지 않기로 했지만, 특허 목록에는 출원 줄이 그대로
        보이므로 «몇 줄이 출원인지» 는 옆에 적어 줘야 표가 읽힌다.
        """
        return sum(1 for pt in self.특허 if pt.상태 == "출원")

    def 해외논문_제출처(self, registry=None) -> str:
        """해외 학회/저널 1저자 논문만 한 열로 합친다."""
        from .normalize import MULTI_SEP

        items = [
            f"{v['표시명']} {v['연도']}".strip()
            for v in self.실적논문(registry)
            if v["국내해외"] == "해외" and v["주저자"]
        ]
        return MULTI_SEP.join(items)

    def 최고_임팩트팩터(self, registry=None) -> str:
        """**1저자 해외 저널** 중 가장 높은 IF.

        학회에는 IF 가 없고, 공저자 논문은 그 사람의 성과로 보기 어렵다.
        IF 는 명칭 관리에서 사람이 넣는 값이라, 저장하지 않고 볼 때마다 다시
        읽는다 — 사전에서 IF 를 고치면 지원자 표에도 곧바로 반영된다.
        """
        if registry is None:
            return ""
        높은것 = None
        for v in self.실적논문(registry):
            if not (v["국내해외"] == "해외" and v["주저자"]):
                continue
            if v.get("유형") != "저널":
                continue
            found = registry.lookup("저널", v.get("원문") or v["표시명"])
            if found is None or not (found.IF or "").strip():
                continue
            try:
                값 = float(found.IF.strip())
            except ValueError:
                continue            # 사람이 적은 값이라 숫자가 아닐 수 있다
            if 높은것 is None or 값 > 높은것:
                높은것 = 값
        if 높은것 is None:
            return ""
        return str(int(높은것)) if 높은것 == int(높은것) else f"{높은것:g}"

    def 등급별_제출처(self, registry=None) -> dict[str, str]:
        """등급마다 **1저자 논문을 어디에 냈는지** 한 줄로.

            최우수 → CVPR ('24) 1저자, Nano Energy ('23, IF 17.9) 1저자

        가장 최근 것부터 적는다. 저널은 IF 를 같이 적는다 — 개수 열만 보고는
        어디에 냈는지 알 수가 없어서 결국 상세 화면을 열어 봐야 했다.

        이름·등급·IF 는 **볼 때마다 사전에서 다시 읽는다.** 명칭 관리에서
        등급이나 IF 를 고치면 이미 등록된 지원자 표에도 곧바로 반영된다.
        """
        if registry is None:
            return {}
        모음: dict[str, list[tuple[str, str]]] = {}
        for v in self.실적논문(registry):
            등급 = v.get("등급") or ""
            if not 등급 or not v["주저자"]:
                continue
            모음.setdefault(등급, []).append(_제출처_한마디(v, registry))
        return {등급: _최근부터(것들) for 등급, 것들 in 모음.items()}

    def 대표_제출처(self, registry=None) -> str:
        """사람이 고른 대표 논문 — 등급 열과 같은 모양. 최우수 · 우수(그쪽 열에 나온다) ·
        공저자 · 심사중은 빠진다 (고른 뒤에 등급이 올라간 것도)."""
        from .names import LIST_TIERS

        return _최근부터([_제출처_한마디(v, registry) for v in self.실적논문(registry)
                      if v.get("대표") and v["주저자"] and (v.get("등급") or "") not in LIST_TIERS])

    def 등급별_해외논문_수(self, registry=None) -> dict[str, int]:
        counts: dict[str, int] = {}
        for v in self.실적논문(registry):
            if v["국내해외"] == "해외" and v["주저자"] and v["등급"]:
                counts[v["등급"]] = counts.get(v["등급"], 0) + 1
        return counts

    def 수상_요약(self) -> str:
        """`무슨 상, 대회명 ('yy.m)` 을 **최근 것부터** 한 칸에 (연월 모르는 것은 뒤로)."""
        from .normalize import MULTI_SEP

        차례 = sorted(self.수상, key=lambda a: a.연월 or "", reverse=True)
        return MULTI_SEP.join(x for x in (a.한줄() for a in 차례) if x)

    def 학위상태_보기(self) -> str:
        """표에 낼 박사 학위상태. 졸업일이 지났으면 졸업이다.

        저장값이 아니라 **볼 때마다** 계산한다. 저장해 두면 등록한 뒤에
        졸업일이 지나도 표에 '재학' 이 그대로 남고, 재분석하기 전에는 아무도
        모른다. 명칭 사전이 이름을 볼 때마다 다시 읽는 것과 같은 이유다 —
        여기서 다시 읽는 것이 사전이 아니라 오늘 날짜일 뿐이다.
        """
        from .normalize import degree_status
        from .timeutil import now_kst

        return degree_status(self.박사_학위상태, self.박사_졸업,
                             now_kst().strftime("%Y%m"))

    def 경력_요약_보기(self, registry=None) -> str:
        """표에 낼 경력 요약. 회사 이름이 사전 이름으로 바뀐다.

        **사람이 고쳐 놓은 요약은 안 건드린다.** 저장된 글자가 우리가 원표기로
        만든 것과 똑같을 때만 다시 만든다 — 다르면 누군가 손으로 쓴 것이다.

        글자 안에서 회사 이름을 찾아 바꿔치기하지 않는 까닭: 한 회사 이름이
        다른 회사 이름의 일부이면(`삼성` / `삼성전자`) 엉뚱한 데가 바뀐다.
        목록에서 통째로 다시 만들면 그럴 일이 없다.
        """
        if not self.경력:
            return self.경력_요약          # 경력 목록이 없던 시절의 레코드
        if (self.경력_요약 or "").strip() != 경력_요약_만들기(self.경력).strip():
            return self.경력_요약          # 사람이 고쳤다
        return 경력_요약_만들기(self.경력, registry)

    def to_row(self, registry=None) -> dict[str, str]:
        """표 한 줄(dict)로 변환.

        registry 를 주면 학교·전공·학회·회사 이름이 대표명으로 바뀌고
        등급별 논문 수 열이 붙는다.
        """
        data = self.model_dump()
        data["1저자_해외논문_제출처"] = self.해외논문_제출처(registry)
        data["임팩트_팩터"] = self.최고_임팩트팩터(registry)
        # 사전이 없어도 날짜는 똑같이 흘러가므로 registry 블록 밖이다.
        data["박사_학위상태"] = self.학위상태_보기()
        data["경력_요약"] = self.경력_요약_보기(registry)
        data["수상실적"] = self.수상_요약()
        # 세어 나오는 값. 0 은 빈칸으로 둔다 — 표가 0 으로 도배되면 안 읽힌다.
        for 열, 값 in {**self.논문_수(registry), **self.특허_수()}.items():
            data[열] = 값 or ""

        if registry is not None:
            from .normalize import MULTI_SEP

            for col, 종류 in NAME_COLUMNS.items():
                if col in self.직접입력:
                    # 사람이 정한 값이다. 사전이 어떻게 바뀌든 안 움직인다.
                    data[col] = self.직접입력[col]
                    continue
                raw = str(data.get(col, "") or "")
                if not raw:
                    continue
                # 값이 여러 개면 각각 대표명으로 바꾼다
                parts = [registry.display(종류, part) for part in raw.split(MULTI_SEP)]
                data[col] = MULTI_SEP.join(parts)

            counts = self.등급별_해외논문_수(registry)
            제출처 = self.등급별_제출처(registry)
            for tier in registry.column_tiers():
                data[f"{TIER_COLUMN_PREFIX}{tier}"] = counts.get(tier, 0) or ""
                data[tier_venue_column(tier)] = 제출처.get(tier, "")
            data[REP_VENUE_COLUMN] = self.대표_제출처(registry)

        cols = columns(registry)
        return {col: str(data.get(col, "") or "") for col in cols}

    def pii_fields(self) -> dict:
        """벡터 DB payload 에 절대 넣으면 안 되는 개인식별정보."""
        return {
            "한글_이름": self.한글_이름,
            "영문_이름": self.영문_이름,
            "생년월일": self.생년월일,
            "전화번호": self.전화번호,
            "이메일": self.이메일,
        }
