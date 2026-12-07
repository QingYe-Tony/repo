#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按功能分类表改写仓库 Packages 索引的 Section 字段。

用法：
    python3 tools/apply_sections.py [Packages] [sections.json]

分类表为 { "包名": "分类" }，缺省读 tools/sections.json。
未在分类表中的包保持原有 Section 不变（便于新包先按默认值上线，再补分类）。
脚本幂等，可重复执行。
"""
import json
import os
import sys


def load_map(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def rewrite(packages_path, mapping):
    # surrogateescape：让文件中非法的 UTF-8 字节原样往返，避免改写时损坏描述
    with open(packages_path, encoding='utf-8', errors='surrogateescape', newline='') as f:
        text = f.read()

    trailing = '\n' if text.endswith('\n') else ''
    stanzas = text.replace('\r\n', '\n').strip('\n').split('\n\n')

    changed = 0
    untouched = []
    seen = set()
    out = []
    for stanza in stanzas:
        if not stanza.strip():
            continue
        lines = stanza.split('\n')
        pkg = None
        for ln in lines:
            if ln.startswith('Package: '):
                pkg = ln[len('Package: '):].strip()
                break
        if pkg is None:
            out.append(lines)
            continue

        seen.add(pkg)
        section = mapping.get(pkg)
        if section is None:
            untouched.append(pkg)
            out.append(lines)
            continue

        new_line = 'Section: ' + section
        replaced = False
        for i, ln in enumerate(lines):
            if ln.startswith('Section: '):
                if ln != new_line:
                    lines[i] = new_line
                    changed += 1
                replaced = True
                break
        if not replaced:
            # 没有 Section 字段时插到 Description 之前，否则追加到末尾
            idx = next((i for i, ln in enumerate(lines) if ln.startswith('Description:')), len(lines))
            lines.insert(idx, new_line)
            changed += 1
        out.append(lines)

    body = '\n\n'.join('\n'.join(block) for block in out) + trailing

    # dpkg-scanpackages 会原样带出少数 deb 里被截断的多字节字符（非法 UTF-8）。
    # 这里按字节丢弃这些残缺序列，保证索引是合法 UTF-8，同时不影响其余内容。
    raw = body.encode('utf-8', 'surrogateescape')
    healed = raw.decode('utf-8', 'ignore')
    dropped = len(raw) - len(healed.encode('utf-8'))
    if dropped:
        print(f'[apply_sections] 清理非法 UTF-8 字节 {dropped} 个')

    with open(packages_path, 'w', encoding='utf-8', newline='') as f:
        f.write(healed)

    missing = [p for p in mapping if p not in seen]
    print(f'[apply_sections] 条目 {len(stanzas)}，改写 Section {changed} 条，未分类保留原值 {len(untouched)} 条')
    if untouched:
        print('[apply_sections] 未在分类表中：' + ', '.join(untouched[:20]) + (' …' if len(untouched) > 20 else ''))
    if missing:
        print(f'[apply_sections] 分类表中有 {len(missing)} 个包不在索引里（可能已删除）：' + ', '.join(missing[:10]))


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    packages = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, 'Packages')
    sections = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, 'sections.json')
    rewrite(packages, load_map(sections))


if __name__ == '__main__':
    main()
