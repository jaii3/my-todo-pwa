# -*- coding: utf-8 -*-
"""
monitor.py — 信雅达(600571) 行情监控 + Server 酱微信推送

两种运行方式：
  1. 本地常驻：python monitor.py（每 INTERVAL 秒轮询，Ctrl+C 停止）
  2. 单次检查：python monitor.py --once（GitHub Actions 用，跑一轮即退出）

提醒状态持久化在 monitor_state.json（防止"条件持续成立时每轮重复推送"）。
GitHub Actions 模式下工作流会把该文件提交回仓库，实现跨次运行的状态记忆。
SendKey 从环境变量 SCTKEY 或本目录 sct_key.txt 读取。
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

# ================= 配置区 =================
CODE = 'sh600571'
SENDKEY = os.environ.get('SCTKEY', '')
if not SENDKEY:
    _key_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sct_key.txt')
    try:
        SENDKEY = open(_key_file, encoding='utf-8').read().strip()
    except FileNotFoundError:
        pass
INTERVAL = 5                    # 本地常驻模式的轮询间隔（秒）

RULES = {
    'ma': [5, 10, 20],          # 关注哪些均线（5/10/15/20/30 任选）
    'ma_dir': 'both',           # both=双向穿越, up=仅上穿, down=仅下穿
    'pct': 3.0,                 # 涨跌幅触发线（%），0 表示关闭
    'prices': [                 # 指定价位提醒
        # {'price': 12.50, 'dir': 'above'},   # 涨到 12.50 提醒
        # {'price': 10.80, 'dir': 'below'},   # 跌到 10.80 提醒
    ],
}
# =======================================

QUOTE_URL = f'https://qt.gtimg.cn/q={CODE}'
KLINE_URL = f'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={CODE},day,,,40,qfq'
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'monitor_state.json')


def http_get(url, encoding='utf-8'):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=10).read().decode(encoding, 'ignore')


def get_quote():
    text = http_get(f'{QUOTE_URL}?_={int(time.time())}', encoding='gbk')
    f = text.split('="')[1].rstrip('";\r\n ').split('~')
    return {
        'price': float(f[3]), 'pct': float(f[32]), 'time': f[30],
        'high': float(f[33]), 'low': float(f[34]),
    }


def get_ma():
    d = json.loads(http_get(KLINE_URL))['data'][CODE]
    rows = d.get('qfqday') or d['day']
    closes = [float(r[2]) for r in rows]
    return {n: sum(closes[-n:]) / n for n in RULES['ma'] if len(closes) >= n}


def load_state():
    try:
        return json.load(open(STATE_FILE, encoding='utf-8'))
    except Exception:
        return {}


def save_state(state):
    with open(STATE_FILE, 'w', encoding='utf-8') as fp:
        json.dump(state, fp, ensure_ascii=False)


def push(title, desc):
    if not SENDKEY or SENDKEY.startswith('填'):
        print(f'[模拟推送] {title} | {desc}')
        return
    url = ('https://sctapi.ftqq.com/{}.send?title={}&desp={}'.format(
        SENDKEY, urllib.parse.quote(title), urllib.parse.quote(desc)))
    try:
        r = json.loads(http_get(url))
        print(f'[推送] {title} -> {"OK" if r.get("code") == 0 else r}')
    except Exception as e:
        print(f'[推送失败] {e}')


def check_once(state):
    """执行一轮检查（state 原地更新），返回最新行情字符串供日志使用"""
    q = get_quote()
    ma_vals = get_ma()
    p = q['price']

    # 均线穿越
    for n, v in ma_vals.items():
        up = RULES['ma_dir'] != 'down' and p >= v
        down = RULES['ma_dir'] != 'up' and p <= v
        cond = up or down
        key = f'ma{n}'
        if cond and not state.get(key):
            push(f'{"📈" if up else "📉"} 信雅达{"上穿" if up else "下穿"} MA{n}',
                 f'现价 {p:.2f}，MA{n}={v:.2f}，涨跌幅 {q["pct"]:+.2f}%，时间 {q["time"]}')
        state[key] = cond

    # 涨跌幅
    if RULES['pct'] > 0:
        cond = abs(q['pct']) >= RULES['pct']
        if cond and not state.get('pct'):
            push(f'⚡ 信雅达涨跌幅 {q["pct"]:+.2f}%',
                 f'现价 {p:.2f}，已达到 ±{RULES["pct"]}% 提醒线')
        state['pct'] = cond

    # 指定价位
    for t in RULES['prices']:
        cond = p >= t['price'] if t['dir'] == 'above' else p <= t['price']
        key = f"tgt{t['dir']}{t['price']}"
        if cond and not state.get(key):
            push(f'{"🚀 信雅达涨至" if t["dir"] == "above" else "⏬ 信雅达跌至"} {t["price"]}',
                 f'现价 {p:.2f}，涨跌幅 {q["pct"]:+.2f}%')
        state[key] = cond

    return f'[{time.strftime("%H:%M:%S")}] 现价 {p:.2f} ({q["pct"]:+.2f}%)'


def main():
    once = '--once' in sys.argv
    state = load_state()
    print(f'监控启动：{CODE} · {"单次检查模式" if once else f"每 {INTERVAL}s 轮询"}')
    while True:
        try:
            print(check_once(state))
            save_state(state)
        except KeyboardInterrupt:
            print('已停止')
            break
        except Exception as e:
            print(f'[错误] {e}')
        if once:
            break
        time.sleep(INTERVAL)


if __name__ == '__main__':
    main()
