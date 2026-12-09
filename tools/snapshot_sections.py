#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把当前 Packages 里的分组快照下来，供自动分类当作最高优先级。

背景：外部工具（如 macOS 的「源管理器」）是直接改 Packages 里的 Section 来实现
拖拽分组的。但 CI 每次推送都会用 dpkg-scanpackages 从 debs/ 全量重建 Packages，
Section 会退回 deb 里自带的值，拖拽结果就丢了。

于是 CI 先在重建之前把这份 Packages 的分组抓下来（本脚本），
重建后再交给 auto_section.py 作为最高优先级的钉住值——拖拽结果就能活下来。
没被索引引用、或值是 Tweaks / 无根 / 隐根 这类非法分组的，不参与快照。

用法：
    python3 tools/snapshot_sections.py [Packages] [输出.json]
"""
import json
import os
import re
import sys

GROUPS = {
    '应用增强', '文件管理', '终端与调试', '注入与砸壳', '系统工具', '插件管理',
    '控制中心模块', '控制中心美化', '状态栏', '主题与字体', '界面美化与动效',
    '温控与刷新率', '后台与内存', '性能监测', '锁屏', '桌面美化', '分屏',
    '悬浮窗与多任务', '手势', '灵动岛', '通知管理', '键盘增强', '截图与标注',
    '录屏', '相机与相册', '包管理与安装', '依赖库', '包工具与降级',
    '越狱检测对抗', '注入与隐私', '影音与音频', 'CarPlay 车机', '修复与兼容',
    '通讯与网络', '外设配件', '抖音插件', '微信插件', 'QQ 插件',
    '视频与社交 App', '电商与生活', '破解与内购', '其他',
}


def snapshot(text):
    out = {}
    dropped = {}
    for block in text.split('\n\n'):
        if not block.strip():
            continue
        pkg = re.search(r'^Package: (.+)$', block, re.M)
        sec = re.search(r'^Section: (.*)$', block, re.M)
        if not pkg:
            continue
        name = pkg.group(1).strip()
        value = (sec.group(1).strip() if sec else '')
        if value in GROUPS:
            out[name] = value
        elif name not in out:
            dropped[name] = value or '(无)'
    return out, dropped


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    src = args[0] if args else os.path.join(root, 'Packages')
    dst = args[1] if len(args) > 1 else os.path.join(here, 'sections.live.json')

    if not os.path.exists(src):
        print('[snapshot] 没有 %s，跳过' % src)
        return

    with open(src, encoding='utf-8', errors='surrogateescape') as f:
        text = f.read()
    kept, dropped = snapshot(text)

    with open(dst, 'w', encoding='utf-8') as f:
        json.dump(kept, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write('\n')

    print('[snapshot] 快照 %d 个包的分组 → %s' % (len(kept), os.path.basename(dst)))
    if dropped:
        samples = ', '.join('%s=%s' % (k, v) for k, v in list(dropped.items())[:5])
        print('[snapshot] 跳过 %d 个（分组名不合法或缺失，交给自动分类）：%s'
              % (len(dropped), samples))


if __name__ == '__main__':
    main()
