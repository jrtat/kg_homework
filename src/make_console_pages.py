"""把实际运行保存下来的 stdout 原样排版成可截图的本地页面。"""

from __future__ import annotations

import html
import sys
from pathlib import Path

from config import OUTPUT_DIR, ROOT


EVIDENCE_DIR = ROOT / "evidence"


def page(title: str, subtitle: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 28px 34px; background: #eef2f6;
    font-family: "Microsoft YaHei", "Segoe UI", sans-serif; color: #1f2937;
  }}
  .window {{
    max-width: 1240px; margin: 0 auto; background: #ffffff;
    border: 1px solid #cbd5e1; border-radius: 10px; overflow: hidden;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.10);
  }}
  .bar {{
    display: flex; align-items: center; gap: 10px; padding: 12px 18px;
    background: #1f2937; color: #f8fafc; font-size: 15px;
  }}
  .dot {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; }}
  .red {{ background: #fb7185; }} .yellow {{ background: #fbbf24; }} .green {{ background: #34d399; }}
  .title {{ margin-left: 8px; font-weight: 600; }}
  .subtitle {{ padding: 10px 20px; background: #f8fafc; color: #475569; font-size: 14px; border-bottom: 1px solid #e2e8f0; }}
  pre {{
    margin: 0; padding: 20px 24px; white-space: pre-wrap; word-break: break-word;
    font-family: Consolas, "Cascadia Mono", "Microsoft YaHei", monospace;
    font-size: 15px; line-height: 1.55; color: #111827; background: #ffffff;
  }}
</style>
</head>
<body>
  <div class="window">
    <div class="bar"><span class="dot red"></span><span class="dot yellow"></span><span class="dot green"></span><span class="title">{html.escape(title)}</span></div>
    <div class="subtitle">{html.escape(subtitle)}</div>
    <pre>{html.escape(body)}</pre>
  </div>
</body>
</html>
"""


def read_text(name: str) -> str:
    raw = (OUTPUT_DIR / name).read_bytes()
    if raw.startswith(b"\xff\xfe"):
        text = raw.decode("utf-16")
    else:
        text = raw.decode("utf-8-sig")
    return text.strip()


def compact(text: str) -> str:
    """去掉 PowerShell 输出中的多余空行，保留每一行实际输出内容。"""
    return "\n".join(line.rstrip() for line in text.splitlines() if line.strip())


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    (EVIDENCE_DIR / "a1_llm_extraction.html").write_text(
        page(
            "作业一：GraphRAG + dots3-note-prev 原始抽取输出",
            "实际运行 stdout 原样保存；命令：python src/extract_kg.py",
            compact(read_text("a1_llm_extraction_console.txt")),
        ),
        encoding="utf-8",
    )

    a1_body = compact(read_text("a1_load_console.txt")) + "\n\n" + compact(read_text("a1_check_console.txt"))
    (EVIDENCE_DIR / "a1_console.html").write_text(
        page(
            "作业一：《祝福》图谱导入与检查脚本运行输出",
            "实际运行 stdout 原样保存；命令：python src/load_kg.py --reset；python src/check_kg.py",
            a1_body,
        ),
        encoding="utf-8",
    )

    a2_body = compact(read_text("a2_console.txt"))
    marker = "派生关系："
    if marker not in a2_body:
        raise ValueError("a2_console.txt 中找不到结果分界标记")
    before, after = a2_body.split(marker, 1)
    after = marker + after
    (EVIDENCE_DIR / "a2_console_iterations.html").write_text(
        page(
            "作业二：推理规则与迭代过程",
            "实际运行 stdout 节选；命令：python src/reason.py",
            before.strip(),
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "a2_console_results.html").write_text(
        page(
            "作业二：派生关系与结果样例",
            "实际运行 stdout 节选；命令：python src/reason.py",
            after.strip(),
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "a2_verify_console.html").write_text(
        page(
            "作业二：独立校验输出",
            "实际运行 stdout 原样保存；命令：python src/verify.py",
            compact(read_text("a2_verify_console.txt")),
        ),
        encoding="utf-8",
    )
    print("控制台输出页面已生成：", EVIDENCE_DIR)


if __name__ == "__main__":
    main()
