# -*- coding: utf-8 -*-
"""
monitor.py — 自选股行情监控 + Server 酱微信推送（对 watch.json 里的每一只股票生效）

两种运行方式：
  1. 本地常驻：python monitor.py（每 INTERVAL 秒轮询，Ctrl+C 停止）
  2. 单次检查：python monitor.py --once（GitHub Actions 用，跑一轮即退出）

股票清单：本目录 watch.json（GitHub Actions 模式下改仓库里的 watch.json 即可增删）。
提醒规则（RULES）对清单内所有股票统一生效；每只股票独立记忆提醒状态，
持久化在 monitor_state.json，条件解除前不会重复推送。
SendKey 从环境变量 SCTKEY 或本目录 sct_key.txt 读取。
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ================= 配置区 =================
SENDKEY = os.environ.get('SCTKEY', '')
if not SENDKEY:
    try:
        SENDKEY = open(os.path.join(BASE_DIR, 'sct_key.txt'), encoding='utf-8').read().strip()
    except FileNotFoundError:
        pass
INTERVAL = 5                    # 本地常驻模式的轮询间隔（秒）

RULES = {
    'ma': [5, 10, 20],          # 关注哪些均线（5/10/15/20/30 任选）
    'ma_dir': 'both',           # both=双向穿越, up=仅上穿, down=仅下穿
    'pct': 3.0,                 # 涨跌幅触发线（%），0 表示关闭
    'margin_drop': 5.0,         # 融资余额单日降幅提醒（%），0 表示关闭
    'prices': [                 # 指定价位提醒（任意一只股票到达都触发）
        # {'price': 12.50, 'dir': 'above'},   # 涨到 12.50 提醒
        # {'price': 10.80, 'dir': 'below'},   # 跌到 10.80 提醒
    ],
}
# =======================================

QUOTE_BASE = 'https://qt.gtimg.cn/q='
KLINE_URL = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={},day,,,40,qfq'
WATCH_FILE = os.path.join(BASE_DIR, 'watch.json')
STATE_FILE = os.path.join(BASE_DIR, 'monitor_state.json')


def load_watch():
    """股票清单：watch.json（如 ["sh600571", "sh600519"]），失败则退回信雅达"""
    try:
        data = json.load(open(WATCH_FILE, encoding='utf-8'))
        if isinstance(data, list) and data:
            return [c.strip().lower() for c in data if isinstance(c, str) and c.strip()]
    except Exception:
        pass
    return ['sh600571']


def http_get(url, encoding='utf-8'):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=10).read().decode(encoding, 'ignore')


def get_quotes(codes):
    """一次请求拉取多只股票实时行情"""
    text = http_get(f'{QUOTE_BASE}{",".join(codes)}&_={int(time.time())}', encoding='gbk')
    out = {}
    for m in re.finditer(r'v_(\w+)="([^"]*)"', text):
        f = m.group(2).split('~')
        if len(f) < 35 or not f[1]:
            continue
        out[m.group(1)] = {
            'name': f[1], 'price': float(f[3]), 'pct': float(f[32]), 'time': f[30],
        }
    return out


def get_closes(code):
    """返回 (收盘价列表, 最后交易日yyyymmdd)，收盘含今日实时价处理由调用方决定"""
    d = json.loads(http_get(KLINE_URL.format(code)))['data'][code]
    rows = d.get('qfqday') or d['day']
    return [float(r[2]) for r in rows], rows[-1][0].replace('-', '')


def get_margin(code, n=2):
    """东方财富融资融券个股明细，返回最近 n 个交易日（最新在前）"""
    sc = re.sub(r'^(sh|sz|bj)', '', code)
    filt = urllib.parse.quote(f'(SCODE="{sc}")')
    url = ('https://datacenter-web.eastmoney.com/api/data/v1/get?'
           'reportName=RPTA_WEB_RZRQ_GGMX&columns=ALL&filter={}'
           '&pageNumber=1&pageSize={}&sortTypes=-1&sortColumns=DATE&source=WEB&client=WEB'
           .format(filt, n))
    try:
        j = json.loads(http_get(url))
        if not j.get('success') or not j.get('result'):
            return []
        return j['result']['data'] or []
    except Exception:
        return []


def get_market_totals():
    """汇总全市场两融：对个股明细当日全部记录求和，返回最新交易日的合计"""
    total_rzye = total_rqye = total_rzmre = total_rzjme = 0.0
    date = ''
    page = 1
    while page <= 12:
        url = ('https://datacenter-web.eastmoney.com/api/data/v1/get?'
               'reportName=RPTA_WEB_RZRQ_GGMX&columns=SCODE,DATE,RZYE,RQYE,RZMRE,RZJME'
               '&pageNumber={}&pageSize=500&sortTypes=-1&sortColumns=DATE&source=WEB&client=WEB'
               .format(page))
        j = json.loads(http_get(url))
        if not j.get('success') or not j.get('result') or not j['result'].get('data'):
            break
        for r in j['result']['data']:
            d = str(r.get('DATE') or '')[:10]
            if not d:
                continue
            if not date:
                date = d
            if d != date:          # 只累加最新一个交易日
                continue
            total_rzye += r.get('RZYE') or 0
            total_rqye += r.get('RQYE') or 0
            total_rzmre += r.get('RZMRE') or 0
            total_rzjme += r.get('RZJME') or 0
        if page >= (j['result'].get('pages') or 1):
            break
        page += 1
    return {'date': date, 'rzye': total_rzye, 'rqye': total_rqye, 'rzmre': total_rzmre, 'rzjme': total_rzjme}


HISTORY_FILE = os.path.join(BASE_DIR, 'market_history.json')
VALUATION_FILE = os.path.join(BASE_DIR, 'valuation.json')


TURNOVER_FILE = os.path.join(BASE_DIR, 'turnover_history.json')


def get_turnover():
    """沪深两市当日成交额合计（腾讯指数行情 f37=成交额(万元)，换算为亿元）。
    东财 push2his 在 Actions 上连不通，腾讯可用，故用实时行情字段。"""
    text = http_get(f'{QUOTE_BASE}sh000001,sz399001&_={int(time.time())}', encoding='gbk')
    total = 0.0
    quote_date = ''
    quote_hhmm = ''
    for m in re.finditer(r'v_\w+="([^"]*)"', text):
        f = m.group(1).split('~')
        if len(f) < 38 or not f[1]:
            continue
        total += float(f[37] or 0)
        if not quote_date:
            quote_date = f[30][:8]
            quote_hhmm = f[30][8:12]
    return {'date': f'{quote_date[:4]}-{quote_date[4:6]}-{quote_date[6:8]}',
            'hhmm': quote_hhmm,
            'amount': total / 1e4}


def record_turnover():
    """收盘后记录两市成交额到 turnover_history.json；盘中/开盘前跳过"""
    t = get_turnover()
    today = time.strftime('%Y-%m-%d')
    finished = (t['date'] < today) or (t['hhmm'] >= '1500')
    if not finished:
        print(f"[成交额] {t['date']} 尚未收盘（{t['hhmm']}），跳过记录")
        return False
    try:
        hist = json.load(open(TURNOVER_FILE, encoding='utf-8'))
    except Exception:
        hist = []
    if not hist or hist[-1].get('date') != t['date']:
        hist.append({'date': t['date'], 'amount': round(t['amount'], 1)})
        hist = hist[-120:]
        with open(TURNOVER_FILE, 'w', encoding='utf-8') as fp:
            json.dump(hist, fp, ensure_ascii=False)
        return True
    return False


def _ema(arr, n):
    k = 2 / (n + 1)
    out = [arr[0]]
    e = arr[0]
    for v in arr[1:]:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def calc_macd(closes):
    e12, e26 = _ema(closes, 12), _ema(closes, 26)
    dif = [a - b for a, b in zip(e12, e26)]
    dea = _ema(dif, 9)
    return dif, dea


def check_sse_monthly_macd(state):
    """上证指数月线 MACD 金叉/死叉检测；每自然月最多推送一次"""
    url = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,month,,,500,'
    j = json.loads(http_get(url))
    d = j['data']['sh000001']
    rows = d.get('month') or d.get('qfqmonth')
    dates = [r[0] for r in rows]
    closes = [float(r[2]) for r in rows]
    dif, dea = calc_macd(closes)
    cross_idx, cross_type = -1, ''
    for i in range(len(closes) - 1, 0, -1):
        a, b = dif[i - 1] - dea[i - 1], dif[i] - dea[i]
        if (a < 0 and b >= 0) or (a > 0 and b <= 0):
            cross_idx, cross_type = i, ('金叉' if b > 0 else '死叉')
            break
    if cross_idx <= 0:
        return
    month = dates[cross_idx][:7]
    key = f'sse:macd:{month}'
    if state.get(key):
        return
    state[key] = cross_type
    push(f'{"📈" if cross_type == "金叉" else "📉"} 上证指数月线 MACD{cross_type}',
         f'{month} 月线 DIF {"上穿" if cross_type == "金叉" else "下穿"} DEA'
         f'（DIF={dif[cross_idx]:.2f}，DEA={dea[cross_idx]:.2f}）。'
         f'月线级别信号数年一遇，长线{"看多" if cross_type == "金叉" else "看空"}信号。')
    print(f'[月线MACD] {month} {cross_type} 已推送')


def get_csi300_pe():
    text = http_get(f'{QUOTE_BASE}sh000300&_={int(time.time())}', encoding='gbk')
    f = text.split('="')[1].rstrip('";\r\n ').split('~')
    return float(f[39])


ETF_AMOUNT_FILE = os.path.join(BASE_DIR, 'etf_amount_history.json')


def record_etf_amount():
    """记录 510300 日成交额（亿元）到 etf_amount_history.json（国家队扫货监测用）"""
    text = http_get(f'{QUOTE_BASE}sh510300&_={int(time.time())}', encoding='gbk')
    f = text.split('="')[1].rstrip('";\r\n ').split('~')
    date = f'{f[30][:4]}-{f[30][4:6]}-{f[30][6:8]}'
    today = time.strftime('%Y-%m-%d')
    finished = (date < today) or (f[30][8:12] >= '1500')
    if not finished:
        print(f'[ETF] {date} 尚未收盘，跳过记录')
        return False
    amount = float(f[37] or 0) / 1e4
    try:
        hist = json.load(open(ETF_AMOUNT_FILE, encoding='utf-8'))
    except Exception:
        hist = []
    if not hist or hist[-1].get('date') != date:
        hist.append({'date': date, 'amount': round(amount, 1)})
        hist = hist[-200:]
        with open(ETF_AMOUNT_FILE, 'w', encoding='utf-8') as fp:
            json.dump(hist, fp, ensure_ascii=False)
        return True
    return False


def _ratio(amts, i, window=5):
    if i < window:
        return 0
    avg = sum(amts[i - window:i]) / window
    return amts[i] / avg if avg else 0


def check_national_team_signals(state):
    """国家队动向信号：510300 连续 3 日量比>=2（episode 起点推送一次）；
    若同时指数处于 20 日均线下方且两融企稳，追加底背离预警。"""
    try:
        hist = json.load(open(ETF_AMOUNT_FILE, encoding='utf-8'))
    except Exception:
        hist = []
    if len(hist) < 8:
        return
    amts = [h['amount'] for h in hist]
    n = len(amts)
    ratios = [_ratio(amts, i) for i in (n - 3, n - 2, n - 1)]
    if not all(r >= 2 for r in ratios):
        return
    if _ratio(amts, n - 4) >= 2:
        return                          # 不是 episode 起点（前一天也已放量），避免重复推送
    day = hist[-1]['date']
    key = f'sig:saomai:{day}'
    if state.get(key):
        return
    state[key] = True
    push('🟡 510300 连续放量（国家队动向）',
         f'{hist[-3]["date"]} ~ {day} 三日量比 {ratios[0]:.1f}x / {ratios[1]:.1f}x / {ratios[2]:.1f}x，'
         f'疑似大资金持续扫货，请结合盘面与两融数据确认。')
    print(f'[信号] 持续扫货 {day}')
    # 底背离增强：指数在 20 日均线下方 + 两融企稳
    try:
        k = json.loads(http_get('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000300,day,,,25,'))
        rows = k['data']['sh000300'].get('day') or k['data']['sh000300'].get('qfqday')
        closes = [float(r[2]) for r in rows]
        price = closes[-1]
        ma20 = sum(closes[-20:]) / min(20, len(closes))
        if price <= ma20 * 1.01:
            try:
                mh = json.load(open(HISTORY_FILE, encoding='utf-8'))
                if len(mh) >= 6:
                    m_avg = sum(h['rzye'] for h in mh[-6:-1]) / 5
                    if mh[-1]['rzye'] >= m_avg * 0.999:
                        k2 = f'sig:dibeili:{day}'
                        if not state.get(k2):
                            state[k2] = True
                            push('🟢 底背离预警（指数低位 + 两融企稳 + ETF放量）',
                                 f'沪深300 {price:.0f}（20日均线 {ma20:.0f} 下方），融资余额企稳，'
                                 f'510300 连续放量——历史底部信号组合，建议重点关注。')
                            print(f'[信号] 底背离 {day}')
            except Exception as e:
                print(f'[信号] 底背离判断失败: {e}')
    except Exception as e:
        print(f'[信号] 指数数据失败: {e}')


GOLD_FILE = os.path.join(BASE_DIR, 'gold_history.json')


def record_gold():
    """从新浪全球期货接口抓取伦敦金(XAU)日线，追加到 gold_history.json（页面黄金页历史用）"""
    url = ('https://stock2.finance.sina.com.cn/futures/api/openapi.php/'
           'GlobalFuturesService.getGlobalFuturesDailyKLine?symbol=XAU')
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0', 'Referer': 'https://finance.sina.com.cn'})
    j = json.loads(urllib.request.urlopen(req, timeout=15).read().decode('utf-8', 'ignore'))
    rows = j['result']['data']
    if not rows:
        return False
    last = rows[-1]
    try:
        data = json.load(open(GOLD_FILE, encoding='utf-8'))
    except Exception:
        data = {'xau': []}
    hist = data.get('xau') or []
    if hist and hist[-1].get('d') == last['date']:
        return False
    hist.append({'d': last['date'], 'c': float(last['close'])})
    data['xau'] = hist[-300:]
    with open(GOLD_FILE, 'w', encoding='utf-8') as fp:
        json.dump(data, fp, ensure_ascii=False)
    return True


def get_us_valuation():
    """抓取美股指数 PE。各免费源对数据中心 IP 的封锁情况不一，按可用性逐个尝试。
    若配置了 Alpha Vantage 免费 key（仓库 Secret: ALPHA_KEY），最优先使用。"""
    sources = []
    alpha_key = os.environ.get('ALPHA_KEY', '').strip()
    if alpha_key:
        sources.append(('alphavantage',
                        {'spx': 'SPY', 'ndx': 'QQQ'},
                        'alpha'))
    sources.extend([
        # siblisresearch 实测在 Actions 上稳定可达：USA 大盘 PE 作为标普500参考、纳指100 专属页面
        ('siblis',
         {'spx': ('https://siblisresearch.com/data/pe-ratios-by-country/',
                  r'United States, trailing P/E</div><div class="v">([0-9]+\.[0-9]+)'),
          'ndx': ('https://siblisresearch.com/data/nasdaq-100-pe-ratio/',
                  r'Trailing P/E</div><div class="v">([0-9]+\.[0-9]+)')},
         'raw'),
        ('stockanalysis',
         {'spx': ('https://stockanalysis.com/index/spx/', None),
          'ndx': ('https://stockanalysis.com/index/ndx/', None)},
         'regex_json'),
        ('macrotrends',
         {'spx': ('https://macrotrends.net/stocks/charts/SPY/spdr-sp-500-etf-trust/pe-ratio', None),
          'ndx': ('https://macrotrends.net/stocks/charts/QQQ/invesco-qqq/pe-ratio', None)},
         'regex_text'),
        ('multpl',
         {'spx': ('https://www.multpl.com/s-p-500-pe-ratio', None),
          'ndx': ('https://www.multpl.com/nasdaq-100-pe-ratio', None)},
         'regex_text'),
    ])

    def parse_alpha(symbol):
        url = ('https://www.alphavantage.co/query?function=OVERVIEW&symbol={}&apikey={}'
               .format(symbol, alpha_key))
        j = json.loads(http_get(url))
        pe = j.get('PERatio')
        return float(pe) if pe not in (None, '', 'None') else None

    def parse_regex(html, mode):
        if mode == 'regex_json':
            m = (re.search(r'"peRatio"\s*:\s*"?([0-9]+\.[0-9]+)', html)
                 or re.search(r'PE Ratio[^0-9]{0,40}([0-9]+\.[0-9]+)',
                              re.sub(r'<[^>]+>', ' ', html), re.I))
        else:
            m = re.search(r'P/?E Ratio[^0-9]{0,60}([0-9]+\.[0-9]+)',
                          re.sub(r'<[^>]+>', ' ', html), re.I)
        return float(m.group(1)) if m else None

    out = {}
    for key in ('spx', 'ndx'):
        for name, urls, mode in sources:
            if key in out or key not in urls:
                continue
            try:
                if mode == 'alpha':
                    pe = parse_alpha(urls[key])
                elif mode == 'raw':
                    url, pattern = urls[key]
                    m = re.search(pattern, http_get(url))
                    pe = float(m.group(1)) if m else None
                else:
                    pe = parse_regex(http_get(urls[key][0]), mode)
                if pe:
                    out[key] = pe
                    print(f'[估值] {key} 从 {name} 解析到 PE={pe}')
                    break
                print(f'[估值] {key} {name} 未能解析')
            except Exception as e:
                print(f'[估值] {key} {name} 失败: {e}')
    return out


def record_valuation():
    try:
        data = json.load(open(VALUATION_FILE, encoding='utf-8'))
    except Exception:
        data = {}
    changed = False
    for k, v in get_us_valuation().items():
        if not data.get(k) or data[k].get('pe') != v:
            data[k] = {'pe': v, 'date': time.strftime('%Y-%m-%d')}
            changed = True
    # 沪深300 PE 每日累积（页面算历史分位用）
    try:
        pe = get_csi300_pe()
        today = time.strftime('%Y-%m-%d')
        hist = data.get('csi300_hist') or []
        if not hist or hist[-1].get('d') != today:
            hist.append({'d': today, 'pe': round(pe, 2)})
            data['csi300_hist'] = hist[-400:]
            changed = True
    except Exception as e:
        print(f'[估值] 沪深300 PE 记录失败: {e}')
    if changed:
        with open(VALUATION_FILE, 'w', encoding='utf-8') as fp:
            json.dump(data, fp, ensure_ascii=False)
    return changed


def record_market_history(totals):
    """把最新交易日的全市场两融合计追加进 market_history.json（供页面展示历史）"""
    try:
        hist = json.load(open(HISTORY_FILE, encoding='utf-8'))
    except Exception:
        hist = []
    if totals.get('date') and (not hist or hist[-1].get('date') != totals['date']):
        hist.append(totals)
        hist = hist[-120:]
        with open(HISTORY_FILE, 'w', encoding='utf-8') as fp:
            json.dump(hist, fp, ensure_ascii=False)
        return True
    return False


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


def check_stock(code, q, state):
    """对单只股票执行全部规则（state 原地更新，键带 code 前缀）"""
    nm = q['name']
    p = q['price']
    closes, last_date = get_closes(code)
    today = q['time'][:8]
    if last_date == today:                       # 用今日实时价顶替当日收盘，和页面端一致
        closes[-1] = p
    else:
        closes.append(p)

    def ma(n):
        return sum(closes[-n:]) / n if len(closes) >= n else None

    # 均线穿越
    for n in (RULES['ma'] or []):
        v = ma(n)
        if v is None:
            continue
        up = RULES['ma_dir'] != 'down' and p >= v
        down = RULES['ma_dir'] != 'up' and p <= v
        cond = up or down
        key = f'{code}:ma{n}'
        if cond and not state.get(key):
            push(f'{"📈" if up else "📉"} {nm}{"上穿" if up else "下穿"} MA{n}',
                 f'现价 {p:.2f}，MA{n}={v:.2f}，涨跌幅 {q["pct"]:+.2f}%，时间 {q["time"]}')
        state[key] = cond

    # 涨跌幅
    if RULES['pct'] > 0:
        cond = abs(q['pct']) >= RULES['pct']
        key = f'{code}:pct'
        if cond and not state.get(key):
            push(f'⚡ {nm} 涨跌幅 {q["pct"]:+.2f}%',
                 f'现价 {p:.2f}，已达到 ±{RULES["pct"]}% 提醒线')
        state[key] = cond

    # 指定价位（每只股票独立判断）
    for t in (RULES['prices'] or []):
        cond = p >= t['price'] if t['dir'] == 'above' else p <= t['price']
        key = f"{code}:tgt{t['dir']}{t['price']}"
        if cond and not state.get(key):
            push(f'{"🚀" if t["dir"] == "above" else "⏬"} {nm}{"涨至" if t["dir"] == "above" else "跌至"} {t["price"]}',
                 f'现价 {p:.2f}，涨跌幅 {q["pct"]:+.2f}%')
        state[key] = cond

    # 融资余额单日降幅（两融踩踏预警，T-1 数据）
    if RULES.get('margin_drop', 0) > 0:
        rows = get_margin(code, 2)
        if len(rows) >= 2 and rows[0].get('RZYE') and rows[1].get('RZYE'):
            drop = (rows[1]['RZYE'] - rows[0]['RZYE']) / rows[1]['RZYE'] * 100
            cond = drop >= RULES['margin_drop']
            key = f'{code}:mdd'
            if cond and not state.get(key):
                push(f'📉 {nm} 融资余额单日下降 {drop:.2f}%',
                     f'融资余额 {rows[1]["RZYE"] / 1e8:.2f}亿 -> {rows[0]["RZYE"] / 1e8:.2f}亿'
                     f'（{str(rows[0]["DATE"])[:10]}），降幅超 {RULES["margin_drop"]}%，杠杆资金可能在撤退')
            state[key] = cond


def check_once(state):
    """执行一轮检查，返回日志字符串"""
    watch = load_watch()
    quotes = get_quotes(watch)
    lines = []
    for code in watch:
        q = quotes.get(code)
        if not q:
            lines.append(f'[{time.strftime("%H:%M:%S")}] {code} 行情获取失败')
            continue
        try:
            check_stock(code, q, state)
            lines.append(f'[{time.strftime("%H:%M:%S")}] {q["name"]} {q["price"]:.2f} ({q["pct"]:+.2f}%)')
        except Exception as e:
            lines.append(f'[{time.strftime("%H:%M:%S")}] {q["name"]} 检查出错: {e}')
    return '\n'.join(lines)


def main():
    once = '--once' in sys.argv
    state = load_state()
    watch = load_watch()
    print(f'监控启动：{len(watch)} 只自选股 {watch} · {"单次检查模式" if once else f"每 {INTERVAL}s 轮询"}')
    while True:
        try:
            print(check_once(state))
            # 每天记录一次全市场两融合计到 market_history.json（页面数据中心用）
            run_day = time.strftime('%Y-%m-%d')
            if state.get('mkt:recorded') != run_day:
                try:
                    totals = get_market_totals()
                    if record_market_history(totals):
                        print(f'[两融] 已记录 {totals["date"]} 全市场: 融资 {totals["rzye"] / 1e12:.3f}万亿 '
                              f'融券 {totals["rqye"] / 1e8:.1f}亿')
                    state['mkt:recorded'] = run_day
                except Exception as e:
                    print(f'[两融] 全市场汇总失败: {e}')
            # 每天更新美股指数估值（valuation.json，页面估值页用）；失败不标记，下个运行重试
            if state.get('val:recorded') != run_day:
                try:
                    if record_valuation():
                        print('[估值] 已更新标普500/纳斯达克100 PE 及沪深300 历史')
                        state['val:recorded'] = run_day
                    else:
                        print('[估值] 今日暂未获取到数据，下个运行重试')
                except Exception as e:
                    print(f'[估值] 失败: {e}')
            # 月线 MACD 交叉检测（每自然月最多推送一次）
            try:
                check_sse_monthly_macd(state)
            except Exception as e:
                print(f'[月线MACD] 失败: {e}')
            # 国家队动向：510300 成交额记录 + 持续扫货/底背离信号
            try:
                if record_etf_amount():
                    print('[ETF] 已记录 510300 成交额')
                check_national_team_signals(state)
            except Exception as e:
                print(f'[信号] 失败: {e}')
            # 伦敦金日线累积（黄金页历史用）
            try:
                if record_gold():
                    print('[黄金] 已记录伦敦金日线')
            except Exception as e:
                print(f'[黄金] 失败: {e}')
            # 收盘后记录两市成交额（turnover_history.json）
            try:
                if record_turnover():
                    print('[成交额] 已记录两市成交额')
            except Exception as e:
                print(f'[成交额] 失败: {e}')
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
