"""从维基文库获取《祝福》原文，转为简体并按段落编号保存。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import requests
from opencc import OpenCC


ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "data" / "source"
API_URL = "https://zh.wikisource.org/w/api.php"
PAGE_TITLE = "祝福"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    response = requests.get(
        API_URL,
        params={
            "action": "query",
            "prop": "extracts",
            "explaintext": 1,
            "titles": PAGE_TITLE,
            "format": "json",
        },
        headers={"User-Agent": "kg-homework/1.0 (course assignment)"},
        timeout=60,
    )
    response.raise_for_status()
    pages = response.json()["query"]["pages"]
    page = next(iter(pages.values()))
    raw = page["extract"]
    simplified = OpenCC("tw2sp").convert(raw)
    for old, new in {
        "甚么": "什么",
        "祇得": "只得",
        "祇是": "只是",
        "祇有": "只有",
        "祇管": "只管",
        "擡": "抬",
        "扎著": "扎着",
        "四婢": "四婶",
        "贺家坳": "贺家墺",
        "桂着": "挂着",
        "踌踌": "踌躇",
    }.items():
        simplified = simplified.replace(old, new)

    paragraphs = [line.strip() for line in simplified.splitlines() if line.strip()]
    # 去掉维基文库导出时可能附带的标题行
    if paragraphs and paragraphs[0].strip() == "祝福":
        paragraphs = paragraphs[1:]

    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    (SOURCE_DIR / "祝福.txt").write_text("\n\n".join(paragraphs) + "\n", encoding="utf-8")
    payload = {
        "title": "祝福",
        "author": "鲁迅",
        "source_url": "https://zh.wikisource.org/wiki/祝福",
        "source_api": API_URL,
        "license_note": "鲁迅 1936 年逝世；维基文库标注为公有领域。",
        "conversion": "OpenCC tw2sp（繁体转简体，含常见异体词替换）",
        "paragraph_count": len(paragraphs),
        "paragraphs": [
            {"id": f"P{i:03d}", "text": text}
            for i, text in enumerate(paragraphs, start=1)
        ],
    }
    (SOURCE_DIR / "祝福_paragraphs.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"已保存 {len(paragraphs)} 段，{sum(len(p) for p in paragraphs)} 字。")
    print("前两段：")
    for p in paragraphs[:2]:
        print(p[:120] + ("..." if len(p) > 120 else ""))


if __name__ == "__main__":
    main()
