#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动给 Packages 索引里的包分配 Section（功能分类）。

目标：往 debs/ 里丢新插件，CI 跑完就自动分好类，不需要人工维护分类表。

判定顺序：
  1. 人工钉住：tools/sections.json 里写明的包优先，随时可手改覆盖自动结果。
  2. 语义词典：包名（com.xxx.gesturepro）与标题里的英文词、描述里的中文词
     按权重累加打分，取最高分；这是主力，因为插件包名基本能说明功能。
  3. 相似度兜底：词典打不出分时，用已分类样本的字符 n-gram 质心做最近邻。
  4. 都判不出来才落「其他」，绝不会留在 Tweaks / 无根 这类原始值上。

用法：
    python3 tools/auto_section.py [Packages] [sections.json] [--report]
"""
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

GROUPS = [
    '应用增强', '文件管理', '终端与调试', '注入与砸壳', '系统工具', '插件管理',
    '控制中心模块', '控制中心美化', '状态栏', '主题与字体', '界面美化与动效',
    '温控与刷新率', '后台与内存', '性能监测', '锁屏', '桌面美化', '分屏',
    '悬浮窗与多任务', '手势', '灵动岛', '通知管理', '键盘增强', '截图与标注',
    '录屏', '相机与相册', '包管理与安装', '依赖库', '包工具与降级',
    '越狱检测对抗', '注入与隐私', '影音与音频', 'CarPlay 车机', '修复与兼容',
    '通讯与网络', '外设配件', '抖音插件', '微信插件', 'QQ 插件',
    '视频与社交 App', '电商与生活', '破解与内购', '其他',
]

# (分类, 正则, 权重)
# 正则同时作用于「包名 + 标题」与「描述」，前者按 2 倍计入。
# 写法约定：英文关键词用 \b 或足够长的子串，避免 cc/ls/ui 这类短词误伤。
KEYWORDS = [
    # —— 应用级插件（先判，避免被通用词抢走）——
    ('微信插件', r'wechat|weixin|wechattweak', 9),
    ('QQ 插件', r'(^|[^a-z])qq([^a-z]|$)|tencentqq|qqplugin', 9),
    ('抖音插件', r'douyin|aweme|tiktok', 9),
    ('CarPlay 车机', r'carplay|carplayui', 9),

    # —— 系统界面 ——
    ('灵动岛', r'dynamicisland|island|灵动岛|上岛|视频岛|动态岛|live\s*activity', 6),
    ('状态栏', r'statusbar|statusbarui|网速|运营商|信号强度|电池百分比', 5),
    ('锁屏', r'lockscreen|lockbutton|passcode|keypad|锁屏|aod|alwaysondisplay', 5),
    ('控制中心美化', r'ccborder|ccglow|ccbackground|ccui|ccplayer|ccmusic|控制中心.*美化|播放器美化|cc.*美化', 6),
    ('控制中心模块', r'ccsupport|ccmodules|ccmodule|ccweather|controlcenter|cc\w*vpn|控制中心.*(模块|开关|按钮)', 5),
    ('通知管理', r'notification|notify|banner|通知|横幅|角标清理|badgeclear', 5),
    ('桌面美化', r'\bdock|icondance|icongrid|springboard|homegrid|多页\s*dock|桌面图标|主屏|图标布局|dockx|dockpage', 5),
    ('分屏', r'splitview|splitviewpro|split\s*screen|分屏|stage\s*manager|stageduo', 7),
    ('悬浮窗与多任务', r'floating|floatwindow|floatingview|freepip|\bpip\b|pictureinpicture|multitask|appswitcher|悬浮|浮窗|画中画|多任务', 6),
    ('手势', r'gesture|swipeextender|squidgesture|edge2|touchvis|手势|滑动返回|触控反馈', 6),
    ('键盘增强', r'keyboard|clipboard|copylog|pasteboard|emoji|rime|词库|键盘|剪贴板|输入法', 6),

    # —— 美化 ——
    ('主题与字体', r'snowboard|ithemer|theme|font|字体|主题|图标包|壁纸|wallpaper', 5),
    ('界面美化与动效', r'\bblur|glass|animation|animate|beautify|aesthetic|springanimation|动效|动画|美化|毛玻璃|模糊|玻璃', 4),

    # —— 媒体 ——
    ('影音与音频', r'\bmusic|audio|lyric|volume|playback|歌词|音乐|音频|音量|音效|播放器', 5),
    ('相机与相册', r'\bcamera|photoalbum|photos|camera\w*|相册|相机|拍照|图片', 5),
    ('录屏', r'record|recording|recordeye|screenrecorder|replaykit|录屏|屏幕录制|录制', 5),
    ('截图与标注', r'screenshot|snapshot|snapframe|markup|annotate|watermark|截图|截屏|标注|水印', 6),

    # —— 系统能力 ——
    ('温控与刷新率', r'thermal|promotion|120hz|refresh\s*rate|温控|降温|刷新率|高刷|散热', 6),
    ('后台与内存', r'backgrounder|backgroundretainer|virtualmemory|jetsam|memory\w*|freezer|后台|内存|保活|杀后台', 6),
    ('性能监测', r'cocoatop|cpu\w*|fps|monitor|metrics|battery\w*cycle|cyclecount|功耗|性能|帧率|监测|电池健康', 4),
    ('终端与调试', r'terminal|newterm|mterminal|\bssh\b|syslog|\blogs?\b|debug|classdump|cr4shed|frida|终端|调试|日志|抓包', 5),
    ('文件管理', r'\bfilza|minifilza|filemanager|afc2|filebrowser|文件管理|文件|目录|沙盒', 5),
    ('注入与砸壳', r'decrypt|\bdump\b|crackedipa|trolldecrypt|砸壳|脱壳|砸壳工具|注入ipa', 6),
    ('越狱检测对抗', r'hidejb|jailbreakdetect|vnodebypass|bypassjb|检测绕过|隐藏越狱|越狱检测|反检测', 7),
    ('注入与隐私', r'privacy|permission|\bproxy\b|adblock|adkiller|hideserial|spoofer|隐私|权限|广告拦截|去广告|伪造|防撤回', 4),
    ('破解与内购', r'\bcrack|vip|premium|unlock|内购|破解|纯净版|无授权|去广告版|付费', 2),

    # —— 通讯与外设 ——
    ('通讯与网络', r'callassist|\bcall\b|dial|\bsms\b|messagefilter|\bwifi|vpn|cellular|5g|strongerfi|通话|电话|短信|网络|流量|蓝牙热点', 4),
    ('外设配件', r'airpods|bluetooth|gamepad|controller|mouse|watchos|applewatch|手柄|鼠标|耳机|外设', 4),

    # —— 包管理 ——
    ('包管理与安装', r'\bapt\b|sileo|cydia|installer|zebra|\bdpkg|repos?manager|包管理|源管理', 5),
    ('包工具与降级', r'downgrade|appstore\+\+|versionspoof|appdata|tweakshub|降级|版本伪造|旧版', 6),
    ('插件管理', r'choicy|powerselector|tweakmanager|插件管理|开关管理|管理面板', 5),

    # —— 应用生态 ——
    ('视频与社交 App', r'bilibili|\bbili\b|weibo|xiaohongshu|redbook|youtube|instagram|twitter|贴吧|小红书|微博|视频app', 5),
    ('电商与生活', r'taobao|xianyu|\bjd\b|meituan|alipay|amap|weather|淘宝|闲鱼|京东|外卖|地图|天气', 5),
    ('应用增强', r'appdemo|appsession|kiosk|演示模式|单应用|限制返回桌面|引导式访问', 6),
    ('系统工具', r'cleaner|\bclean\b|reboot|respring|sbreload|uicache|powercuff|shutter|haptic|systembox|清理|关机|重启|注销|振动|快门|军刀', 4),
]

# 只在描述里出现、不参与包名匹配的弱提示（避免作者名里带这些词）
DESC_ONLY = [
    ('权限与隐私', None),
]

STOP_TOKENS = {'com', 'org', 'net', 'cn', 'me', 'io', 'ios', 'iphone', 'ipad', 'tweak',
               'tweaks', 'repo', 'package', 'bundle', 'plugin', 'pro', 'plus', 'lite',
               'rootless', 'roothide', 'jailed', 'beta'}

NGRAM_MIN, NGRAM_MAX = 2, 3


def stanza_fields(text):
    out = []
    for block in text.split('\n\n'):
        if not block.strip():
            continue
        lines = block.split('\n')
        fields = {}
        cur = None
        for line in lines:
            m = re.match(r'^([A-Za-z0-9][A-Za-z0-9._-]*):\s?(.*)$', line)
            if m:
                cur = m.group(1)
                fields.setdefault(cur, m.group(2))
            elif cur is not None and line[:1] in (' ', '\t'):
                fields[cur] += '\n' + line
        pkg = (fields.get('Package') or '').strip()
        if pkg:
            out.append((pkg, fields, lines))
    return out


def id_blob(fields):
    """包名 + 标题，英文关键词的主要来源。"""
    return (fields.get('Package', '') + ' ' + fields.get('Name', '')).lower()


def desc_blob(fields):
    return (fields.get('Description', '') + ' ' + fields.get('Depends', '')).lower()


def doc_text(fields):
    return ' '.join([id_blob(fields), desc_blob(fields)[:400]])


def keyword_scores(fields):
    ident = id_blob(fields)
    desc = desc_blob(fields)
    scores = defaultdict(float)
    for grp, pattern, weight in KEYWORDS:
        r = re.compile(pattern, re.I)
        if r.search(ident):
            scores[grp] += weight * 2
        if r.search(desc):
            scores[grp] += weight

    # 一站式美化：描述里同时覆盖多个系统界面区域，多半是综合类美化插件
    areas = sum(1 for k in ('锁屏', '桌面', '状态栏', '控制中心', '图标', '通知') if k in desc)
    if areas >= 3:
        scores['界面美化与动效'] += 12

    # 破解/内购只是"版本属性"，不该盖过插件本身的功能归属
    if '破解与内购' in scores:
        scores['破解与内购'] *= 0.4
    return scores


def ngrams(text):
    text = re.sub(r'\s+', ' ', text)
    grams = Counter()
    for n in range(NGRAM_MIN, NGRAM_MAX + 1):
        for i in range(len(text) - n + 1):
            g = text[i:i + n]
            if g.strip():
                grams[g] += 1
    return grams


class Model:
    def __init__(self, samples):
        docs = [ngrams(t) for t, _ in samples]
        n = len(docs)
        df = Counter()
        for d in docs:
            for g in d:
                df[g] += 1
        self.idf = {g: math.log((n + 1) / (c + 0.5)) for g, c in df.items()}
        cent = defaultdict(Counter)
        for (_, grp), d in zip(samples, docs):
            for g, w in self._vec(d).items():
                cent[grp][g] += w
        self.centroids = {}
        for grp, c in cent.items():
            norm = math.sqrt(sum(w * w for w in c.values())) or 1.0
            self.centroids[grp] = {g: w / norm for g, w in c.items()}

    def _vec(self, grams):
        v = {g: (1 + math.log(c)) * self.idf[g] for g, c in grams.items() if g in self.idf}
        norm = math.sqrt(sum(w * w for w in v.values())) or 1.0
        return {g: w / norm for g, w in v.items()}

    def best(self, text):
        v = self._vec(ngrams(text))
        out = {}
        for grp, c in self.centroids.items():
            out[grp] = sum(w * c.get(g, 0.0) for g, w in v.items())
        grp = max(out, key=lambda k: out[k]) if out else None
        return grp, (out[grp] if grp else 0.0)


def classify(fields, model, pinned_group=None):
    if pinned_group:
        return pinned_group, 'pinned', 1.0

    scores = keyword_scores(fields)
    if scores:
        grp, top = max(scores.items(), key=lambda kv: kv[1])
        ranked = sorted(scores.values(), reverse=True)
        margin = top - (ranked[1] if len(ranked) > 1 else 0)
        if top >= 4 and margin >= 1:
            return grp, 'keyword', top

    grp, s = model.best(doc_text(fields))
    if grp and s > 0:
        return grp, 'similar', s
    return '其他', 'fallback', 0.0


def rewrite(packages_path, mapping, dry_run=False):
    with open(packages_path, encoding='utf-8', errors='surrogateescape', newline='') as f:
        text = f.read()
    trailing = '\n' if text.endswith('\n') else ''
    stanzas = stanza_fields(text)

    pinned = {p: g for p, g in mapping.items() if g in GROUPS}
    train = [(doc_text(f), pinned[p]) for p, f, _ in stanzas if p in pinned]
    if len(train) < 20:
        raise SystemExit('[auto_section] 已分类样本太少（%d），先补 tools/sections.json' % len(train))
    model = Model(train)

    changed = 0
    stats = Counter()
    moved = []
    out = []
    for pkg, fields, lines in stanzas:
        grp, how, score = classify(fields, model, pinned.get(pkg))
        stats[how] += 1
        if fields.get('Section', '') != grp:
            changed += 1
            moved.append((pkg, fields.get('Name', '')[:22], fields.get('Section', '') or '(无)', grp, how))
        replaced = False
        for i, ln in enumerate(lines):
            if ln.startswith('Section: '):
                lines[i] = 'Section: ' + grp
                replaced = True
                break
        if not replaced:
            idx = next((i for i, ln in enumerate(lines) if ln.startswith('Description:')), len(lines))
            lines.insert(idx, 'Section: ' + grp)
        out.append('\n'.join(lines))

    body = '\n\n'.join(out) + trailing
    raw = body.encode('utf-8', 'surrogateescape')
    healed = raw.decode('utf-8', 'ignore')
    if len(healed.encode('utf-8')) != len(raw):
        print('[auto_section] 清理非法 UTF-8 字节 %d 个' % (len(raw) - len(healed.encode('utf-8'))))

    if not dry_run:
        with open(packages_path, 'w', encoding='utf-8', newline='') as f:
            f.write(healed)

    print('[auto_section] 条目 %d，改写 %d 条（钉住 %d / 词典 %d / 相似度 %d / 兜底 %d）'
          % (len(stanzas), changed, stats['pinned'], stats['keyword'],
             stats['similar'], stats['fallback']))

    # 把非钉住（即真正靠自动判定）的改动打印出来，方便在 CI 日志里核对新插件去向
    auto_moved = [m for m in moved if m[4] != 'pinned']
    if auto_moved:
        print('[auto_section] 自动归类 %d 条：' % len(auto_moved))
        for pkg, name, old, new, how in auto_moved[:40]:
            print('  %-34s %-20s %-14s → %-14s %s' % (pkg, name, old, new, how))
        if len(auto_moved) > 40:
            print('  …其余 %d 条略' % (len(auto_moved) - 40))
    return changed, moved


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    packages = args[0] if args else os.path.join(root, 'Packages')
    # 可以传多个分类表，后面的覆盖前面的：
    #   tools/sections.json        人工钉住的长期映射
    #   tools/sections.live.json   上一次索引里的分组快照（外部工具拖拽的结果）
    map_files = args[1:] or [os.path.join(here, 'sections.json')]
    dry = '--report' in sys.argv

    mapping = {}
    for path in map_files:
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8') as f:
            loaded = json.load(f)
        mapping.update({k: v for k, v in loaded.items() if v in GROUPS})

    changed, moved = rewrite(packages, mapping, dry_run=dry)
    if moved and dry:
        for pkg, name, old, new, how in moved:
            print('  %-34s %-22s %-14s → %-14s %s' % (pkg, name, old, new, how))


if __name__ == '__main__':
    main()
