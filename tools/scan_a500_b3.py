#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中证A500（000510.SH）日线「三买」批量扫描脚本。

功能：
1. 自动从 中证指数公司 (CSIndex) 拉取最新 000510（中证A500）500 只成分股名单并本地缓存。
2. 并发拉取日线 K 线（支持 sina 国内直连 / yahoo 前复权，默认 sina 速度快；带当日缓存）。
3. 复用本仓 core.analyze.analyze() 与 core.signals.signals() 输出：
   - 中证A500 指数本身当下缠论结构
   - A 档：近期已触发「三买」且仍守在对应 ZG 上方
   - B 档：已站上最新笔中枢/段中枢 ZG（0% ~ max_dist%）且当前大波段向上（等回调不破 ZG）
   - C 档：紧贴 ZG 下方（-3% ~ 0%）且大波段向上（等放量突破）
4. 输出终端汇总 + Markdown 报告（out/a500_b3_report.md）+ JSON（out/a500_b3_report.json）。

依赖：pip install xlrd （用于解析 CSIndex 官方 .xls 成分股表）

常用命令：
    python3 tools/scan_a500_b3.py                     # 扫全量 500 只（默认 sina）
    python3 tools/scan_a500_b3.py --source yahoo      # 改用 Yahoo Finance（带 adjclose 前复权）
    python3 tools/scan_a500_b3.py --limit 50          # 先试跑前 50 只
    python3 tools/scan_a500_b3.py --refresh           # 忽略今日缓存强制重拉
    python3 tools/scan_a500_b3.py --pen new           # 改用新笔口径
"""
import os
import sys
import json
import time
import argparse
import datetime
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

OUT = os.environ.get("CHANLUN_OUT") or os.path.join(REPO, "out")
os.makedirs(OUT, exist_ok=True)
from core.analyze import analyze
from core.signals import signals as calc_signals

CSINDEX_URL = "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/cons/000510cons.xls"
CACHE_DIR = os.path.join(OUT, "a500_cache")
CONS_CACHE = os.path.join(CACHE_DIR, "000510_cons.json")


def fmt_date(ms):
    return datetime.datetime.fromtimestamp(
        ms / 1000, datetime.timezone(datetime.timedelta(hours=8))
    ).strftime("%Y-%m-%d")


def fetch_constituents(refresh=False):
    os.makedirs(CACHE_DIR, exist_ok=True)
    if not refresh and os.path.exists(CONS_CACHE):
        age = time.time() - os.path.getmtime(CONS_CACHE)
        if age < 86400:
            return json.load(open(CONS_CACHE, encoding="utf-8"))

    try:
        import xlrd
    except ImportError as e:
        raise SystemExit("缺少 xlrd 依赖，请先执行: python3 -m pip install xlrd") from e

    req = urllib.request.Request(CSINDEX_URL, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=20).read()
    wb = xlrd.open_workbook(file_contents=raw)
    sh = wb.sheet_by_index(0)

    items = []
    for r in range(1, sh.nrows):
        row = sh.row_values(r)
        code = str(row[4]).strip().zfill(6)
        name = str(row[5]).strip()
        exch_raw = str(row[7]).strip()
        if "上海" in exch_raw or code.startswith(("6", "9", "5")):
            exch = "SH"
        else:
            exch = "SZ"
        items.append({"code": code, "name": name, "exch": exch, "symbol": f"{code}.{exch}"})

    with open(CONS_CACHE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    return items


# 紧扣中证A500扫描主线整理的 ETF 观察池（按新浪财经国内源 + 近20日流动性精选）
ETF_POOL = [
    {"tier_group": "底座宽基", "code": "159338", "exch": "SZ", "symbol": "159338.SZ", "name": "中证A500ETF(国泰)"},
    {"tier_group": "第一梯队·红利与细分", "code": "512890", "exch": "SH", "symbol": "512890.SH", "name": "红利低波ETF(华泰柏瑞)"},
    {"tier_group": "第一梯队·红利与细分", "code": "510880", "exch": "SH", "symbol": "510880.SH", "name": "红利ETF(华泰柏瑞)"},
    {"tier_group": "第一梯队·红利与细分", "code": "512800", "exch": "SH", "symbol": "512800.SH", "name": "银行ETF(华宝)"},
    {"tier_group": "第一梯队·红利与细分", "code": "515220", "exch": "SH", "symbol": "515220.SH", "name": "煤炭ETF(国泰)"},
    {"tier_group": "第一梯队·红利与细分", "code": "159870", "exch": "SZ", "symbol": "159870.SZ", "name": "化工ETF(鹏华)"},
    {"tier_group": "第一梯队·红利与细分", "code": "159930", "exch": "SZ", "symbol": "159930.SZ", "name": "能源ETF(汇添富)"},
    {"tier_group": "第一梯队·红利与细分", "code": "159662", "exch": "SZ", "symbol": "159662.SZ", "name": "交运ETF(南方)"},
    {"tier_group": "第二梯队·制造与医药", "code": "159611", "exch": "SZ", "symbol": "159611.SZ", "name": "电力ETF(广发)"},
    {"tier_group": "第二梯队·制造与医药", "code": "159326", "exch": "SZ", "symbol": "159326.SZ", "name": "电网设备ETF(华夏)"},
    {"tier_group": "第二梯队·制造与医药", "code": "512010", "exch": "SH", "symbol": "512010.SH", "name": "医药ETF(易方达)"},
    {"tier_group": "第二梯队·制造与医药", "code": "560280", "exch": "SH", "symbol": "560280.SH", "name": "工程机械ETF(广发)"},
    {"tier_group": "第二梯队·制造与医药", "code": "560080", "exch": "SH", "symbol": "560080.SH", "name": "中药ETF(汇添富)"},
]


def fetch_bars_sina(code, exch, datalen=480):
    prefix = "sh" if exch == "SH" else "sz"
    url = (
        f"https://quotes.sina.cn/cn/api/json_v2.php/"
        f"CN_MarketDataService.getKLineData?symbol={prefix}{code}&scale=240&ma=no&datalen={datalen}"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
    if not isinstance(raw, list):
        return []
    bars = []
    for d in raw:
        dt = datetime.datetime.strptime(d["day"], "%Y-%m-%d").replace(
            tzinfo=datetime.timezone(datetime.timedelta(hours=8))
        )
        bars.append({
            "t": int(dt.timestamp() * 1000),
            "o": float(d["open"]),
            "h": float(d["high"]),
            "l": float(d["low"]),
            "c": float(d["close"]),
            "v": float(d.get("volume", 0) or 0),
        })
    return bars


def fetch_bars_yahoo(code, exch, rng="2y"):
    suffix = "SS" if exch == "SH" else "SZ"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.{suffix}?range={rng}&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
    res = raw["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    adj_list = res["indicators"].get("adjclose", [{}])[0].get("adjclose")
    bars = []
    for i, t in enumerate(ts):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        if adj_list and adj_list[i] is not None and c > 0:
            ratio = adj_list[i] / c
            o, h, l, c = o * ratio, h * ratio, l * ratio, adj_list[i]
        bars.append({
            "t": int(t) * 1000,
            "o": round(float(o), 4),
            "h": round(float(h), 4),
            "l": round(float(l), 4),
            "c": round(float(c), 4),
        })
    return bars


def load_bars(code, exch, source="sina", refresh=False):
    today = datetime.date.today().isoformat()
    cache_file = os.path.join(CACHE_DIR, f"{source}_{today}_{code}_{exch}.json")
    if not refresh and os.path.exists(cache_file):
        return json.load(open(cache_file, encoding="utf-8"))
    bars = fetch_bars_yahoo(code, exch) if source == "yahoo" else fetch_bars_sina(code, exch)
    if bars:
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(bars, f, ensure_ascii=False)
    return bars


def analyze_one(item, source, pen, max_dist, recent_days, refresh, tick=0.01):
    code, name, exch, symbol = item["code"], item["name"], item["exch"], item["symbol"]
    dec = 3 if tick < 0.01 else 2
    try:
        bars = load_bars(code, exch, source=source, refresh=refresh)
        if len(bars) < 80:
            return {"symbol": symbol, "name": name, "error": f"K线不足({len(bars)})"}
        r = analyze(bars, tick=tick, pen=pen)
        sig_seg = calc_signals(r, level="seg")
        sig_pen = calc_signals(r, level="pen")
    except Exception as e:
        return {"symbol": symbol, "name": name, "error": str(e)}

    close = bars[-1]["c"]
    last_date = fmt_date(bars[-1]["t"])
    cutoff_ms = bars[-1]["t"] - recent_days * 86400 * 1000

    # 近 20 日日均成交额（亿元，仅当源含 volume 时计算）
    recent_20 = bars[-20:]
    if any(b.get("v", 0) > 0 for b in recent_20):
        avg_amt_yi = round(sum(b["c"] * b.get("v", 0) for b in recent_20) / len(recent_20) / 1e8, 2)
    else:
        avg_amt_yi = None

    last_seg = r["segs"][-1] if r["segs"] else None
    seg_dir = last_seg["dir"] if last_seg else "none"
    sc = r["seg_centers"][-1] if r["seg_centers"] else None
    pc = r["centers"][-1] if r["centers"] else None

    sc_zg = sc["ZG"] if sc else None
    pc_zg = pc["ZG"] if pc else None
    dist_sc = (close - sc_zg) / sc_zg * 100 if sc_zg else None
    dist_pc = (close - pc_zg) / pc_zg * 100 if pc_zg else None

    # A 档：近期已触发三买且仍守在对应 ZG 上方
    recent_b3 = []
    for lv, sigs, center in (("seg", sig_seg, sc), ("pen", sig_pen, pc)):
        for s in sigs:
            if s["kind"] == "三买" and bars[s["bar"]]["t"] >= cutoff_ms:
                recent_b3.append({
                    "level": lv,
                    "date": fmt_date(bars[s["bar"]]["t"]),
                    "price": round(s["price"], dec),
                    "confirmed": bool(s.get("confirmed")),
                })

    # 判定分档
    tier = "other"
    if recent_b3:
        tier = "A"
    elif seg_dir == "up":
        best_dist = dist_pc if dist_pc is not None else dist_sc
        if best_dist is not None and 0.0 <= best_dist <= max_dist:
            tier = "B"
        elif best_dist is not None and -3.0 <= best_dist < 0.0:
            tier = "C"

    # 额外检查：大级别段中枢也刚站上（共振加分）
    both_above = bool(dist_sc is not None and dist_pc is not None and dist_sc >= 0 and dist_pc >= 0)

    out = {
        "symbol": symbol,
        "name": name,
        "date": last_date,
        "close": round(close, dec),
        "n_bars": len(bars),
        "seg_dir": seg_dir,
        "sc_zd": round(sc["ZD"], dec) if sc else None,
        "sc_zg": round(sc_zg, dec) if sc_zg else None,
        "dist_sc": round(dist_sc, 2) if dist_sc is not None else None,
        "pc_zd": round(pc["ZD"], dec) if pc else None,
        "pc_zg": round(pc_zg, dec) if pc_zg else None,
        "dist_pc": round(dist_pc, 2) if dist_pc is not None else None,
        "both_above": both_above,
        "recent_b3": recent_b3,
        "tier": tier,
        "avg_amt_yi": avg_amt_yi,
    }
    if "tier_group" in item:
        out["tier_group"] = item["tier_group"]
    return out


def main():
    ap = argparse.ArgumentParser(description="中证A500（000510.SH）日线「三买」批量扫描")
    ap.add_argument("--source", choices=["sina", "yahoo"], default="sina", help="数据源（默认 sina）")
    ap.add_argument("--pen", choices=["old", "new"], default="old", help="成笔口径（默认 old 老笔）")
    ap.add_argument("--max-dist", type=float, default=20.0, help="B 档距 ZG 上方最大百分比（默认 20）")
    ap.add_argument("--recent-days", type=int, default=20, help="A 档回溯天数（默认 20）")
    ap.add_argument("--limit", type=int, default=0, help="仅扫描前 N 只（0 = 全量 500 只）")
    ap.add_argument("--workers", type=int, default=6, help="并发线程数（默认 6）")
    ap.add_argument("--refresh", action="store_true", help="忽略今日 K 线缓存强制重拉")
    ap.add_argument("--refresh-cons", action="store_true", help="强制刷新成分股名单")
    args = ap.parse_args()

    print(f"[1/3] 读取中证A500成分股名单...")
    cons = fetch_constituents(refresh=args.refresh_cons)
    if args.limit > 0:
        cons = cons[: args.limit]
    print(f"      共 {len(cons)} 只标的 | 数据源={args.source} | 口径={'老' if args.pen=='old' else '新'}笔")

    # 同时看 A500 指数本身状态
    idx_info = analyze_one(
        {"code": "000510", "name": "中证A500指数", "exch": "SH", "symbol": "000510.SH"},
        source=args.source, pen=args.pen, max_dist=args.max_dist,
        recent_days=args.recent_days, refresh=args.refresh,
    )
    if "error" not in idx_info:
        print(
            f"[大盘] 中证A500 ({idx_info['date']}) 收盘 {idx_info['close']} | "
            f"当前大段={idx_info['seg_dir']} | "
            f"笔ZG={idx_info['pc_zg']} ({idx_info['dist_pc']}%) | "
            f"段ZG={idx_info['sc_zg']} ({idx_info['dist_sc']}%)"
        )

    # 扫描 ETF 观察池（统一走国内新浪源 + tick=0.001，避免场内 ETF 漏数据/复权异常）
    print(f"[2/4] 扫描 ETF 观察池（共 {len(ETF_POOL)} 只，国内源=sina）...")
    etf_results = []
    for it in ETF_POOL:
        er = analyze_one(
            it, source="sina", pen=args.pen, max_dist=args.max_dist,
            recent_days=args.recent_days, refresh=args.refresh, tick=0.001,
        )
        if "error" not in er:
            etf_results.append(er)
        else:
            print(f"      [ETF 跳过] {it['name']} ({it['symbol']}): {er['error']}")

    print(f"[3/4] 并发拉取并计算成分股缠论结构（{args.workers} 线程）...")
    t0 = time.time()
    results = []
    errors = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {
            ex.submit(analyze_one, it, args.source, args.pen, args.max_dist, args.recent_days, args.refresh): it
            for it in cons
        }
        for i, fut in enumerate(as_completed(futs), 1):
            res = fut.result()
            if "error" in res:
                errors.append(res)
            else:
                results.append(res)
            if i % 50 == 0 or i == len(cons):
                print(f"      进度 {i}/{len(cons)}（成功 {len(results)} / 失败 {len(errors)}，耗时 {time.time()-t0:.1f}s）")

    tier_a = sorted([x for x in results if x["tier"] == "A"], key=lambda x: x["recent_b3"][-1]["date"], reverse=True)
    tier_b = sorted(
        [x for x in results if x["tier"] == "B"],
        key=lambda x: (not x["both_above"], x["dist_pc"] if x["dist_pc"] is not None else 999),
    )
    tier_c = sorted(
        [x for x in results if x["tier"] == "C"],
        key=lambda x: abs(x["dist_pc"] if x["dist_pc"] is not None else 999),
    )

    print(f"[4/4] 筛选完成：ETF {len(etf_results)} 只 | A档(近期三买) {len(tier_a)} 只 | B档(上方等回踩) {len(tier_b)} 只 | C档(贴沿待突破) {len(tier_c)} 只")

    def fmt_row(x):
        sc_s = f"{x['sc_zg']:.2f}({x['dist_sc']:+.1f}%)" if x["sc_zg"] is not None else "无"
        pc_s = f"{x['pc_zg']:.2f}({x['dist_pc']:+.1f}%)" if x["pc_zg"] is not None else "无"
        star = "★共振 " if x["both_above"] else ""
        b3 = " / ".join(f"{b['level']}:{b['date']}({b['price']})" for b in x["recent_b3"]) or "-"
        return f"| {star}{x['name']} | {x['symbol']} | {x['close']:.2f} | {pc_s} | {sc_s} | {b3} |"

    def fmt_etf_status(x):
        if x["tier"] == "A":
            return "A档:三买"
        if x["tier"] == "B":
            return "B档:★共振" if x["both_above"] else "B档:上方等回踩"
        if x["tier"] == "C":
            return "C档:贴沿待突破"
        return "下跌/箱体内" if x["seg_dir"] == "down" else "区间震荡"

    def fmt_etf_row(x):
        sc_s = f"{x['sc_zg']:.3f}({x['dist_sc']:+.1f}%)" if x["sc_zg"] is not None else "无"
        pc_s = f"{x['pc_zg']:.3f}({x['dist_pc']:+.1f}%)" if x["pc_zg"] is not None else "无"
        amt = x.get("avg_amt_yi")
        amt_s = f"{amt:.2f}亿" + ("⚠" if amt < 1.0 else "") if amt is not None else "-"
        b3 = " / ".join(f"{b['level']}:{b['date']}({b['price']})" for b in x["recent_b3"]) or "-"
        return f"| {x.get('tier_group','')} | {x['name']} | {x['symbol']} | {x['close']:.3f} | {amt_s} | {x['seg_dir']} | {pc_s} | {sc_s} | {fmt_etf_status(x)} | {b3} |"

    lines = [
        f"# 中证A500（000510.SH）日线「三买」扫描报告",
        f"",
        f"- 扫描时间：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- 样本数量：ETF {len(etf_results)} 只 ｜ 成分股 {len(results)} / {len(cons)} 只（失败 {len(errors)} 只）",
        f"- 数据源：ETF 统一 `sina`（国内源）｜ 成分股 `{args.source}`（{'前复权' if args.source == 'yahoo' else '不复权，适合初筛；精看建议加 --source yahoo'}）｜ 成笔：`{'老笔' if args.pen == 'old' else '新笔'}`",
    ]
    if "error" not in idx_info:
        lines.append(
            f"- **大盘背景（中证A500）**：截至 `{idx_info['date']}` 收盘 `{idx_info['close']}`，"
            f"当前大段 `{idx_info['seg_dir']}`，笔中枢 `ZG={idx_info['pc_zg']}`（`{idx_info['dist_pc']}%`），"
            f"段中枢 `ZG={idx_info['sc_zg']}`（`{idx_info['dist_sc']}%`）"
        )
    lines += [
        "",
        f"## ETF 观察池（国内源 sina，{len(etf_results)} 只）",
        "| 分组 | 名称 | 代码 | 收盘 | 20日均额 | 大段 | 笔ZG(距离) | 段ZG(距离) | 状态 | 近期三买 |",
        "|---|---|---|---:|---:|---|---|---|---|---|",
        *([fmt_etf_row(x) for x in etf_results] or ["| 暂无 | - | - | - | - | - | - | - | - | - |"]),
        "",
        f"## A 档：近 {args.recent_days} 天已触发「三买」（{len(tier_a)} 只）",
        "| 名称 | 代码 | 收盘 | 笔ZG(距离) | 段ZG(距离) | 三买记录 |",
        "|---|---|---:|---|---|---|",
        *([fmt_row(x) for x in tier_a] or ["| 暂无 | - | - | - | - | - |"]),
        "",
        f"## B 档：大段向上 + 已站上 ZG（0% ~ +{args.max_dist:.0f}%，等回踩不破）（{len(tier_b)} 只）",
        "| 名称 | 代码 | 收盘 | 笔ZG(距离) | 段ZG(距离) | 三买记录 |",
        "|---|---|---:|---|---|---|",
        *([fmt_row(x) for x in tier_b] or ["| 暂无 | - | - | - | - | - |"]),
        "",
        f"## C 档：大段向上 + 紧贴 ZG 下方（-3% ~ 0%，盯突破）（{len(tier_c)} 只）",
        "| 名称 | 代码 | 收盘 | 笔ZG(距离) | 段ZG(距离) | 三买记录 |",
        "|---|---|---:|---|---|---|",
        *([fmt_row(x) for x in tier_c] or ["| 暂无 | - | - | - | - | - |"]),
        "",
        "> 提示：`★共振` 表示价格同时站在最新笔中枢与大线段中枢上沿 `ZG` 上方；ETF 成交额后带 `⚠` 表示近 20 日均额低于 1 亿元（注意盘中滑点/折溢价）。以上仅作技术结构初筛，不构成投资建议。",
    ]

    md_path = os.path.join(OUT, "a500_b3_report.md")
    json_path = os.path.join(OUT, "a500_b3_report.json")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(
            {"index": idx_info, "etfs": etf_results, "tier_a": tier_a, "tier_b": tier_b, "tier_c": tier_c, "errors": errors},
            f, ensure_ascii=False, indent=2,
        )

    print(f"\n报告已保存：\n  - {md_path}\n  - {json_path}")


if __name__ == "__main__":
    main()
