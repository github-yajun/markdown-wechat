#!/usr/bin/env python3
"""把微信聊天记录文本解析成结构化 JSON，供生成 Markdown 纪要使用。

支持的输入格式：
  1) 块格式（微信 Windows/手机导出最常见）:
         昵称
         2026年11月16日 17:25
         消息正文
  2) 块格式（仅时间，日期缺失）:
         昵称
         17:25
         消息正文
  3) 昵称与时间同一行:
         昵称 2026年11月16日 17:25
         消息正文
  4) 单行格式:
         [2026-11-16 17:25] 昵称: 消息正文

用法:
    python3 parse_wechat.py <chat.txt> [--out parsed.json]

输出（stdout 为 JSON，概览打到 stderr）:
    date_range / participants / messages / tables / attachments / stats
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FULL_DT = re.compile(
    r"^(?P<date>\d{4}\s*[年./-]\s*\d{1,2}\s*[月./-]\s*\d{1,2}\s*日?)"
    r"(?:\s+|(?=\d{1,2}:))(?P<hh>\d{1,2}):(?P<mm>\d{2})(?::\d{2})?$"
)
TIME_ONLY = re.compile(r"^(?P<hh>\d{1,2}):(?P<mm>\d{2})(?::\d{2})?$")
INLINE = re.compile(
    r"^(?P<speaker>\S{1,24})\s+"
    r"(?P<date>\d{4}\s*[年./-]\s*\d{1,2}\s*[月./-]\s*\d{1,2}\s*日?)\s+"
    r"(?P<hh>\d{1,2}):(?P<mm>\d{2})(?::\d{2})?$"
)
ONE_LINE = re.compile(
    r"^\[?(?P<date>\d{4}[-/年.]\d{1,2}[-/月.]\d{1,2}日?)\s+"
    r"(?P<hh>\d{1,2}):(?P<mm>\d{2})(?::\d{2})?"
    r"\]?\s*(?P<speaker>[^:：]{1,24})[:：]\s*(?P<text>.*)$"
)

MENTION = re.compile(r"@([^\s@,，。；;:：]+)")
PHONE_TAIL = re.compile(r"^(?P<name>.*?)\s*(?P<phone>1[3-9]\d{9})$")
WORK_ORDER = re.compile(r"^[A-Za-z]{1,3}\d{5,}(?:-\d{1,3})?$")
ATTACHMENT = re.compile(
    r"\[(?:图片|视频|文件|语音|链接|动画表情|位置)\]"
    r"|(?:[\w\-]+\.(?:dat|jpe?g|png|gif|webp|bmp|heic|mp4|mov|avi|mp3|amr"
    r"|docx?|xlsx?|pptx?|pdf|zip|rar))",
    re.IGNORECASE,
)
IMAGE_EXT = re.compile(r"\.(?:jpe?g|png|gif|webp|bmp|heic|dat)$", re.IGNORECASE)
PURE_FILENAME = re.compile(
    r"^\S+\.(?:dat|jpe?g|png|gif|webp|bmp|heic|mp4|mov|avi|mp3|amr"
    r"|docx?|xlsx?|pptx?|pdf|zip|rar)$",
    re.IGNORECASE,
)
NOISE = re.compile(r"^\s*(?:@image:|\[图片\]|\[视频\]|\[文件\]|\[语音\]|\[表情\])\s*", re.IGNORECASE)
SYSTEM_HINTS = ("撤回了一条消息", "加入了群聊", "邀请", "修改群名为", "退出了群聊", "拍了拍")


def normalize_date(raw: str | None) -> str | None:
    """'2026年11月16日' -> '2026-11-16'。"""
    if not raw:
        return None
    nums = re.findall(r"\d+", raw)
    if len(nums) < 3:
        return None
    y, m, d = (int(x) for x in nums[:3])
    return f"{y:04d}-{m:02d}-{d:02d}"


def is_time_line(line: str) -> bool:
    s = line.strip()
    return bool(FULL_DT.match(s) or TIME_ONLY.match(s) or INLINE.match(s))


def looks_like_speaker(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 24:
        return False
    if "\t" in s or "@" in s:
        return False
    if re.search(r"[，。！？；,;!?、]", s):
        return False
    if re.search(r"\d{1,2}:\d{2}", s):
        return False
    if is_time_line(s) or ONE_LINE.match(s):
        return False
    return True


def split_mentions(text: str) -> list[dict]:
    out = []
    for raw in MENTION.findall(text):
        m = PHONE_TAIL.match(raw)
        if m and m.group("name"):
            out.append({"name": m.group("name"), "phone": m.group("phone")})
        else:
            out.append({"name": raw, "phone": None})
    return out


def extract_tables(lines: list[str]) -> list[list[str]]:
    rows = []
    for line in lines:
        if "\t" not in line:
            continue
        cells = [c.strip() for c in line.split("\t")]
        cells = [c for c in cells if c != ""]
        if len(cells) >= 2:
            rows.append(cells)
    return rows


def extract_attachments(text: str) -> list[dict]:
    found = []
    for hit in ATTACHMENT.findall(text):
        if isinstance(hit, tuple):
            hit = next((h for h in hit if h), "")
        hit = hit.strip()
        if not hit:
            continue
        is_image = bool(IMAGE_EXT.search(hit)) or hit in ("[图片]", "[动画表情]")
        found.append({"name": hit, "is_image": is_image})
    # 同时出现「[图片]」标记与文件名时，只保留信息更完整的文件名
    has_filename = any(not item["name"].startswith("[") for item in found)
    seen, unique = set(), []
    for item in found:
        if has_filename and item["name"].startswith("["):
            continue
        if item["name"] in seen:
            continue
        seen.add(item["name"])
        unique.append(item)
    return unique


def clean_body(lines: list[str]) -> str:
    kept = []
    for ln in lines:
        if "\t" in ln:
            continue
        stripped = NOISE.sub("", ln).strip()
        if not stripped:
            if not ATTACHMENT.search(ln):
                kept.append("")
            continue
        # 整行只剩附件文件名时，正文留空（附件另行登记）
        if ATTACHMENT.search(ln) and PURE_FILENAME.match(stripped):
            continue
        kept.append(ln.rstrip())
    text = "\n".join(kept).strip()
    text = "\n".join(NOISE.sub("", ln) if ATTACHMENT.search(ln) else ln for ln in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_one_line_mode(lines: list[str]) -> list[dict]:
    messages = []
    for line in lines:
        m = ONE_LINE.match(line.strip())
        if not m:
            continue
        dt = normalize_date(m.group("date"))
        messages.append(
            {
                "speaker": m.group("speaker").strip(),
                "date": dt,
                "time": f"{int(m.group('hh')):02d}:{m.group('mm')}",
                "text": m.group("text").strip(),
                "lines": [m.group("text").strip()],
            }
        )
    return messages


def parse_block_mode(lines: list[str]) -> list[dict]:
    anchors: list[dict] = []
    for idx, line in enumerate(lines):
        s = line.strip()
        m_full = FULL_DT.match(s)
        m_inline = INLINE.match(s)
        if m_full or m_inline:
            m = m_full or m_inline
            anchors.append({"idx": idx, "m": m, "inline": bool(m_inline), "date": m.group("date"), "sidx": None})
        elif TIME_ONLY.match(s):
            anchors.append({"idx": idx, "m": TIME_ONLY.match(s), "inline": False, "date": None, "sidx": None})

    if not anchors:
        return []

    # 发言人位于时间行的上一处非空行（单行格式除外）
    for a in anchors:
        if a["inline"]:
            continue
        for k in range(a["idx"] - 1, max(a["idx"] - 6, -1), -1):
            if not lines[k].strip():
                continue
            if looks_like_speaker(lines[k]):
                a["sidx"] = k
            break

    blocks = []
    for pos, a in enumerate(anchors):
        m = a["m"]
        nxt = anchors[pos + 1] if pos + 1 < len(anchors) else None
        if nxt is None:
            end = len(lines)
        elif nxt["inline"]:
            end = nxt["idx"]
        elif nxt["sidx"] is not None and nxt["sidx"] > a["idx"]:
            end = nxt["sidx"]
        else:
            end = nxt["idx"]

        if a["inline"]:
            speaker = m.group("speaker").strip()
        elif a["sidx"] is not None:
            speaker = lines[a["sidx"]].strip()
        else:
            speaker = "未知"

        blocks.append(
            {
                "speaker": speaker,
                "date": normalize_date(a["date"]),
                "time": f"{int(m.group('hh')):02d}:{m.group('mm')}",
                "lines": lines[a["idx"] + 1 : end],
            }
        )
    return blocks


def build(text: str, source: str) -> dict:
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    lines = text.split("\n")

    one_line_hits = sum(1 for ln in lines if ONE_LINE.match(ln.strip()))
    if one_line_hits >= 2 and not any(FULL_DT.match(ln.strip()) for ln in lines):
        blocks = parse_one_line_mode(lines)
    else:
        blocks = parse_block_mode(lines)

    messages, last_date = [], None
    for i, b in enumerate(blocks, start=1):
        date = b["date"] or last_date
        last_date = date
        body_lines = b["lines"]
        body_text = clean_body(body_lines)
        messages.append(
            {
                "index": i,
                "speaker": b["speaker"],
                "date": date,
                "time": b["time"],
                "datetime": f"{date} {b['time']}" if date else b["time"],
                "text": body_text,
                "mentions": split_mentions(body_text),
                "tables": extract_tables(body_lines),
                "attachments": extract_attachments("\n".join(body_lines)),
                "is_system": any(h in body_text for h in SYSTEM_HINTS),
            }
        )

    for msg in messages:
        if msg["is_system"]:
            msg["text"] = msg["text"].strip()

    dates = sorted({m["date"] for m in messages if m["date"]})
    speakers: dict[str, dict] = {}
    for msg in messages:
        rec = speakers.setdefault(msg["speaker"], {"name": msg["speaker"], "count": 0, "times": []})
        rec["count"] += 1
        rec["times"].append(msg["time"])

    participants = [
        {
            "name": name,
            "count": rec["count"],
            "first_time": rec["times"][0],
            "last_time": rec["times"][-1],
        }
        for name, rec in speakers.items()
    ]

    table_rows = [row for msg in messages for row in msg["tables"]]
    work_orders = [row[0] for row in table_rows if WORK_ORDER.match(row[0])]
    attachments = [att for msg in messages for att in msg["attachments"]]

    return {
        "source": source,
        "date_range": {"start": dates[0] if dates else None, "end": dates[-1] if dates else None},
        "participants": participants,
        "messages": messages,
        "tables": table_rows,
        "work_orders": work_orders,
        "attachments": attachments,
        "stats": {
            "message_count": len(messages),
            "participant_count": len(participants),
            "table_row_count": len(table_rows),
            "attachment_count": len(attachments),
        },
    }


def summarize(result: dict, stream=sys.stderr) -> None:
    stats = result["stats"]
    span = result["date_range"]
    print(f"[parse] 消息 {stats['message_count']} 条 / 参与人 {stats['participant_count']} 位", file=stream)
    print(f"[parse] 日期范围 {span['start']} ~ {span['end']}", file=stream)
    names = "、".join(p["name"] for p in result["participants"])
    print(f"[parse] 参与人 {names}", file=stream)
    if result["work_orders"]:
        print(f"[parse] 工单号 {', '.join(result['work_orders'])}", file=stream)
    if result["attachments"]:
        print(f"[parse] 附件 {len(result['attachments'])} 个", file=stream)


def main() -> int:
    ap = argparse.ArgumentParser(description="解析微信聊天记录为结构化 JSON")
    ap.add_argument("input", help="聊天记录文本文件路径（UTF-8）")
    ap.add_argument("--out", help="JSON 输出路径，默认打印到 stdout")
    ap.add_argument("--quiet", action="store_true", help="不打印概览")
    args = ap.parse_args()

    path = Path(args.input).expanduser()
    if not path.is_file():
        print(f"输入文件不存在: {path}", file=sys.stderr)
        return 2

    text = path.read_text(encoding="utf-8", errors="replace")
    result = build(text, source=str(path))
    payload = json.dumps(result, ensure_ascii=False, indent=2)

    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)

    if not args.quiet:
        summarize(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
