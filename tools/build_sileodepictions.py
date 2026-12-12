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
import hashlib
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

# 下载统计 Worker 的根地址（部署后填完整的 workers.dev 域名，末尾不要斜杠）。
# 未设置时不显示统计入口，详情页保持原样。
# 例：export STATS_BASE=https://qingye-repo-stats.example.workers.dev
STATS_BASE = os.environ.get("STATS_BASE", "").rstrip("/")

INTRO_MAX = 2000
CHANGELOG_MAX = 3000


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
    """把 Description 按「空行/'.'」分段，但把「· 条目」各自拆成独立段，
    避免 Sileo 把它们拼成一大段。方括号标题【…】保留为独立段。"""
    raw = (desc or "").split("\n")
    # 先把空行和 '.' 都归一成真正的空行
    ps, cur = [], []
    for line in raw:
        line = line.strip()
        if line in ("", "."):
            if cur:
                ps.append("\n".join(cur))
                cur = []
            continue
        # 标题行（【…】或 #）单独成段
        if line.startswith("【") or HEAD_RE.match(line):
            if cur:
                ps.append("\n".join(cur))
                cur = []
            ps.append(line)
            continue
        # 条目行（· / - / * 开头）单独成段
        if BULLET_RE.match(" " + line):
            if cur:
                ps.append("\n".join(cur))
                cur = []
            ps.append(line)
            continue
        cur.append(line)
    if cur:
        ps.append("\n".join(cur))
    return [p for p in ps if p.strip()]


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
    """把一段描述渲染成 HTML 片段，处理 标题 / 条目 / 普通段落。"""
    block = (block or "").strip()
    if not block:
        return []

    # 方括号标题【…】独立成段
    if block.startswith("【") and block.endswith("】"):
        return [f"<p><strong>{md(block)}</strong></p>"]

    if HEAD_RE.match(block):
        # 带 # 标题的块：标题 + 可能跟在后面的条目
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

    # 条目行：paragraphs() 已把每个「· xxx」拆成独立段，这里只去掉开头标记，
    # 不再二次拆分（避免把「roothide · arm64e」中间的 · 也当成分隔符）。
    if BULLET_RE.match(" " + block):
        text = BULLET_RE.sub("", " " + block, count=1).strip()
        return [f"<p>· {md(text)}</p>"]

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


def human_size(f):
    """优先用 Installed-Size（KiB），没有就用包体 Size（字节）。"""
    try:
        kib = int(f.get("Installed-Size") or 0)
    except ValueError:
        kib = 0
    if kib:
        mb = kib / 1024.0
        return f"{mb:.1f} MB" if mb >= 1 else f"{kib} KB"
    try:
        b = int(f.get("Size") or 0)
    except ValueError:
        b = 0
    if not b:
        return ""
    mb = b / 1048576.0
    return f"{mb:.1f} MB" if mb >= 1 else f"{b / 1024:.0f} KB"


def min_ios(f):
    m = re.search(r"firmware\s*\(\s*>=\s*([0-9.]+)\s*\)", f.get("Depends", "") or "")
    return f"iOS {m.group(1)} 及以上" if m else ""


def row(title, text):
    return {"class": "DepictionTableTextView", "title": title, "text": text}


def build_json(f):
    pkg = f.get("Package", "")
    name = f.get("Name") or pkg
    version = f.get("Version", "")
    arch = f.get("Architecture", "")
    author = f.get("Author") or ""
    maintainer = f.get("Maintainer") or ""
    section = f.get("Section") or ""
    depends = f.get("Depends") or ""
    size = human_size(f)
    ios = min_ios(f)

    ps = paragraphs(f.get("Description", ""))
    if ps and ps[0].strip() == name.strip():
        ps = ps[1:]
    # 用【更新日志】作为「描述 / 更新日志」的显式分界：
    #   - 有该标记：标记前 → 描述 tab，标记后 → 更新日志 tab
    #   - 无该标记：整段描述 → 描述 tab，更新日志 tab 显示默认文案
    split = -1
    for i, p in enumerate(ps):
        if p.strip().startswith("【更新日志】") or p.strip().startswith("[更新日志]"):
            split = i
            break
    if split >= 0:
        intro_blocks = ps[:split]
        log_blocks = ps[split + 1:]
    else:
        intro_blocks = ps
        log_blocks = []
    intro_html = render_desc(intro_blocks, INTRO_MAX) if intro_blocks else "<p>该插件未提供介绍。</p>"
    log_html = render_desc(log_blocks, CHANGELOG_MAX) if log_blocks else ""

    info = [
        row("包 ID", pkg),
        row("版本", version),
        row("适用架构", arch),
    ]
    if author:
        info.append(row("作者", author))
    if maintainer and maintainer != author:
        info.append(row("维护者", maintainer))
    if ios:
        info.append(row("最低系统版本", ios))
    if depends:
        info.append(row("完整依赖", depends))
    if section:
        info.append(row("分类", section))
    if size:
        info.append(row("包大小", size))

    desc_views = [
        {"class": "DepictionMarkdownView", "useSpacing": True, "useRawFormat": True,
         "markdown": intro_html},
        {"class": "DepictionSeparatorView"},
        {"class": "DepictionSubheaderView", "title": "插件信息",
         "useBoldText": True, "useBottomMargin": False},
        *info,
        {"class": "DepictionSeparatorView"},
        {"class": "DepictionSubheaderView", "title": "软件源",
         "useBoldText": True, "useBottomMargin": False},
        row("源名称", "清野"),
        row("源地址", "qingye-tony.github.io/repo"),
        {"class": "DepictionButtonView", "text": "访问软件源主页", "action": HOME_URL},
    ]
    # 下载统计入口：按该 Deb 的 SHA256 链到 Worker 的统计详情页。
    # sha256 来自 Packages 的 SHA256 字段，与 Worker 计数用的主键一致。
    sha256 = (f.get("SHA256") or "").strip().lower()
    if STATS_BASE and re.fullmatch(r"[a-f0-9]{64}", sha256):
        desc_views.append({"class": "DepictionButtonView",
                           "text": "查看下载统计",
                           "action": f"{STATS_BASE}/d?sha={sha256}"})
    desc_views.append({"class": "DepictionLabelView", "text": f"清野 · {pkg} ({version})",
                       "textColor": "#8E8E93", "fontSize": 12, "alignment": 1})

    if log_html:
        log_views = [{"class": "DepictionMarkdownView", "useSpacing": True,
                      "useRawFormat": True, "markdown": log_html}]
    else:
        log_views = [{"class": "DepictionMarkdownView", "useSpacing": True, "useRawFormat": True,
                      "markdown": f"<p>当前版本 {md(version)}；原包未提供独立更新日志，"
                                  f"不根据版本号推断变更。</p>"}]

    return {
        "minVersion": "0.4",
        "class": "DepictionTabView",
        "tintColor": TINT,
        "tabs": [
            {"class": "DepictionStackView", "tabname": "描述", "views": desc_views},
            {"class": "DepictionStackView", "tabname": "更新日志", "views": log_views},
        ],
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(ROOT, "Packages")
    data = open(path, "rb").read()
    stanzas = parse_stanzas(data)

    # 每个「包 + 架构」取一个代表 stanza（新版本优先）。
    # 之前只按 Package 去重，导致 arm64 / arm64e 同版本时共用一个详情页，
    # 出现「装隐根却显示无根」的串页问题。
    best = {}
    for block, f in stanzas:
        pkg = f.get("Package")
        if not pkg:
            continue
        arch = f.get("Architecture") or ""
        key = (pkg, arch)
        old = best.get(key)
        if old is None or f.get("Version", "") > old.get("Version", ""):
            best[key] = f

    made = injected = kept = 0
    keep = load_keep()

    # macOS 文件系统不区分大小写，com.Axs.x 与 com.axs.x 会写到同一个文件，
    # 因此对撞名的包追加短哈希，保证每个包有独立 JSON。
    # 同一包有多个架构时，文件名追加 -arm64 / -arm64e 后缀，各架构独立详情页。
    archs_by_pkg = {}
    for (pkg, arch) in best:
        archs_by_pkg.setdefault(pkg, set()).add(arch)

    def fname(pkg, arch):
        base = pkg
        # 撞名（大小写不同）加哈希
        lower_map = {}
        for p in archs_by_pkg:
            lower_map.setdefault(p.lower(), []).append(p)
        collide = {p for ps in lower_map.values() if len(ps) > 1 for p in ps}
        if pkg in collide:
            base = f"{pkg}-{hashlib.md5(pkg.encode()).hexdigest()[:6]}"
        # 同包多架构：加架构后缀，各架构独立
        if len(archs_by_pkg.get(pkg, [])) > 1 and arch:
            return f"{base}-{arch.replace('iphoneos-', '')}"
        return base

    for (pkg, arch), f in best.items():
        url = BASE_URL + fname(pkg, arch) + ".json"
        if pkg in keep:
            kept += 1
            continue
        doc = build_json(f)
        with open(os.path.join(OUT_DIR, fname(pkg, arch) + ".json"), "w", encoding="utf-8") as fp:
            json.dump(doc, fp, ensure_ascii=False, separators=(",", ":"))
        made += 1

        # 给这个包（同架构）的所有 stanza 注入/替换 SileoDepiction
        for pair in stanzas:
            block, fields = pair
            if fields.get("Package") != pkg:
                continue
            if fields.get("Architecture") != arch:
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
            known.setdefault((f.get("Package"), f.get("Architecture")), m.group(1))
    for pair in stanzas:
        block, f = pair
        pkg = f.get("Package")
        arch = f.get("Architecture")
        url = known.get((pkg, arch))
        if not url and pkg:
            cand = BASE_URL + fname(pkg, arch) + ".json"
            if os.path.exists(os.path.join(OUT_DIR, fname(pkg, arch) + ".json")):
                url = cand
        if not url:
            continue
        if re.search(r"^SileoDepiction:\s*\S+", block.decode("utf-8", "replace"), re.M):
            continue
        pair[0] = block.rstrip(b"\n") + ("\nSileoDepiction: " + url).encode()
        injected += 1

    # 清理不再被引用的旧详情页（包下架、改名、改用上游页面等情况）
    used = {fname(pkg, arch) + ".json" for (pkg, arch) in best if pkg not in keep}
    removed = 0
    for name in os.listdir(OUT_DIR):
        if name.endswith(".json") and name != "keep.json" and name not in used:
            os.remove(os.path.join(OUT_DIR, name))
            removed += 1

    new = b"\n\n".join(p[0] for p in stanzas) + b"\n"
    open(path, "wb").write(new)
    print(f"depictions generated: {made}  kept upstream: {kept}  stanzas updated: {injected}  removed: {removed}")
    if made == 0:
        print("nothing to do")


if __name__ == "__main__":
    main()
