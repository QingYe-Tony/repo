#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把当前 Packages 里「人工干预过」的分组记录下来，供自动分类当最高优先级。

背景：外部工具（如 macOS 的「源管理器」）是直接改 Packages 里的 Section 来实现
拖拽分组的。但 CI 每次推送都会用 dpkg-scanpackages 从 debs/ 全量重建 Packages，
Section 会退回 deb 里自带的值，拖拽结果就丢了。

于是 CI 在重建之前跑本脚本，重建后把结果交给 auto_section.py 当最高优先级的钉住值。

关键：只记录**偏差**，不是把上次的分组整体冻结。
  - 某个包的现状和「本来应该得到的分组」一致 → 不记 → 下次仍由自动分类自由判定，
    词典/规则改进后能回溯生效；
  - 只有被人工拖动过、和应得分组不一致的包才记下来并永久保留。
判「应得分组」的规则与 auto_section.py 完全一致：sections.json 里有的按它，没有的按自动判定。

用法：
    python3 tools/snapshot_sections.py [Packages] [输出.json] [sections.json]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auto_section as A  # noqa: E402  复用同一套判定逻辑，避免两处规则漂移

GROUPS = set(A.GROUPS)


def expected_sections(stanzas, pinned, model):
    """算出每个包「本来应该得到的分组」以及来源。"""
    out = {}
    for pkg, fields, _ in stanzas:
        if pkg in pinned:
            out[pkg] = (pinned[pkg], 'pinned')
        elif model is not None:
            grp, how, _score = A.classify(fields, model)
            out[pkg] = (grp, 'auto:' + how)
        else:
            out[pkg] = (None, 'unknown')
    return out


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    src = args[0] if args else os.path.join(root, 'Packages')
    dst = args[1] if len(args) > 1 else os.path.join(here, 'sections.live.json')
    sections = args[2] if len(args) > 2 else os.path.join(here, 'sections.json')

    if not os.path.exists(src):
        print('[snapshot] 没有 %s，跳过' % src)
        return

    with open(src, encoding='utf-8', errors='surrogateescape') as f:
        text = f.read()
    stanzas = A.stanza_fields(text)

    pinned = {}
    if os.path.exists(sections):
        with open(sections, encoding='utf-8') as f:
            pinned = {k: v for k, v in json.load(f).items() if v in GROUPS}

    model = None
    if len(pinned) >= 20:
        train = [(A.doc_text(f), pinned[p]) for p, f, _ in stanzas if p in pinned]
        if len(train) >= 20:
            model = A.Model(train)

    expected = expected_sections(stanzas, pinned, model)

    keep = {}
    skipped = []
    for pkg, fields, _ in stanzas:
        cur = (fields.get('Section') or '').strip()
        exp, _how = expected[pkg]
        if not cur or cur not in GROUPS:
            skipped.append((pkg, cur or '(无)'))   # 非法分组交给自动分类纠正
            continue
        if exp is not None and cur != exp:
            keep[pkg] = cur                        # 人工/外部工具改动过，保留

    with open(dst, 'w', encoding='utf-8') as f:
        json.dump(keep, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write('\n')

    print('[snapshot] 记录人工改动 %d 个包 → %s（其余交给自动分类）'
          % (len(keep), os.path.basename(dst)))
    if keep:
        samples = ', '.join('%s=%s' % (k, v) for k, v in list(keep.items())[:5])
        print('[snapshot] 例如：%s' % samples)
    if skipped:
        samples = ', '.join('%s=%s' % (k, v) for k, v in skipped[:5])
        print('[snapshot] 跳过 %d 个分组名不合法/缺失的包：%s' % (len(skipped), samples))


if __name__ == '__main__':
    main()
