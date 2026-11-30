#!/usr/bin/env python3
"""
data/intern_*.json 전체를 스캔해 data/lessons.json (Part 1 ~ Part 10 계층) 및 sw.js를 자동 갱신합니다.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LESSONS_PATH = DATA_DIR / "lessons.json"
SW_PATH = ROOT / "sw.js"

PART_META = [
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


def part_for_ep(ep_num: int) -> str:
    idx = min(9, max(0, (ep_num - 1) // 100))
    return PART_META[idx][0]


def main():
    files = sorted(DATA_DIR.glob("intern_*.json"), key=lambda x: int(re.search(r"(\d+)", x.stem).group(1)))
    lessons = []
    used_parts = set()

    for f in files:
        sc = json.loads(f.read_text(encoding="utf-8"))
        lines = sc.get("lines", [])
        if not lines:
            continue
        eps = []
        for ln in lines:
            m = re.search(r"(\d+)", str(ln.get("ep", "")))
            if m:
                eps.append(int(m.group(1)))
        first_ep = min(eps) if eps else 1
        last_ep = max(eps) if eps else first_ep
        grp = part_for_ep(first_ep)
        used_parts.add(grp)

        ep_str = f"#{first_ep:03d}~#{last_ep:03d}" if last_ep >= 100 else f"#{first_ep:02d}~#{last_ep:02d}"
        lessons.append({
            "id": sc["id"],
            "group": grp,
            "movie": sc.get("movie", "인턴 (The Intern)"),
            "title": sc["title"],
            "desc": sc.get("desc") or f"{lines[0]['ko'][:48]}",
            "durationText": f"{len(lines)}문장 · {ep_str}"
        })

    movies = [
        {
            "id": "intern",
            "icon": "映",
            "name": "인턴 (The Intern)",
            "desc": "오피스 영어 · 자연스러운 일상 회화 (100LS 시리즈)"
        }
    ]
    groups = [
        {"id": gid, "movie": "intern", "icon": icon, "name": name, "desc": desc}
        for gid, icon, name, desc in PART_META
        if gid in used_parts
    ]

    catalog = {"movies": movies, "groups": groups, "lessons": lessons}
    LESSONS_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Update sw.js: bump shell version & keep core app shell in precache (lesson JSONs cached dynamically on fetch)
    if SW_PATH.exists():
        sw = SW_PATH.read_text(encoding="utf-8")
        sw = re.sub(r"lb-shell-v(\d+)", lambda m: f"lb-shell-v{int(m.group(1)) + 1}", sw, count=1)
        # Keep FILES lean (app shell + lessons.json) so installing 100 scenes doesn't stall SW install!
        sw = re.sub(
            r"const FILES = \[.*?\];",
            "const FILES = [\n  './',\n  'index.html',\n  'app.js',\n  'manifest.json',\n  'icon-192.png',\n  'icon-512.png',\n  'apple-touch-icon.png',\n  'data/lessons.json'\n];",
            sw,
            flags=re.S
        )
        SW_PATH.write_text(sw, encoding="utf-8")

    print(f"Rebuilt catalog: {len(groups)} parts, {len(lessons)} scenes.")


if __name__ == "__main__":
    main()
