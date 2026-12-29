# -*- coding: utf-8 -*-
"""一次性回填：按日期逐日汇总全市场两融数据，写入 market_history.json。"""
import json
import time
import urllib.parse
import urllib.request

BASE = 'https://datacenter-web.eastmoney.com/api/data/v1/get'
DAYS = 120          # 回填最近 120 个交易日
SLEEP = 0.3


def http_get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=15).read().decode('utf-8', 'ignore')


def get_trade_dates():
    url = ('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh510300,day,,,{},'
           .format(DAYS))
    j = json.loads(http_get(url))
    rows = j['data']['sh510300'].get('day') or j['data']['sh510300'].get('qfqday')
    return [r[0] for r in rows]


def day_total(date_str):
    filt = urllib.parse.quote(f"(DATE='{date_str}')")
    cols = 'RZYE,RQYE,RZMRE,RZJME'
    url = ('{}?reportName=RPTA_WEB_RZRQ_GGMX&columns={}&filter={}&pageNumber=1'
           '&pageSize=500&source=WEB&client=WEB'.format(BASE, cols, filt))
    j = json.loads(http_get(url))
    if not j.get('success') or not j.get('result'):
        return None
    pages = j['result'].get('pages') or 1
    tot = {'rzye': 0.0, 'rqye': 0.0, 'rzmre': 0.0, 'rzjme': 0.0}
    def acc(data):
        for r in data:
            for k in tot:
                tot[k] += float(r.get(k.upper()) or 0)
    acc(j['result']['data'])
    for p in range(2, pages + 1):
        time.sleep(SLEEP)
        u = ('{}?reportName=RPTA_WEB_RZRQ_GGMX&columns={}&filter={}&pageNumber={}'
             '&pageSize=500&source=WEB&client=WEB'.format(BASE, cols, filt, p))
        jp = json.loads(http_get(u))
        if jp.get('success') and jp.get('result'):
            acc(jp['result']['data'])
    return {'date': date_str,
            'rzye': tot['rzye'], 'rqye': tot['rqye'],
            'rzmre': tot['rzmre'], 'rzjme': tot['rzjme']}


def main():
    dates = get_trade_dates()
    print(f'回填 {len(dates)} 个交易日: {dates[0]} ~ {dates[-1]}')
    try:
        hist = json.load(open('market_history.json', encoding='utf-8'))
    except Exception:
        hist = []
    by_date = {h['date']: h for h in hist}
    done = 0
    for i, d in enumerate(dates, 1):
        if d in by_date:
            done += 1
            continue
        try:
            rec = day_total(d)
            if rec:
                by_date[d] = rec
                done += 1
        except Exception as e:
            print(f'  {d} 失败: {e}')
        if i % 10 == 0:
            print(f'  进度 {i}/{len(dates)}')
        time.sleep(SLEEP)
    out = [by_date[d] for d in sorted(by_date)]
    out = out[-200:]
    with open('market_history.json', 'w', encoding='utf-8') as fp:
        json.dump(out, fp, ensure_ascii=False)
    print(f'完成：共 {len(out)} 条（新填充 {done} 天），范围 {out[0]["date"]} ~ {out[-1]["date"]}')
    print('最近3天：')
    for r in out[-3:]:
        print(f"  {r['date']} 融资 {r['rzye']/1e12:.4f}万亿 净买 {r['rzjme']/1e8:.1f}亿")


if __name__ == '__main__':
    main()
