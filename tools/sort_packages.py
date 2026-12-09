#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Packages 里的条目按固定规则排序，保证同样的输入必然产出同样的字节。

为什么需要：dpkg-scanpackages 只保证按包名和版本排序，同一个包的多架构条目
（同名同版本的 arm64 / arm64e）之间没有稳定次序，取决于目录读取顺序。
CI 每次都是全新 checkout，readdir 顺序会变，于是每跑一次就有几百行顺序抖动，
产生一个假的「Auto update index」提交——本地和远端因此很容易分叉。

这里在包名之后补上 (版本, 架构) 两级排序，输入相同则输出逐字节相同。

用法：
    python3 tools/sort_packages.py [Packages]
"""
import os
import re
import sys


def version_key(v):
    """近似 dpkg 的版本比较，仅用于稳定排序。

    '~' 排在同前缀之前（dpkg 规则），数字段按数值比较。
    """
    v = v.strip()
    key = []
    for part in re.split(r'(\d+)', v):
        if not part:
            continue
        if part.isdigit():
            key.append((1, int(part), ''))
        else:
            # 把 ~ 转成比任何字符都小的标记，近似 dpkg 的 ~ 语义
            key.append((0, 0, part.replace('~', '\x00')))
    return tuple(key)


def split_stanzas(text):
    trailing = '\n' if text.endswith('\n') else ''
    blocks = [b for b in text.strip('\n').split('\n\n') if b.strip()]
    return blocks, trailing


def field(block, name):
    m = re.search(r'^%s: (.*)$' % re.escape(name), block, re.M)
    return m.group(1).strip() if m else ''


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, 'Packages')

    with open(path, encoding='utf-8', errors='surrogateescape', newline='') as f:
        text = f.read()
    blocks, trailing = split_stanzas(text.replace('\r\n', '\n'))

    before = [field(b, 'Filename') for b in blocks]
    blocks.sort(key=lambda b: (
        field(b, 'Package'),
        version_key(field(b, 'Version')),
        field(b, 'Architecture'),
        # 同一包同版本同架构还有 rootless / roothide 等多个变体时，用文件名兜底
        field(b, 'Filename'),
    ))
    after = [field(b, 'Filename') for b in blocks]

    moved = sum(1 for x, y in zip(before, after) if x != y)
    # surrogateescape 双向透明：少数 deb 的 control 里带残缺的多字节字符（非法 UTF-8），
    # 排序只搬动整块、不改内容，必须按原字节写回，否则严格模式会抛 UnicodeEncodeError。
    with open(path, 'w', encoding='utf-8', newline='', errors='surrogateescape') as f:
        f.write('\n\n'.join(blocks) + trailing)

    print('[sort] %d 条，位置调整 %d 处' % (len(blocks), moved))


if __name__ == '__main__':
    main()
