#!/usr/bin/env python3
"""
data/*.json 전체를 스캔해 4개 오리지널 3개국어 시리즈(startup/soho/soundlab/traveler)와
기존 인턴(intern) 시리즈를 통합한 data/lessons.json 및 sw.js를 자동 갱신합니다.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LESSONS_PATH = DATA_DIR / "lessons.json"
SW_PATH = ROOT / "sw.js"

SERIES_META = [
    {
        "id": "startup",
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
        "icon": "旅",
        "name": "해외 출장 & 여행 돌발상황 (Global Traveler)",
        "desc": "실전 서바이벌 50문장 풀에피소드 · EN 뉴욕·런던 / 日 도쿄·오사카·교토 / 中 광저우·쑤저우·상하이 현지화",
        "badge": "EN·日·中",
        "parts": {
            "traveler_s1": ("S1", "Season 1 · 공항부터 병원까지 필수 5대 돌발상황", "1~5화(화당 50문장) · 입국·수하물 분실, 호텔 객실 교체, 식당 컴플레인, 렌터카 긴급지원, 현지 약국·병원"),
            "traveler_s2": ("S2", "Season 2 · 비즈니스 출장 & 장기 체류", "6~10화 · 환승 지연, 현지 교통, 업무 네트워킹"),
        },
    },
    {
        "id": "kelly",
        "icon": "日",
        "name": "캘리쌤 브이로그 영어 (일상 쉐도잉)",
        "desc": "유튜브 일상 브이로그 10편 전 문장 (2시간 30분) · 한강·다이어트·카페·모닝·출근·저녁 루틴 3개국어 + 🎬 원음 연동",
        "badge": "EN·日·中",
        "parts": {
            "kelly_p01": ("01", "Part 1 · 주말 한강 브이로그",           "00:00~14:08 · 늦잠, 버스 환승, 한강 텐트 대여 & 피크닉"),
            "kelly_p02": ("02", "Part 2 · 다이어트 루틴 영어",          "14:08~36:42 · 건강한 식단, 요리, 홈트 & 생활 습관"),
            "kelly_p03": ("03", "Part 3 · 오징어 게임 테마 브이로그",   "36:42~56:54 · 팝업 체험, 간식, 친구와의 대화"),
            "kelly_p04": ("04", "Part 4 · 구독자 투표 카페 투어",       "56:54~1:13:22 · 카페 주문, 디저트, 거리 산책"),
            "kelly_p05": ("05", "Part 5 · 서울대 투어 & 인터뷰",        "1:13:22~1:24:27 · 캠퍼스 투어 & 학생 인터뷰"),
            "kelly_p06": ("06", "Part 6 · 부산 이사 브이로그",          "1:24:27~1:31:25 · 짐 정리, 이사 당일 & 새 집 소개"),
            "kelly_p07": ("07", "Part 7 · 부산 뉴 모닝루틴",            "1:31:25~1:42:44 · 기상, 침대 정리, 치실·양치, 아침 준비"),
            "kelly_p08": ("08", "Part 8 · 부산 뉴 주말루틴",            "1:42:44~1:55:27 · 여유로운 주말 외출, 브런치 & 산책"),
            "kelly_p09": ("09", "Part 9 · 부산 뉴 출근루틴",            "1:55:27~2:13:01 · 출근 준비, 대중교통, 오전 업무"),
            "kelly_p10": ("10", "Part 10 · 부산 뉴 저녁루틴",           "2:13:01~2:30:35 · 퇴근, 저녁 식사, 샤워 & 취침 루틴"),
        },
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


def main():
    movies = []
    groups = []
    lessons = []

    # 1) 4개 오리지널 3개국어 시리즈
    for s in SERIES_META:
        sid = s["id"]
        files = sorted(DATA_DIR.glob(f"{sid}_*.json"), key=ep_sort_key)
        if not files:
            continue
        used_parts = {}
        for f in files:
            sc = json.loads(f.read_text(encoding="utf-8"))
            langs = sc.get("langs") or {}
            if not langs:
                continue
            first_lang = next(iter(langs.values()))
            lines = first_lang.get("lines") or []
            if not lines:
                continue
            part_id = sc.get("part") or f"{sid}_s1"
            used_parts[part_id] = True
            lang_tags = [lbl for k, lbl in (("en", "EN"), ("ja", "日"), ("zh", "中")) if k in langs]
            dur_s = first_lang.get("audioDuration") or 0
            dur_str = f" · {int(dur_s // 60)}:{int(dur_s % 60):02d}" if dur_s >= 30 else ""
            lessons.append({
                "id": sc["id"],
                "group": part_id,
                "movie": s["name"],
                "title": sc["title"],
                "desc": sc.get("desc") or lines[0].get("ko", "")[:55],
                "durationText": f"{len(lines)}문장{dur_str} · {'·'.join(lang_tags)}",
            })
        if used_parts:
            movies.append({
                "id": sid,
                "icon": s["icon"],
                "name": s["name"],
                "desc": s["desc"],
                "badge": s["badge"],
            })
            for pid, (icon, pname, pdesc) in s["parts"].items():
                if pid in used_parts:
                    groups.append({"id": pid, "movie": sid, "icon": icon, "name": pname, "desc": pdesc})
            for pid in used_parts:
                if pid not in s["parts"]:
                    groups.append({"id": pid, "movie": sid, "icon": "S", "name": pid, "desc": ""})

    # 2) 기존 인턴(The Intern) 시리즈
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
        movies.append({
            "id": "intern",
            "icon": "映",
            "name": "인턴 (The Intern)",
            "desc": "오피스 영어 · 자연스러운 일상 회화 (100LS 시리즈 #001~#370)",
            "badge": "EN",
        })
        for gid, icon, name, desc in INTERN_PART_META:
            if gid in used_intern_parts:
                groups.append({"id": gid, "movie": "intern", "icon": icon, "name": name, "desc": desc})

    catalog = {"movies": movies, "groups": groups, "lessons": lessons}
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

    print(f"Rebuilt catalog: {len(movies)} series, {len(groups)} parts/seasons, {len(lessons)} scenes.")


if __name__ == "__main__":
    main()
