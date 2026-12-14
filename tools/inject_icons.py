#!/usr/bin/env python3
"""把 icons/ 目录里的图标写回 Packages 索引。

背景：CI 用 `dpkg-scanpackages` 从 deb 的 control 重新生成 Packages，
control 里没有 Icon 字段的包就会丢图标。此脚本在 scanpackages 之后运行，
按包名匹配 icons/<package>.png 补回 `Icon:`，让图标不依赖手工维护 Packages。

用法：python3 tools/inject_icons.py
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "icons")
BASE_URL = "https://repo.qingye-repo.workers.dev/icons/"

# dpkg-scanpackages 会把未知字段名「首字母大写 + 其余小写」，
# 于是 SileoDepiction 变成 Sileodepiction，Sileo 就不认了。这里纠正回正确大小写。
FIELD_CASE = {
    b"Sileodepiction:": b"SileoDepiction:",
}


def fix_field_case(lines):
    out = []
    for line in lines:
        for wrong, right in FIELD_CASE.items():
            if line.startswith(wrong):
                line = right + line[len(wrong):]
                break
        out.append(line)
    return out


def main():
    have = {}
    if os.path.isdir(ICON_DIR):
        for f in os.listdir(ICON_DIR):
            if f.lower().endswith(".png"):
                have[f[:-4]] = f
    if not have:
        print("no icons found, skip")
        return

    path = os.path.join(ROOT, "Packages")
    data = open(path, "rb").read()
    parts = [p for p in re.split(rb"\n{2,}", data) if p.strip()]

    injected = overridden = 0
    seen = set()
    out = []
    for block in parts:
        m = re.match(rb"Package:\s*([^\r\n]+)", block)
        if not m:
            out.append(b"\n".join(fix_field_case(block.split(b"\n"))))
            continue
        pkg = m.group(1).decode("utf-8", "replace").strip()
        url = BASE_URL + have[pkg] if pkg in have else None
        if not url:
            out.append(b"\n".join(fix_field_case(block.split(b"\n"))))
            continue
        seen.add(pkg)

        lines = fix_field_case(block.split(b"\n"))
        idx = [i for i, line in enumerate(lines) if line.startswith(b"Icon:")]
        line = ("Icon: " + url).encode("utf-8")
        if idx:
            lines[idx[0]] = line
            for i in reversed(idx[1:]):        # 去掉重复的 Icon 行
                del lines[i]
            overridden += 1
        else:
            at = next((i for i, l in enumerate(lines) if l.startswith(b"Description:")), len(lines))
            lines.insert(at, line)
            injected += 1
        out.append(b"\n".join(lines))

    new = b"\n\n".join(out) + b"\n"
    open(path, "wb").write(new)

    unused = sorted(set(have) - seen)
    print(f"icons: {len(have)}  injected: {injected}  overridden: {overridden}")
    if unused:
        print(f"unused icons ({len(unused)}): {', '.join(unused[:10])}{' ...' if len(unused) > 10 else ''}")


if __name__ == "__main__":
    main()
