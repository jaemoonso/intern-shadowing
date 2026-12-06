#!/usr/bin/env python3
"""앱 내 전체 245개 씬(EN/JA/ZH)에서 등장 빈도순 고유 단어를 추출합니다."""
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_PATH = ROOT / "scripts" / "cache_vocab_freq.json"

en_cnt = Counter()
ja_cnt = Counter()
zh_cnt = Counter()

# 간단한 일본어/중국어 어휘 패턴 추출용 (2~5글자 한자어, 히라가나/가타카나 단어)
JA_RE = re.compile(r"[\u30A0-\u30FFー]{2,}|[\u4E00-\u9FFF]+[\u3040-\u309F]{0,3}|[\u3040-\u309F]{2,6}")
ZH_RE = re.compile(r"[\u4E00-\u9FFF]{1,4}")

for f in sorted(DATA_DIR.glob("*.json")):
    if f.name == "lessons.json" or f.name.startswith("dict_"):
        continue
    sc = json.loads(f.read_text(encoding="utf-8"))
    if sc.get("langs"):
        for ln in sc["langs"].get("en", {}).get("lines", []):
            for w in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", ln.get("text", "")):
                en_cnt[w.lower()] += 1
        for ln in sc["langs"].get("ja", {}).get("lines", []):
            for w in JA_RE.findall(ln.get("text", "")):
                ja_cnt[w] += 1
        for ln in sc["langs"].get("zh", {}).get("lines", []):
            # 중국어는 Edge WordBoundary 대신 구두점 분리 후 2~3자 빈출 + 병음 기반이나 문장 전체는 뒤에서 세그먼트화
            tx = ln.get("text", "")
            for seg in re.findall(r"[\u4E00-\u9FFF]+", tx):
                zh_cnt[seg] += 1
    else:
        for ln in sc.get("lines", []):
            for w in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", ln.get("en", "")):
                en_cnt[w.lower()] += 1

print(f"Unique EN words: {len(en_cnt)} (top 20: {en_cnt.most_common(10)})")
print(f"Unique JA chunks: {len(ja_cnt)}")
print(f"Unique ZH clauses: {len(zh_cnt)}")

OUT_PATH.write_text(
    json.dumps(
        {
            "en": [w for w, _ in en_cnt.most_common()],
            "ja": [w for w, _ in ja_cnt.most_common(4500)],
        },
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf-8",
)
