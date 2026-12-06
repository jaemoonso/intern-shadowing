#!/usr/bin/env python3
"""
data/*.json 전체를 스캔해 3대 대분류(1. 생활영어 / 2. 캘리쌤 브이로그[4대 테마] / 3. 영화 쉐도잉) 계층의
data/lessons.json 및 sw.js를 자동 갱신합니다.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LESSONS_PATH = DATA_DIR / "lessons.json"
SW_PATH = ROOT / "sw.js"

CATEGORIES_META = [
    {
        "id": "daily",
        "icon": "話",
        "name": "생활영어",
        "desc": "오피스·일상 로맨스·연음 마스터·해외 출장 4대 오리지널 3개국어 시리즈 (화당 50문장 풀버전)",
        "badge": "EN·日·中",
    },
    {
        "id": "vlog",
        "icon": "日",
        "name": "캘리쌤 브이로그",
        "desc": "01~50편 + 71~79편 총 59개 에피소드 전 문장 · 루틴/주문·쇼핑/일상·이벤트/여행 4대 테마별 3개국어 + 🎬 원음 연동",
        "badge": "EN·日·中",
    },
    {
        "id": "cinema",
        "icon": "映",
        "name": "영화 쉐도잉",
        "desc": "실제 영화 대본 기반 리스닝 블록 쉐도잉 (100LS 시리즈)",
        "badge": "EN",
    },
]

# 1. 생활영어 (오리지널 4대 시리즈)
DAILY_SERIES_META = [
    {
        "id": "startup",
        "category": "daily",
        "icon": "社",
        "name": "브루클린 스타트업 (오피스 드라마)",
        "desc": "《인턴》 감성 오피스 50문장 풀에피소드 · EN 브루클린 / 日 도쿄(시부야) / 中 쑤저우·상하이 현지화",
        "badge": "EN·日·中",
        "parts": {
            "startup_s1": ("S1", "Season 1 · 첫 출근부터 프로젝트 성공까지", "1~5화(화당 50문장) · 오피스 투어, 커피챗, 회의 반대의견, 이메일·Zoom 수습, 야근과 회식"),
            "startup_s2": ("S2", "Season 2 · 글로벌 확장과 출장", "6~10화 · 클라이언트 미팅, 피칭, 출장 에피소드"),
        },
    },
    {
        "id": "soho",
        "category": "daily",
        "icon": "雨",
        "name": "소호의 비 오는 날 (일상 로맨스)",
        "desc": "《어바웃 타임·노팅 힐》 감성 50문장 풀에피소드 · EN 런던 소호 / 日 교토·오사카 / 中 쑤저우·항저우·광저우 현지화",
        "badge": "EN·日·中",
        "parts": {
            "soho_s1": ("S1", "Season 1 · 우연한 만남과 진심", "1~5화(화당 50문장) · 카페 주문 해프닝, 독립 서점 재회, 주말 산책, 오해와 사과, 공항 배웅"),
            "soho_s2": ("S2", "Season 2 · 계절이 바뀌는 동안", "6~10화 · 다시 시작되는 계절의 대화"),
        },
    },
    {
        "id": "soundlab",
        "category": "daily",
        "icon": "音",
        "name": "원어민 연음 마스터 극장 (Native Sound Lab)",
        "desc": "귀 뚫기 특화 50문장 2인 상황극 · EN 시애틀·뉴욕 / 日 오사카·도쿄 / 中 광저우·쑤저우 현지화",
        "badge": "EN·日·中",
        "parts": {
            "soundlab_s1": ("S1", "Season 1 · 핵심 연음·축약·구동사 5대 공식", "1~5화(화당 50문장) · gonna/wanna/gotta, could've/should've, didja/whatcha, get/take/run, kind of/out of"),
            "soundlab_s2": ("S2", "Season 2 · 실전 속도 리듬 마스터", "6~10화 · 빠른 리듬과 감탄사·축약어 심화"),
        },
    },
    {
        "id": "traveler",
        "category": "daily",
        "icon": "旅",
        "name": "해외 출장 & 여행 돌발상황 (Global Traveler)",
        "desc": "실전 서바이벌 50문장 풀에피소드 · EN 뉴욕·런던 / 日 도쿄·오사카·교토 / 中 광저우·쑤저우·상하이 현지화",
        "badge": "EN·日·中",
        "parts": {
            "traveler_s1": ("S1", "Season 1 · 공항부터 병원까지 필수 5대 돌발상황", "1~5화(화당 50문장) · 입국·수하물 분실, 호텔 객실 교체, 식당 컴플레인, 렌터카 긴급지원, 현지 약국·병원"),
            "traveler_s2": ("S2", "Season 2 · 비즈니스 출장 & 장기 체류", "6~10화 · 환승 지연, 현지 교통, 업무 네트워킹"),
        },
    },
]

# 2. 캘리쌤 브이로그 — 59개 전 에피소드(01~50편 + 71~79편) 4대 테마 분류
VLOG_THEMES_META = [
    {
        "id": "vlog_routine",
        "category": "vlog",
        "icon": "朝",
        "name": "루틴 생활 (모닝·출근·저녁·주말·뷰티·다이어트)",
        "desc": "눈 뜨자마자 양치·세안·출근부터 퇴근·저녁·뷰티·다이어트·겨울 루틴까지 매일 쓰는 1인칭 생활밀착 표현",
        "badge": "EN·日·中",
        "parts": [
            ("kelly0_p01", "01", "Ep 01 · 모닝루틴 영어표현",           "기상, 스트레칭, 아침 식사 & 하루 시작 루틴"),
            ("kelly0_p06", "06", "Ep 06 · 저녁 루틴 영어",              "퇴근 후 휴식, 저녁 시간 보내기 & 취침 준비"),
            ("kelly0_p11", "11", "Ep 11 · 주말 영어 루틴",              "여유로운 주말 아침부터 외출·취미까지"),
            ("kelly0_p12", "12", "Ep 12 · 출근 영어 루틴",              "바쁜 평일 아침 출근 준비와 직장인 하루"),
            ("kelly0_p15", "15", "Ep 15 · 불금 불토 주말 루틴",         "금요일 밤과 토요일을 즐기는 리얼 표현"),
            ("kelly0_p16", "16", "Ep 16 · 완벽한 하루 영어로 말해보기", "아침부터 밤까지 알찬 하루 일과 총정리"),
            ("kelly0_p18", "18", "Ep 18 · 뷰티 루틴 영어",              "세안, 스킨케어, 메이크업 & 셀프케어 표현"),
            ("kelly3_p04", "34", "Ep 34 · 겨울날 루틴 영어",            "추운 겨울날의 포근한 집콕·외출 일상 루틴"),
            ("kelly_p02",  "42", "Ep 42 · 다이어트 루틴 영어",          "75 하드 챌린지, 홈트, 건강 스무디 & 식단 관리"),
            ("kelly_p07",  "47", "Ep 47 · 부산 뉴 모닝루틴",            "침대 정리, 치실·전동칫솔·가글 & 아침 준비"),
            ("kelly_p08",  "48", "Ep 48 · 부산 뉴 주말루틴",            "부산에서의 여유로운 주말 외출, 브런치 & 산책"),
            ("kelly_p09",  "49", "Ep 49 · 부산 뉴 출근루틴",            "비즈니스 이메일 작성, 화상 미팅 & 출근 일과"),
            ("kelly_p10",  "50", "Ep 50 · 부산 뉴 저녁루틴",            "된장찌개 요리, 설거지, 나이트 스킨케어 & 저널"),
            ("kelly2_p06", "76", "Ep 76 · 미국인의 월요일 루틴",        "미국 현지에서 보내는 활기찬 월요일 하루"),
        ],
    },
    {
        "id": "vlog_shop",
        "category": "vlog",
        "icon": "買",
        "name": "주문 & 쇼핑 (카페·식당·드라이브스루·마트·미용실)",
        "desc": "스타벅스·서브웨이·드라이브스루 실전 주문부터 마트 장보기, 백화점 쇼핑, 미용실, 맛집 먹방까지",
        "badge": "EN·日·中",
        "parts": [
            ("kelly0_p03", "03", "Ep 03 · 장보기 영어표현",                     "마트에서 식재료 고르고 계산하는 필수 표현"),
            ("kelly0_p04", "04", "Ep 04 · 카페 영어표현",                       "커피·음료 커스텀 주문과 테이크아웃 회화"),
            ("kelly0_p07", "07", "Ep 07 · 식당 영어",                           "식당 입장, 메뉴 추천, 주문 & 계산 실전"),
            ("kelly0_p08", "08", "Ep 08 · 백화점 쇼핑 영어표현",                "옷·소품 구경, 사이즈 문의 & 피팅룸 표현"),
            ("kelly0_p10", "10", "Ep 10 · 미용실 영어",                         "원하는 머리 스타일 설명과 헤어샵 스몰톡"),
            ("kelly0_p21", "21", "Ep 21 · 스타벅스·치폴레·서브웨이 주문하기",   "미국 3대 프랜차이즈 실전 커스텀 주문 정복"),
            ("kelly0_p26", "26", "Ep 26 · 뉴욕 꼭 먹어야 하는 음식 TOP 5",      "뉴욕 대표 맛집 투어와 생생한 맛 표현"),
            ("kelly0_p27", "27", "Ep 27 · 월마트 장보기 영어",                  "미국 대형마트 월마트 코너별 쇼핑 & 셀프계산"),
            ("kelly3_p01", "31", "Ep 31 · 미국 드라이브스루 주문하기",          "맥도날드·스타벅스·타코벨·판다·웬디스 도장깨기"),
            ("kelly3_p03", "33", "Ep 33 · 뉴욕 한식당 주문 영어",               "뉴욕 한식당에서 메뉴 소개하고 주문하기"),
            ("kelly_p04",  "44", "Ep 44 · 구독자 투표 카페 투어",               "투표로 정한 핫플 카페·디저트·거리 산책"),
            ("kelly2_p07", "77", "Ep 77 · 일주일 한식 먹방 챌린지",             "다양한 한식 메뉴 도전과 풍부한 식감·맛 묘사"),
        ],
    },
    {
        "id": "vlog_life",
        "category": "vlog",
        "icon": "楽",
        "name": "일상 외출 & 이벤트 (한강·운동·병원·운전·명절·파티)",
        "desc": "한강 피크닉, 헬스장, 전시회, 병원, 미국 운전, 인턴 체험, 야구·미식축구 직관, 생일·명절·크리스마스까지",
        "badge": "EN·日·中",
        "parts": [
            ("kelly0_p02", "02", "Ep 02 · 헬스장 영어표현",                 "운동 기구 사용, 세트·횟수 & 운동 루틴 묘사"),
            ("kelly0_p05", "05", "Ep 05 · 페스티벌 영어표현",               "야외 음악 페스티벌과 현장 분위기 즐기기"),
            ("kelly0_p09", "09", "Ep 09 · 전시회 영어",                     "미술관·전시회 관람과 작품 감상 나누기"),
            ("kelly0_p13", "13", "Ep 13 · 명절 영어 표현",                  "한국 명절 풍경과 가족 모임 영어로 소개하기"),
            ("kelly0_p14", "14", "Ep 14 · 생일날 에피소드 영어 표현",       "생일 축하, 선물, 케이크 & 친구들과의 하루"),
            ("kelly0_p20", "20", "Ep 20 · 미국집 크리스마스 쿠키 만들기",   "홈베이킹 재료 손질과 쿠키 굽기 과정 묘사"),
            ("kelly0_p22", "22", "Ep 22 · 땡스기빙데이 영어",               "미국 추수감사절 가족 만찬과 일상 대화"),
            ("kelly0_p23", "23", "Ep 23 · 미국 운전 영어",                  "주유소, 고속도로, 주차 & 미국 실전 운전 표현"),
            ("kelly0_p25", "25", "Ep 25 · 병원 영어",                       "병원 예약·접수, 증상 설명 & 진료 실전 영어"),
            ("kelly0_p29", "29", "Ep 29 · 미국인들의 크리스마스 보내는 법", "크리스마스 이브·당일 선물 개봉과 가족 문화"),
            ("kelly0_p30", "30", "Ep 30 · 미국인들의 새해 보내는 법",       "연말 카운트다운과 새해 다짐(Resolution) 표현"),
            ("kelly3_p05", "35", "Ep 35 · 미국 겨울 축제",                  "미국 현지 겨울 빛 축제 구경과 겨울 간식"),
            ("kelly3_p06", "36", "Ep 36 · 미국 미식 축구 경기",             "미식축구 경기장 직관, 응원 & 현장 분위기"),
            ("kelly3_p07", "37", "Ep 37 · 어버이날 부산 브이로그",          "어버이날 부모님과 함께한 부산 나들이"),
            ("kelly_p01",  "41", "Ep 41 · 주말 한강 브이로그",              "버스 탑승, 한강 텐트 대여, 한강 라면 & 치맥"),
            ("kelly_p03",  "43", "Ep 43 · 오징어 게임 테마 브이로그",       "팝업 체험존 게임 도전과 친구들과의 리액션"),
            ("kelly_p06",  "46", "Ep 46 · 부산 이사 브이로그",              "포장이사 짐 정리, 이동 & 부산 새집 언박싱"),
            ("kelly2_p03", "73", "Ep 73 · 미국 회사 인턴 브이로그",         "실리콘밸리 IT 스타트업 일일 인턴십 체험"),
            ("kelly2_p04", "74", "Ep 74 · 미국 야구경기 브이로그",          "메이저리그 야구장 직관과 구장 먹거리"),
            ("kelly2_p05", "75", "Ep 75 · 브라이덜 파티 브이로그",          "절친 브라이덜 샤워 파티 준비와 축사·수다"),
        ],
    },
    {
        "id": "vlog_travel",
        "category": "vlog",
        "icon": "旅",
        "name": "국내외 여행 (공항·비행기·뉴욕·샌프란·베가스·도쿄)",
        "desc": "공항 출국·환승부터 뉴욕·샌프란시스코·라스베가스·그랜드캐니언·통나무집·도쿄·서울 투어까지 실전 여행 브이로그",
        "badge": "EN·日·中",
        "parts": [
            ("kelly0_p17", "17", "Ep 17 · 코리아 버킷리스트 영어 표현",     "외국인 시선으로 소개하는 한국 필수 여행 코스"),
            ("kelly0_p19", "19", "Ep 19 · 공항·비행기 영어 표현",           "체크인, 수하물, 보안검색 & 기내 필수 표현"),
            ("kelly0_p24", "24", "Ep 24 · 가족 여행 영어",                  "가족과 함께 떠나는 여행 준비와 숙소·관광"),
            ("kelly0_p28", "28", "Ep 28 · 뉴욕 크리스마스 필수 코스 여행",  "연말 화려한 뉴욕 거리·명소 투어 브이로그"),
            ("kelly3_p02", "32", "Ep 32 · 뉴욕 여행 영어표현",              "베이글·전망대·카츠델리·덤보·브루클린 브리지"),
            ("kelly3_p08", "38", "Ep 38 · 미국 통나무집 브이로그",          "숲속 통나무집 힐링 여행, 벽난로 & 바비큐"),
            ("kelly3_p09", "39", "Ep 39 · 라스베가스 여행 브이로그",        "호텔 스트립, 오메가마트, 윈 뷔페 & 스피어 공연"),
            ("kelly3_p10", "40", "Ep 40 · 그랜드캐니언 헬기 투어",          "후버댐 경유, 헬기 탑승 & 그랜드캐니언 절경"),
            ("kelly_p05",  "45", "Ep 45 · 서울대 투어 & 인터뷰",            "서울대 캠퍼스 탐방과 재학생 영어 인터뷰"),
            ("kelly2_p01", "71", "Ep 71 · 24시간 여행 브이로그",            "밤샘 짐 싸기, KTX·공항버스, 시애틀 환승·우버"),
            ("kelly2_p02", "72", "Ep 72 · 샌프란시스코 여행",               "웨이모 무인택시, 금문교, 클램차우더 & 케이블카"),
            ("kelly2_p08", "78", "Ep 78 · 도쿄 여행 브이로그",              "츠키지 시장, 아사쿠사, 하라주쿠, 시부야 & 돈키호테"),
            ("kelly2_p09", "79", "Ep 79 · 도쿄 로컬 추천 여행",             "전망대, 아사쿠사 노포, 긴자 커피 & 로컬 바"),
        ],
    },
]

INTERN_PART_META = [
    ("part1",  "01", "Part 1 · 오프닝과 시니어 인턴 지원", "#001~#100 · 은퇴 생활, 전단지, 영상 자소서, 줄스 첫 등장"),
    ("part2",  "02", "Part 2 · 면접과 첫 출근",             "#101~#200 · 면접 통과, ATF 오피스 투어, 줄스와의 첫 면담"),
    ("part3",  "03", "Part 3 · 인턴 적응기와 동료들",       "#201~#300 · 베키·데이비스·제이슨, 첫 업무와 운전기사 교체"),
    ("part4",  "04", "Part 4 · 줄스의 운전기사가 되다",     "#301~#400 · 출퇴근 대화, 피오나와의 만남, 밤늦은 사무실"),
    ("part5",  "05", "Part 5 · 가까워지는 벤과 줄스",       "#401~#500 · 야근 피자, 페이스북 가입, 줄스의 고민"),
    ("part6",  "06", "Part 6 · 가정과 일 사이의 갈등",      "#501~#600 · CEO 영입 압박, 맷과 딸 페이지, 엄마 이메일 소동"),
    ("part7",  "07", "Part 7 · 이메일 삭제 대작전",         "#601~#700 · 집 침입 소동, 맷의 비밀 발견, 벤의 고민"),
    ("part8",  "08", "Part 8 · 샌프란시스코 출장",          "#701~#800 · CEO 면접 출장, 호텔 방의 진심 어린 대화"),
    ("part9",  "09", "Part 9 · 흔들리는 마음과 결단",       "#801~#900 · 줄스의 선택, 벤의 조언, 가족을 지키려는 고민"),
    ("part10", "10", "Part 10 · 진심과 해피엔딩",           "#901~#1001 · 맷의 사과, CEO 결심, 공원의 태극권 엔딩"),
]


def intern_part_for_ep(ep_num: int) -> str:
    idx = min(9, max(0, (ep_num - 1) // 100))
    return INTERN_PART_META[idx][0]


def ep_sort_key(path: Path):
    m = re.search(r"(\d+)$", path.stem)
    return int(m.group(1)) if m else 0


def make_trilingual_lesson(sc: dict, movie_name: str):
    langs = sc.get("langs") or {}
    if not langs:
        return None
    first_lang = next(iter(langs.values()))
    lines = first_lang.get("lines") or []
    if not lines:
        return None
    lang_tags = [lbl for k, lbl in (("en", "EN"), ("ja", "日"), ("zh", "中")) if k in langs]
    dur_s = first_lang.get("audioDuration") or 0
    dur_str = f" · {int(dur_s // 60)}:{int(dur_s % 60):02d}" if dur_s >= 30 else ""
    return {
        "id": sc["id"],
        "group": sc["part"],
        "movie": movie_name,
        "title": sc["title"],
        "desc": sc.get("desc") or lines[0].get("ko", "")[:55],
        "durationText": f"{len(lines)}문장{dur_str} · {'·'.join(lang_tags)}",
    }


def main():
    movies = []
    groups = []
    lessons = []
    used_cats = set()

    # 1) 생활영어 (오리지널 4대 시리즈)
    for s in DAILY_SERIES_META:
        sid = s["id"]
        files = sorted(DATA_DIR.glob(f"{sid}_*.json"), key=ep_sort_key)
        if not files:
            continue
        used_parts = {}
        for f in files:
            sc = json.loads(f.read_text(encoding="utf-8"))
            sc.setdefault("part", f"{sid}_s1")
            les = make_trilingual_lesson(sc, s["name"])
            if not les:
                continue
            used_parts[sc["part"]] = True
            lessons.append(les)
        if used_parts:
            used_cats.add("daily")
            movies.append({
                "id": sid,
                "category": "daily",
                "icon": s["icon"],
                "name": s["name"],
                "desc": s["desc"],
                "badge": s["badge"],
            })
            for pid, (icon, pname, pdesc) in s["parts"].items():
                if pid in used_parts:
                    groups.append({"id": pid, "movie": sid, "icon": icon, "name": pname, "desc": pdesc})

    # 2) 캘리쌤 브이로그 (kelly0, kelly, kelly2, kelly3 전체를 part ID 기준으로 로드 후 4대 테마에 배치)
    vlog_by_part = {}
    for prefix in ("kelly0", "kelly", "kelly2", "kelly3"):
        for f in sorted(DATA_DIR.glob(f"{prefix}_*.json"), key=ep_sort_key):
            sc = json.loads(f.read_text(encoding="utf-8"))
            pid = sc.get("part")
            if pid:
                vlog_by_part.setdefault(pid, []).append(sc)

    for theme in VLOG_THEMES_META:
        tid = theme["id"]
        added_groups = []
        for pid, icon, pname, pdesc in theme["parts"]:
            part_scenes = vlog_by_part.get(pid) or []
            part_lessons = []
            for sc in part_scenes:
                les = make_trilingual_lesson(sc, theme["name"])
                if les:
                    part_lessons.append(les)
            if part_lessons:
                added_groups.append({"id": pid, "movie": tid, "icon": icon, "name": pname, "desc": pdesc})
                lessons.extend(part_lessons)
        if added_groups:
            used_cats.add("vlog")
            movies.append({
                "id": tid,
                "category": "vlog",
                "icon": theme["icon"],
                "name": theme["name"],
                "desc": theme["desc"],
                "badge": theme["badge"],
            })
            groups.extend(added_groups)

    # 3) 영화 쉐도잉 — 기존 인턴(The Intern)
    intern_files = sorted(DATA_DIR.glob("intern_*.json"), key=ep_sort_key)
    used_intern_parts = set()
    for f in intern_files:
        sc = json.loads(f.read_text(encoding="utf-8"))
        lines = sc.get("lines", [])
        if not lines:
            continue
        eps = [int(m.group(1)) for ln in lines for m in [re.search(r"(\d+)", str(ln.get("ep", "")))] if m]
        first_ep = min(eps) if eps else 1
        last_ep = max(eps) if eps else first_ep
        grp = intern_part_for_ep(first_ep)
        used_intern_parts.add(grp)
        ep_str = f"#{first_ep:03d}~#{last_ep:03d}" if last_ep >= 100 else f"#{first_ep:02d}~#{last_ep:02d}"
        lessons.append({
            "id": sc["id"],
            "group": grp,
            "movie": sc.get("movie", "인턴 (The Intern)"),
            "title": sc["title"],
            "desc": sc.get("desc") or f"{lines[0]['ko'][:48]}",
            "durationText": f"{len(lines)}문장 · {ep_str}",
        })

    if used_intern_parts:
        used_cats.add("cinema")
        movies.append({
            "id": "intern",
            "category": "cinema",
            "icon": "映",
            "name": "인턴 (The Intern)",
            "desc": "오피스 영어 · 자연스러운 일상 회화 (100LS 시리즈 #001~#370)",
            "badge": "EN",
        })
        for gid, icon, name, desc in INTERN_PART_META:
            if gid in used_intern_parts:
                groups.append({"id": gid, "movie": "intern", "icon": icon, "name": name, "desc": desc})

    categories = [c for c in CATEGORIES_META if c["id"] in used_cats]
    catalog = {"categories": categories, "movies": movies, "groups": groups, "lessons": lessons}
    LESSONS_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Update sw.js: bump shell version & keep core app shell lean
    if SW_PATH.exists():
        sw = SW_PATH.read_text(encoding="utf-8")
        sw = re.sub(r"lb-shell-v(\d+)", lambda m: f"lb-shell-v{int(m.group(1)) + 1}", sw, count=1)
        sw = re.sub(
            r"const FILES = \[.*?\];",
            "const FILES = [\n  './',\n  'index.html',\n  'app.js',\n  'manifest.json',\n  'icon-192.png',\n  'icon-512.png',\n  'apple-touch-icon.png',\n  'data/lessons.json'\n];",
            sw,
            flags=re.S,
        )
        SW_PATH.write_text(sw, encoding="utf-8")

    print(f"Rebuilt catalog: {len(categories)} categories, {len(movies)} series/themes, {len(groups)} parts/episodes, {len(lessons)} scenes.")


if __name__ == "__main__":
    main()
