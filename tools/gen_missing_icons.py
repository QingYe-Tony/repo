#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给缺少图标的包生成占位图标（写入 icons/<包名>.png）。

背景：
  - 索引里的 Icon 字段有两个来源：上游 control 自带的网址，以及源站本地的 icons/<包名>.png
    （由 tools/inject_icons.py 注入，且本地优先级更高，会覆盖上游网址）。
  - 上游的图标网址常常已经失效（404），那些包在 Sileo 里就显示默认的扳手图标。
  - 这个脚本为指定的包各生成一张风格统一的占位图（颜色由包名决定，图案是显示名的首字），
    放进 icons/ 后，inject_icons.py 会自动用本地这张覆盖掉失效的网址。

用法：
    python3 tools/gen_missing_icons.py                # 只处理没有本地图标的包
    python3 tools/gen_missing_icons.py 包名1 包名2 …  # 指定包名
    python3 tools/gen_missing_icons.py --force        # 已有图标也重画
"""
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "icons")
PACKAGES = os.path.join(ROOT, "Packages")
SIZE = 256

# 优先用系统里的中文字体，取不到就退回 PIL 自带字体
FONT_CANDIDATES = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]


def load_font(size):
    from PIL import ImageFont
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def hsl(h, s, l):
    import colorsys
    r, g, b = colorsys.hls_to_rgb(h / 360.0, l, s)
    return int(r * 255), int(g * 255), int(b * 255)


def make_icon(name, label, path):
    from PIL import Image, ImageDraw
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()
    hue = int(digest[:4], 16) % 360
    c1 = hsl(hue, 0.62, 0.56)
    c2 = hsl((hue + 28) % 360, 0.66, 0.44)

    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    grad = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(SIZE):
        t = y / float(SIZE - 1)
        gd.line([(0, y), (SIZE, y)],
                fill=tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)) + (255,))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=int(SIZE * 0.225), fill=255)
    img.paste(grad, (0, 0), mask)

    d = ImageDraw.Draw(img)
    font = load_font(int(SIZE * 0.46))
    text = (label or name[0]).strip()[:1] or "?"
    box = d.textbbox((0, 0), text, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((SIZE - w) / 2 - box[0], (SIZE - h) / 2 - box[1]), text, font=font, fill=(255, 255, 255, 245))
    img.save(path)


def main():
    args = sys.argv[1:]
    force = "--force" in args
    targets = [a for a in args if not a.startswith("-")]

    data = open(PACKAGES, encoding="utf-8", errors="surrogateescape").read()
    names = {}
    for block in data.split("\n\n"):
        m = re.search(r"^Package:\s*(\S+)", block, re.M)
        if not m:
            continue
        pkg = m.group(1)
        n = re.search(r"^Name:\s*(.+)$", block, re.M)
        names[pkg] = n.group(1).strip() if n else pkg

    if not targets:
        targets = [p for p in names if not os.path.exists(os.path.join(ICON_DIR, p + ".png"))]

    os.makedirs(ICON_DIR, exist_ok=True)
    made = skipped = 0
    for pkg in targets:
        path = os.path.join(ICON_DIR, pkg + ".png")
        if os.path.exists(path) and not force:
            skipped += 1
            continue
        make_icon(pkg, names.get(pkg, pkg), path)
        made += 1
    print("generated: %d  skipped: %d" % (made, skipped))
    if made:
        print("接下来运行 python3 tools/inject_icons.py 让索引指向这些图标")


if __name__ == "__main__":
    main()
