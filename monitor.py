# -*- coding: utf-8 -*-
"""
monitor.py — 信雅达(600571) 行情监控 + Server 酱微信推送
层级 2 通知：App 关闭、手机锁屏也能收到提醒（微信服务号推送）。

使用方法：
  1. 打开 https://sct.ftqq.com ，用 GitHub 账号登录，拿到 SendKey（免费）
  2. 把 SendKey 填到下面 SENDKEY 处
  3. 保持本脚本一直运行（自己电脑常开即可；想 24 小时可放云服务器）
  4. python monitor.py

规则与页面端一致：均线穿越 / 涨跌幅 / 指定价位，触发一次后需条件解除才再提醒。
"""
import json
import time
import urllib.parse
import urllib.request

# ================= 配置区 =================
import os
CODE = 'sh600571'
# SendKey 从环境变量 SCTKEY 或本目录 sct_key.txt 文件读取（该文件已 gitignore，不会上传）
SENDKEY = os.environ.get('SCTKEY', '')
if not SENDKEY:
    _key_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sct_key.txt')
    try:
        SENDKEY = open(_key_file, encoding='utf-8').read().strip()
    except FileNotFoundError:
        pass
INTERVAL = 5                    # 轮询间隔（秒）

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


def main():
    state = {}
    ma_vals, ma_time = None, 0
    print(f'监控启动：{CODE}，每 {INTERVAL}s 检查一次，Ctrl+C 停止')
    while True:
        try:
            q = get_quote()
            if ma_vals is None or time.time() - ma_time > 60:
                ma_vals = get_ma()
                ma_time = time.time()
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

            print(f'[{time.strftime("%H:%M:%S")}] 现价 {p:.2f} ({q["pct"]:+.2f}%)')
        except KeyboardInterrupt:
            print('已停止')
            break
        except Exception as e:
            print(f'[错误] {e}')
        time.sleep(INTERVAL)


if __name__ == '__main__':
    main()
