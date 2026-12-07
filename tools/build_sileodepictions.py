#!/usr/bin/env python3
"""为 Packages 里每个包生成 Sileo 原生详情页（SileoDepiction JSON）。

CI 流程：dpkg-scanpackages 之后运行本脚本
  1. 在 sileodepiction/<package>.json 生成每包专属详情页
  2. 给还没有 SileoDepiction 的 stanza 注入该字段

已有自己 SileoDepiction 的包（上游作者写的）默认不覆盖，
需要全部统一成模板时设 FORCE=1。

例外：sileodepiction/keep.json 里列出的包（上游详情页实测可访问）会被保留，
即使设了 FORCE 也不覆盖。其余包（含上游链接已 404 的）一律用本模板生成。

用法：python3 tools/build_sileodepictions.py
"""
import html
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "sileodepiction")
KEEP_PATH = os.path.join(OUT_DIR, "keep.json")
BASE_URL = "https://qingye-tony.github.io/repo/sileodepiction/"
HOME_URL = "https://qingye-tony.github.io/repo/"
TINT = "#AF52DE"
FORCE = os.environ.get("FORCE") == "1"

INTRO_MAX = 420
CHANGELOG_MAX = 1400


def load_keep():
    if os.path.exists(KEEP_PATH):
        try:
            return set(json.load(open(KEEP_PATH, encoding="utf-8")))
        except Exception:
            return set()
    return set()


def parse_stanzas(data):
    """把 Packages 拆成 [(stanza_bytes, dict)]，字段做去折叠处理。"""
    out = []
    for block in re.split(rb"\n{2,}", data):
        block = block.strip(b"\n")
        if not block.strip():
            continue
        try:
            text = block.decode("utf-8", "replace")
        except Exception:
            continue
        fields = {}
        key = None
        for line in text.split("\n"):
            if line.startswith((" ", "\t")) and key:
                fields[key] += "\n" + line[1:]
            elif ":" in line:
                key, _, val = line.partition(":")
                key = key.strip()
                fields[key] = val.strip()
        out.append([block, fields])
    return out


def paragraphs(desc):
    ps, cur = [], []
    for line in (desc or "").split("\n"):
        line = line.strip()
        if line in ("", "."):
            if cur:
                ps.append(" ".join(cur))
                cur = []
        else:
            cur.append(line)
    if cur:
        ps.append(" ".join(cur))
    return [p for p in ps if p]


def clip(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rstrip() + "…"


def md(text):
    return html.escape(text, quote=False).replace("\n", " ")


HEAD_RE = re.compile(r"\s*#{1,6}\s*")
BULLET_RE = re.compile(r"\s+[-*•·]\s+")


def _bullets(text):
    items = [i.strip(" -–—*•·") for i in BULLET_RE.split(" " + text)]
    return [i for i in items if i]


def block_to_html(block):
    """把一段描述渲染成 HTML 片段，处理 #标题 / - 条目 / 普通段落。"""
    block = (block or "").strip()
    if not block:
        return []

    if HEAD_RE.match(block):
        # 带标题的块：标题 + 可能跟在后面的条目
        pieces = [p.strip() for p in HEAD_RE.split(block) if p.strip()]
        out = []
        for i, seg in enumerate(pieces):
            if i == 0 and not block.lstrip().startswith("#"):
                out.append(f"<p>{md(seg)}</p>")
                continue
            parts = _bullets(seg)
            if not parts:
                continue
            out.append(f"<p><strong>{md(parts[0])}</strong></p>")
            out.extend(f"<p>· {md(x)}</p>" for x in parts[1:])
        return out

    if BULLET_RE.match(" " + block):
        return [f"<p>· {md(x)}</p>" for x in _bullets(block)]

    return [f"<p>{md(block)}</p>"]


def render_desc(blocks, limit):
    out, used = [], 0
    for b in blocks:
        htmls = block_to_html(b)
        for h in htmls:
            if used + len(h) > limit:
                out.append("<p>…</p>")
                return "\n".join(out)
            out.append(h)
            used += len(h)
    return "\n".join(out)


def build_json(f):
    pkg = f.get("Package", "")
    name = f.get("Name") or pkg
    version = f.get("Version", "")
    arch = f.get("Architecture", "")
    author = f.get("Author") or f.get("Maintainer") or ""
    section = f.get("Section") or ""

    ps = paragraphs(f.get("Description", ""))
    if ps and ps[0].strip() == name.strip():
        ps = ps[1:]
    intro_blocks = ps[:2]
    log_blocks = ps[2:]
    intro_html = render_desc(intro_blocks, INTRO_MAX) if intro_blocks else "<p>该插件未提供介绍。</p>"
    log_html = render_desc(log_blocks, CHANGELOG_MAX) if log_blocks else ""

    views = [
        {"class": "DepictionSubheaderView", "title": "关于此插件",
         "useBoldText": True, "useBottomMargin": False},
        {"class": "DepictionMarkdownView", "useSpacing": True, "useRawFormat": True,
         "markdown": intro_html},
        {"class": "DepictionSeparatorView"},
        {"class": "DepictionTableTextView", "title": "版本 / 架构",
         "text": f"{version} / {arch}"},
        {"class": "DepictionTableTextView", "title": "包标识", "text": pkg},
    ]
    if author:
        views.append({"class": "DepictionTableTextView", "title": "作者", "text": author})
    if section:
        views.append({"class": "DepictionTableTextView", "title": "分类", "text": section})

    views.append({"class": "DepictionSeparatorView"})
    views.append({"class": "DepictionSubheaderView", "title": "更新日志",
                  "useBoldText": True, "useBottomMargin": False})
    if log_html:
        views.append({"class": "DepictionMarkdownView", "useSpacing": True, "useRawFormat": True,
                      "markdown": log_html})
    else:
        views.append({"class": "DepictionMarkdownView", "useSpacing": True, "useRawFormat": True,
                      "markdown": f"<p>当前版本 {md(version)}；原包未提供独立更新日志，"
                                  f"不根据版本号推断变更。</p>"})

    views.append({"class": "DepictionSeparatorView"})
    views.append({"class": "DepictionButtonView", "text": "访问软件源主页", "action": HOME_URL})
    views.append({"class": "DepictionLabelView", "text": f"清野 · {pkg} ({version})",
                  "textColor": "#8E8E93", "fontSize": 12, "alignment": 1})

    return {
        "minVersion": "0.7.1",
        "tintColor": TINT,
        "class": "DepictionStackView",
        "views": views,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(ROOT, "Packages")
    data = open(path, "rb").read()
    stanzas = parse_stanzas(data)

    # 每个包取一个代表 stanza（新版本优先）
    best = {}
    for block, f in stanzas:
        pkg = f.get("Package")
        if not pkg:
            continue
        old = best.get(pkg)
        if old is None or f.get("Version", "") > old.get("Version", ""):
            best[pkg] = f

    made = injected = kept = 0
    keep = load_keep()
    for pkg, f in best.items():
        url = BASE_URL + pkg + ".json"
        if pkg in keep:
            kept += 1
            continue
        doc = build_json(f)
        with open(os.path.join(OUT_DIR, pkg + ".json"), "w", encoding="utf-8") as fp:
            json.dump(doc, fp, ensure_ascii=False, separators=(",", ":"))
        made += 1

        # 给这个包的所有 stanza 注入/替换 SileoDepiction
        for pair in stanzas:
            block, fields = pair
            if fields.get("Package") != pkg:
                continue
            lines = block.split(b"\n")
            new_lines, written = [], False
            for line in lines:
                if line.startswith((b"SileoDepiction:", b"Sileodepiction:")):
                    if not written:
                        new_lines.append(("SileoDepiction: " + url).encode())
                        written = True
                    continue
                new_lines.append(line)
            if not written:
                new_lines.append(("SileoDepiction: " + url).encode())
            pair[0] = b"\n".join(new_lines)
            injected += 1

    # 收尾：同一个包的所有 stanza 统一成同一个详情页 URL，避免个别旧版本缺字段
    known = {}
    for block, f in stanzas:
        m = re.search(r"^SileoDepiction:\s*(\S+)", block.decode("utf-8", "replace"), re.M)
        if m:
            known.setdefault(f.get("Package"), m.group(1))
    for pair in stanzas:
        block, f = pair
        pkg = f.get("Package")
        url = known.get(pkg) or (BASE_URL + pkg + ".json" if pkg and
                                 os.path.exists(os.path.join(OUT_DIR, pkg + ".json")) else None)
        if not url:
            continue
        if re.search(r"^SileoDepiction:\s*\S+", block.decode("utf-8", "replace"), re.M):
            continue
        pair[0] = block.rstrip(b"\n") + ("\nSileoDepiction: " + url).encode()
        injected += 1

    new = b"\n\n".join(p[0] for p in stanzas) + b"\n"
    open(path, "wb").write(new)
    print(f"depictions generated: {made}  kept upstream: {kept}  stanzas updated: {injected}")
    if made == 0:
        print("nothing to do")


if __name__ == "__main__":
    main()
