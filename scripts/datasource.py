#!/usr/bin/env python3
"""数据层（仅标准库）：抓取、缓存、重试、多源降级。

支持市场：
  - sh / sz : 沪深A股与指数（腾讯 fqkline / mkline 为主，失败降级新浪）
  - bj      : 北交所（新浪 K 线；旧代码 43/83/87 段自动映射到 920 段）
  - hk      : 港股（腾讯 fqkline 日/周线；无 30 分钟线与逐股资金流）

所有函数失败抛出 DataError，由上层决定降级。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_header_lock = __import__("threading").Lock()


class DataError(Exception):
    pass


# ---------------------------------------------------------------- 基础工具
def _http(url: str, referer: str = "https://finance.sina.com.cn/", timeout: int = 12, retries: int = 2) -> bytes:
    """GET 返回原始字节；失败重试 retries 次。"""
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Referer": referer,
                    "Accept": "*/*",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries:
                time.sleep(0.6 * (i + 1))
    raise DataError("请求失败 %s: %s" % (url[:120], last))


def _get_text(url: str, encoding: str = "utf-8", referer: str = "https://finance.sina.com.cn/", timeout: int = 12, retries: int = 2) -> str:
    return _http(url, referer=referer, timeout=timeout, retries=retries).decode(encoding, "ignore")


def _get_json(url: str, **kw):
    txt = _get_text(url, **kw).strip()
    if not txt:
        raise DataError("空响应: " + url[:120])
    try:
        return json.loads(txt)
    except Exception as e:  # noqa: BLE001
        raise DataError("JSON解析失败 %s: %s" % (url[:100], e))


def _cache_path(name: str) -> Path:
    return CACHE_DIR / (re.sub(r"[^0-9A-Za-z_.-]", "_", name) + ".json")


def cache_get(name: str, ttl_seconds: int):
    p = _cache_path(name)
    try:
        if not p.exists():
            return None
        if time.time() - p.stat().st_mtime > ttl_seconds:
            return None
        with p.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def cache_put(name: str, data) -> None:
    p = _cache_path(name)
    tmp = p.with_suffix(".tmp")
    try:
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:  # noqa: BLE001
        pass


def _now() -> datetime:
    return datetime.now()


def _drop_partial(bars, period: str):
    """剔除未收盘的当日/当前周期 K 线，避免半根 K 线扭曲结构。"""
    if not bars:
        return bars
    now = _now()
    if period == "day":
        today = now.strftime("%Y-%m-%d")
        if now.hour * 60 + now.minute < 15 * 60 + 5 and bars[-1]["date"] == today:
            bars = bars[:-1]
    elif period == "30m":
        last = bars[-1]["date"]
        try:
            dt = datetime.strptime(last, "%Y-%m-%d %H:%M")
            if dt + timedelta(minutes=31) > now:
                bars = bars[:-1]
        except Exception:  # noqa: BLE001
            pass
    return bars


def _clean_bars(rows):
    out, seen = [], set()
    for b in rows:
        try:
            d = str(b["date"])[:16]
            if d in seen:
                continue
            o, h, l, c, v = float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"]), float(b["volume"])
            if not (o > 0 and h >= l and c > 0):
                continue
            seen.add(d)
            out.append({"date": d, "open": o, "high": h, "low": l, "close": c, "volume": v})
        except Exception:  # noqa: BLE001
            continue
    out.sort(key=lambda x: x["date"])
    return out


# ---------------------------------------------------------------- 代码解析
INDEX_ALIASES = {
    "上证指数": ("sh000001", "上证指数"),
    "上证": ("sh000001", "上证指数"),
    "深证成指": ("sz399001", "深证成指"),
    "创业板指": ("sz399006", "创业板指"),
    "沪深300": ("sh000300", "沪深300"),
    "中证500": ("sh000905", "中证500"),
    "中证1000": ("sh000852", "中证1000"),
    "北证50": ("bj899050", "北证50"),
    "恒生指数": ("hkHSI", "恒生指数"),
    "恒指": ("hkHSI", "恒生指数"),
    "恒生科技": ("hkHSTECH", "恒生科技"),
    "恒生科技指数": ("hkHSTECH", "恒生科技"),
}

BENCHMARKS = {"sh": "sh000300", "sz": "sh000300", "bj": "bj899050", "hk": "hkHSI"}
BENCH_NAMES = {"sh000300": "沪深300", "bj899050": "北证50", "hkHSI": "恒生指数", "hkHSTECH": "恒生科技"}

# 常见指数代码白名单，用于识别"指数 vs 个股"
_KNOWN_INDEX_CODES = {"sh000001", "sh000300", "sh000905", "sh000852", "sz399001", "sz399006", "bj899050", "hkHSI", "hkHSTECH"}


def market_of(code: str) -> str:
    return code[:2]


def is_index_code(code: str) -> bool:
    return code in _KNOWN_INDEX_CODES


def search_by_name(text: str):
    """新浪联想接口：名称/拼音 → 代码。返回 (fullcode, name) 或 None。"""
    url = "https://suggest3.sinajs.cn/suggest/type=11,12,13,14,15,31,33&key=" + urllib.parse.quote(text)
    try:
        txt = _get_text(url, encoding="gbk", referer="https://finance.sina.com.cn/")
    except DataError:
        return None
    m = re.search(r'suggestvalue="([^"]*)"', txt)
    if not m or not m.group(1).strip():
        return None
    for rec in m.group(1).split(";"):
        parts = rec.split(",")
        if len(parts) < 5:
            continue
        name, full, typ = parts[0], parts[3].lower(), parts[1]
        if re.fullmatch(r"sh\d{6}|sz\d{6}|bj\d{6}|hk[0-9A-Za-z]+", full):
            return full, name
        if typ == "31" and re.fullmatch(r"\d{5}", full):
            return "hk" + full, name
    return None


def resolve(text: str) -> dict:
    """把用户输入解析成规范代码：{'code','market','name','is_index','benchmark'}"""
    raw = (text or "").strip()
    if not raw:
        raise DataError("代码为空")
    if raw in INDEX_ALIASES:
        code, name = INDEX_ALIASES[raw]
        return {"input": raw, "code": code, "market": market_of(code), "name": name,
                "is_index": True, "benchmark": code, "digits": re.sub(r"\D", "", code)}
    low = raw.lower()
    m = re.fullmatch(r"(sh|sz|bj|hk)([0-9a-z]+)", low)
    if m:
        mk, body = m.group(1), m.group(2)
        if mk == "hk":
            code = "hk" + (body.zfill(5) if body.isdigit() else body.upper())
        else:
            if not (body.isdigit() and len(body) == 6):
                raise DataError("代码格式不对: " + raw)
            code = mk + body
        return _finalize(raw, code)
    if re.fullmatch(r"\d{6}", raw):
        if raw[0] == "6":
            code = "sh" + raw
        elif raw[0] in "03":
            code = "sz" + raw
        elif raw[0] in "489":
            code = "bj" + raw
        else:
            raise DataError("无法识别市场: " + raw)
        return _finalize(raw, code)
    if re.fullmatch(r"\d{5}", raw):
        return _finalize(raw, "hk" + raw)
    # 名称检索
    hit = search_by_name(raw)
    if not hit:
        raise DataError("找不到标的: " + raw)
    return _finalize(raw, hit[0])


def _finalize(raw: str, code: str) -> dict:
    mk = market_of(code)
    is_idx = code in _KNOWN_INDEX_CODES
    bench = code if is_idx else BENCHMARKS[mk]
    # 北交所旧代码（43/83/87/88 段）→ 920 新代码
    if mk == "bj" and not is_idx and not code.startswith("bj920"):
        new_code = _map_bj_old_code(code)
        if new_code:
            code = new_code
    return {"input": raw, "code": code, "market": mk, "name": None, "is_index": is_idx,
            "benchmark": bench, "digits": re.sub(r"\D", "", code)}


def _map_bj_old_code(old_code: str):
    """腾讯行情仍能识别旧代码的名称，再用新浪联想拿到 920 新代码。"""
    try:
        q = get_quote([old_code])
        nm = (q.get(old_code) or {}).get("name")
        if not nm:
            return None
        hit = search_by_name(nm)
        if hit and hit[0].startswith("bj920"):
            return hit[0]
    except Exception:  # noqa: BLE001
        pass
    return None


# ---------------------------------------------------------------- 行情快照
def get_quote(codes):
    """腾讯实时快照。codes: ['sh600519', ...]。返回 {code: {name, price, preclose, pct, time, high, low, amount}}"""
    if isinstance(codes, str):
        codes = [codes]
    codes = list(dict.fromkeys(codes))
    out = {}
    # 分批，避免 URL 过长
    for i in range(0, len(codes), 30):
        chunk = codes[i:i + 30]
        txt = _get_text("https://qt.gtimg.cn/q=" + ",".join(chunk), encoding="gbk", referer="https://gu.qq.com/")
        for line in txt.split(";"):
            m = re.search(r'v_([0-9A-Za-z]+)="([^"]*)"', line)
            if not m:
                continue
            code, body = m.group(1).lower(), m.group(2)
            s = body.split("~")
            if len(s) < 6:
                continue
            def f(idx):
                try:
                    return float(s[idx])
                except Exception:  # noqa: BLE001
                    return None
            tm = ""
            for x in s:
                if re.fullmatch(r"\d{4}[-/]\d{2}[-/]\d{2} \d{2}:\d{2}:\d{2}", x) or re.fullmatch(r"\d{14}", x):
                    tm = x
                    break
            rec = {"code": code, "name": s[1], "price": f(3), "preclose": f(4), "open": f(5),
                   "pct": f(32), "high": f(33), "low": f(34), "time": tm}
            # A股字段：37 成交额(万元) 38 换手率 44 总市值(亿) 45 流通市值(亿)
            amt_wan = f(37)
            if mk_code_market(code) != "hk":
                rec["amount"] = (amt_wan or 0.0) * 10000.0
                rec["turnover"] = f(38)
                rec["mktcap_yi"] = f(44)
                rec["nmc_yi"] = f(45)
            out[code] = rec
    return out


def mk_code_market(code: str) -> str:
    return code[:2]


def get_name(code: str) -> str:
    try:
        q = get_quote([code]).get(code)
        return (q or {}).get("name") or ""
    except DataError:
        return ""


# ---------------------------------------------------------------- K 线
def _tx_fqkline(code: str, period: str, count: int, adjust: str):
    # 两个等价主机：web.ifzq 被腾讯 WAF 限频时（返回 HTML 拦截页），自动切换 ifzq 主机重试
    d, last_err = None, None
    for host in ("web.ifzq.gtimg.cn", "ifzq.gtimg.cn"):
        url = "https://%s/appstock/app/fqkline/get?param=%s,%s,,,%d,%s" % (host, code, period, count, adjust)
        try:
            d = _get_json(url, referer="https://gu.qq.com/", retries=1)
            if d.get("code") == 0:
                break
            last_err = "腾讯K线返回错误(%s): %s" % (host, d.get("msg"))
            d = None
        except DataError as e:
            last_err = "%s: %s" % (host, str(e)[:80])
            d = None
    if d is None:
        raise DataError(last_err or ("腾讯K线请求失败: " + code))
    node = (d.get("data") or {}).get(code)
    if not isinstance(node, dict):
        raise DataError("腾讯K线无此代码: " + code)
    keys = [period, "qfq" + period, "hfq" + period]
    rows = None
    for k in keys:
        if isinstance(node.get(k), list) and node.get(k):
            rows = node[k]
            break
    if not rows:
        raise DataError("腾讯K线空数据: " + code)
    out = []
    for r in rows:
        if len(r) < 6:
            continue
        out.append({"date": r[0], "open": r[1], "close": r[2], "high": r[3], "low": r[4], "volume": r[5]})
    return out


def _sina_kline(symbol: str, scale: int, count: int):
    url = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           "CN_MarketData.getKLineData?symbol=%s&scale=%d&ma=no&datalen=%d" % (symbol, scale, count))
    d = _get_json(url)
    if not isinstance(d, list) or not d:
        raise DataError("新浪K线空数据: " + symbol)
    out = []
    for r in d:
        out.append({"date": r.get("day", ""), "open": r.get("open"), "high": r.get("high"),
                    "low": r.get("low"), "close": r.get("close"), "volume": r.get("volume")})
    return out


def _sina_min_kline(symbol: str, scale: int, count: int):
    """新浪分钟线字段名为 day（时间）。"""
    rows = _sina_kline(symbol, scale, count)
    for r in rows:
        r["date"] = str(r["date"])[:16]
    return rows


def _resample_weekly(daily):
    from collections import OrderedDict
    weeks = OrderedDict()
    for b in daily:
        try:
            d = date.fromisoformat(b["date"][:10])
        except Exception:  # noqa: BLE001
            continue
        iso = d.isocalendar()
        key = (iso[0], iso[1])
        w = weeks.get(key)
        if not w:
            weeks[key] = {"date": b["date"][:10], "open": b["open"], "high": b["high"],
                          "low": b["low"], "close": b["close"], "volume": b["volume"]}
        else:
            w["date"] = b["date"][:10]
            w["high"] = max(w["high"], b["high"])
            w["low"] = min(w["low"], b["low"])
            w["close"] = b["close"]
            w["volume"] += b["volume"]
    return list(weeks.values())


def get_kline(code: str, period: str = "day", count: int = 320, adjust: str = "qfq") -> dict:
    """K 线统一入口。period: day / week / 30m。返回 {'bars','source','period','code','fetched_at'}"""
    if period not in ("day", "week", "30m"):
        raise DataError("不支持的周期: " + period)
    ttl = 1500 if period == "30m" else 2400
    key = "k_%s_%s_%d_%s" % (code, period, count, adjust)
    cached = cache_get(key, ttl)
    if cached:
        cached["from_cache"] = True
        return cached
    mk = market_of(code)
    bars, source = [], None
    if period == "30m":
        if mk in ("sh", "sz"):
            try:
                url = "https://ifzq.gtimg.cn/appstock/app/kline/mkline?param=%s,m30,,%d" % (code, count)
                d = _get_json(url, referer="https://gu.qq.com/")
                node = (d.get("data") or {}).get(code) or {}
                rows = node.get("m30") if isinstance(node, dict) else None
                if not rows:
                    raise DataError("mkline空数据")
                for r in rows:
                    dt = str(r[0])
                    bars.append({"date": "%s-%s-%s %s:%s" % (dt[0:4], dt[4:6], dt[6:8], dt[8:10], dt[10:12]),
                                 "open": r[1], "close": r[2], "high": r[3], "low": r[4], "volume": r[5]})
                source = "tencent_mkline"
            except DataError:
                bars = _sina_min_kline(code, 30, count)
                source = "sina_30m"
        elif mk == "bj":
            bars = _sina_min_kline(code, 30, count)
            source = "sina_30m"
        else:
            raise DataError("港股无30分钟线数据（降级为日线触发）")
    elif period == "day":
        if mk in ("sh", "sz", "hk"):
            try:
                bars = _tx_fqkline(code, "day", count, adjust)
                source = "tencent_fqkline_" + adjust
            except DataError:
                bars = _sina_kline(code, 240, count)
                source = "sina_day"
        else:  # bj
            bars = _sina_kline(code, 240, count)
            source = "sina_day"
    else:  # week
        if mk in ("sh", "sz", "hk"):
            try:
                bars = _tx_fqkline(code, "week", count, adjust)
                source = "tencent_fqkline_week_" + adjust
            except DataError:
                bars = _resample_weekly(_clean_bars(_sina_kline(code, 240, count * 5)))
                source = "sina_week_resampled"
        else:
            bars = _resample_weekly(_clean_bars(_sina_kline(code, 240, count * 5)))
            source = "sina_week_resampled"
    bars = _clean_bars(bars)
    if not bars:
        raise DataError("K线清洗后为空: " + code)
    bars = _drop_partial(bars, period)[-count:]
    res = {"bars": bars, "source": source, "period": period, "code": code,
           "fetched_at": _now().strftime("%Y-%m-%d %H:%M:%S")}
    cache_put(key, res)
    res["from_cache"] = False
    return res


# ---------------------------------------------------------------- 新浪行业
def get_industry_list(force: bool = False):
    """新浪行业列表（49 个），返回 [{'key','name','count'}]。"""
    if not force:
        c = cache_get("industry_list", 7 * 86400)
        if c:
            return c
    txt = _get_text("https://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php", encoding="gbk")
    m = re.search(r"(\{.*\})", txt, re.S)
    if not m:
        raise DataError("新浪行业列表解析失败")
    raw = json.loads(m.group(1))
    out = []
    for k, v in raw.items():
        p = str(v).split(",")
        try:
            cnt = int(float(p[2]))
        except Exception:  # noqa: BLE001
            cnt = 0
        out.append({"key": k, "name": p[1] if len(p) > 1 else k, "count": cnt})
    if not out:
        raise DataError("新浪行业列表为空")
    cache_put("industry_list", out)
    return out


def _sina_industry_page(node: str, page: int, num: int = 100):
    url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           "Market_Center.getHQNodeData?page=%d&num=%d&sort=amount&asc=0&node=%s&symbol=&_s_r_a=page"
           % (page, num, node))
    d = _get_json(url, referer="https://finance.sina.com.cn/")
    if not isinstance(d, list):
        return []
    out = []
    for x in d:
        try:
            amt = float(x.get("amount") or 0)
        except Exception:  # noqa: BLE001
            amt = 0.0
        try:
            pct = float(x.get("changepercent"))
        except Exception:  # noqa: BLE001
            pct = None
        out.append({"code": str(x.get("code") or x.get("symbol", "")[-6:]), "name": x.get("name", ""),
                    "symbol": x.get("symbol", ""), "amount": amt, "pct": pct,
                    "changepercent": x.get("changepercent"), "mktcap": x.get("mktcap"), "nmc": x.get("nmc")})
    return out


def get_industry_top(force: bool = False):
    """每个行业按成交额取前 100 只（一次并发抓取，缓存 1 天）。返回 {node: {'name','count','members'}}"""
    if not force:
        c = cache_get("industry_top", 86400)
        if c:
            # 兼容旧缓存：无 pct 字段时重新抓取，保证行业宽度可算
            first = None
            for v in c.values():
                if v.get("members"):
                    first = v["members"][0]
                    break
            if first is None or "pct" in first:
                return c
    inds = get_industry_list(force=False)
    top = {}
    def work(ind):
        try:
            return ind, _sina_industry_page(ind["key"], 1)
        except DataError:
            return ind, []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for ind, members in ex.map(work, inds):
            members.sort(key=lambda x: -x["amount"])
            top[ind["key"]] = {"name": ind["name"], "count": ind["count"], "members": members}
    ok = [k for k, v in top.items() if v["members"]]
    if not ok:
        raise DataError("行业成分全部抓取失败")
    cache_put("industry_top", top)
    return top


def get_industry_members(node: str, pages: int = 1):
    res = []
    for p in range(1, pages + 1):
        try:
            res.extend(_sina_industry_page(node, p))
        except DataError:
            break
    res.sort(key=lambda x: -x["amount"])
    return res


def find_industry_of(code6: str, name: str = ""):
    """定位股票所属新浪行业。返回 (node, name) 或 (None, None)。"""
    top = get_industry_top()
    for node, info in top.items():
        for m in info["members"]:
            if m["code"] == code6:
                return node, info["name"]
    # 不在前 100 → 扫剩余页（缓存结果）
    extra = cache_get("industry_extra_map", 7 * 86400) or {}
    if code6 in extra:
        v = extra[code6]
        return (v["node"], v["name"]) if v else (None, None)
    found = None
    for node, info in top.items():
        if info["count"] <= len(info["members"]):
            continue
        pages = (info["count"] + 99) // 100
        for p in range(2, pages + 1):
            try:
                mem = _sina_industry_page(node, p)
            except DataError:
                break
            if any(x["code"] == code6 for x in mem):
                found = {"node": node, "name": info["name"]}
                break
            if len(mem) < 100:
                break
        if found:
            break
    extra[code6] = found
    cache_put("industry_extra_map", extra)
    return (found["node"], found["name"]) if found else (None, None)


# ---------------------------------------------------------------- 行业归属（主：新浪49行业；备：新浪F10行业板块）
def _parse_f10_industry(code6: str):
    """从新浪 F10 页面解析 所属行业板块 名称与同行业个股代码。"""
    url = "https://vip.stock.finance.sina.com.cn/corp/go.php/vCI_CorpOtherInfo/stockid/%s/menu_num/2.phtml" % code6
    raw = _get_text(url, encoding="gbk")
    m = re.search(r'<td[^>]*>\s*([^<>]{2,12}?)\s*</td>\s*<td[^>]*>\s*<a[^>]*vCI_CorpInfoLink[^>]*Type=(\d+)', raw)
    if not m:
        raise DataError("F10 行业解析失败: " + code6)
    name, typ = m.group(1), m.group(2)
    purl = ("https://vip.stock.finance.sina.com.cn/corp/view/vCI_CorpInfoLink.php?page=1&stockid=%s&Type=%s"
            % (code6, typ))
    praw = _get_text(purl, encoding="gbk")
    peers = []
    for pm in re.finditer(r'>([^<(]{1,12}?)\s*\(\s*<a[^>]*realstock/company/(\d{6})/bc\.shtml', praw):
        nm, cd = pm.group(1).strip(), pm.group(2)
        if cd not in [p["code"] for p in peers]:
            peers.append({"code": cd, "name": nm})
    if not peers:
        # 退路：只取代码
        for cd in re.findall(r'vCI_CorpInfo/stockid/(\d{6})\.phtml', praw):
            if cd not in [p["code"] for p in peers]:
                peers.append({"code": cd, "name": ""})
    truncated = "下一页" in praw
    return {"name": name, "peers": peers, "truncated": truncated}


def get_f10_industry(code6: str):
    key = "f10_ind_%s" % code6
    c = cache_get(key, 7 * 86400)
    if c:
        return c
    d = _parse_f10_industry(code6)
    if not d["peers"]:
        raise DataError("F10 同行业个股为空: " + code6)
    cache_put(key, d)
    return d


def get_industry_info(code6: str, market: str = "sh"):
    """统一行业定位。返回 {source, node, name, members:[{code,name,amount,nmc_yi}], leader_basis} 或 None。"""
    if market == "hk":
        return None
    # 1) 新浪 49 行业
    try:
        node, name = find_industry_of(code6)
    except DataError:
        node, name = None, None
    if node:
        top = get_industry_top()
        members = []
        for m in top[node]["members"]:
            members.append({"code": m["code"], "name": m["name"], "amount": m["amount"],
                            "pct": m.get("pct"),
                            "nmc_yi": (m.get("nmc") or 0) / 1e4 if m.get("nmc") else 0.0})
        return {"source": "sina49", "node": node, "name": name, "members": members, "leader_basis": "流通市值"}
    # 2) F10 行业板块（覆盖 49 行业未收录的股票）
    try:
        f10 = get_f10_industry(code6)
    except DataError:
        return None
    full_codes = [("sh" if p["code"][0] == "6" else "sz") + p["code"] for p in f10["peers"]]
    try:
        q = get_quote(full_codes)
    except DataError:
        q = {}
    members = []
    for p in f10["peers"]:
        fc = ("sh" if p["code"][0] == "6" else "sz") + p["code"]
        rec = q.get(fc) or {}
        members.append({"code": p["code"], "name": p["name"] or rec.get("name", ""),
                        "amount": rec.get("amount") or 0.0, "pct": rec.get("pct"),
                        "nmc_yi": rec.get("nmc_yi") or 0.0})
    members.sort(key=lambda x: -(x.get("nmc_yi") or 0) if any(m.get("nmc_yi") for m in members) else -x["amount"])
    return {"source": "f10", "node": "f10_" + code6, "name": f10["name"], "members": members,
            "leader_basis": "流通市值" if any(m.get("nmc_yi") for m in members) else "成交额",
            "truncated": f10.get("truncated", False)}


# ---------------------------------------------------------------- 资金流
def get_fundflow(code: str, days: int = 30):
    """新浪个股资金流历史（沪深A股；北交所数据可能陈旧，由上层校验时效）。"""
    if market_of(code) == "hk":
        raise DataError("港股无逐股资金流数据")
    key = "ff_%s_%d" % (code, days)
    c = cache_get(key, 3600)
    if c is not None:
        return c
    d = _get_json("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                  "MoneyFlow.ssl_qsfx_zjlrqs?page=1&num=%d&sort=opendate&asc=0&daima=%s" % (days, code),
                  referer="https://finance.sina.com.cn/")
    if not isinstance(d, list) or not d:
        raise DataError("资金流无数据: " + code)
    out = []
    for r in d:
        def f(k):
            try:
                return float(r.get(k))
            except Exception:  # noqa: BLE001
                return None
        out.append({"date": str(r.get("opendate", ""))[:10], "netamount": f("netamount"),
                    "ratioamount": f("ratioamount"), "r0_net": f("r0_net"), "r0_ratio": f("r0_ratio"),
                    "cate_na": f("cate_na"), "turnover": f("turnover"), "changeratio": f("changeratio"),
                    "trade": f("trade")})
    out = [x for x in out if x["date"]]
    out.sort(key=lambda x: x["date"])
    if not out:
        raise DataError("资金流解析为空: " + code)
    cache_put(key, out)
    return out


# ---------------------------------------------------------------- 东财扩展数据（换手/龙虎榜/情绪/解禁）
def _em_secid(code: str) -> str:
    mkt, num = code[:2], code[2:]
    if mkt == "sh":
        return "1." + num
    if mkt in ("sz", "bj"):
        return "0." + num
    if mkt == "hk":
        return "116." + num
    raise DataError("东财接口不支持的市场: " + code)


def _em_json(url: str, referer: str = "https://quote.eastmoney.com/"):
    """东财 JSON：复用 _get_text（带重试），失败抛 DataError。"""
    txt = _get_text(url, encoding="utf-8", referer=referer, timeout=10, retries=2)
    try:
        return json.loads(txt)
    except Exception as e:  # noqa: BLE001
        raise DataError("东财响应非 JSON: %s" % str(e)[:60])


def get_em_kline(code: str, count: int = 420):
    """东财日线（前复权）+ 换手率（f61）。仅用于换手率等补充字段，主 K 线仍走 get_kline。"""
    key = "emk_%s_%d" % (code, count)
    c = cache_get(key, 6 * 3600)
    if c is not None:
        return c
    secid = _em_secid(code)
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=%s"
           "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
           "&klt=101&fqt=1&lmt=%d&end=20500101" % (secid, count))
    d = _em_json(url)
    kl = ((d.get("data") or {}).get("klines")) or []
    bars = []
    for line in kl:
        s = line.split(",")
        if len(s) < 11:
            continue
        try:
            bars.append({"date": s[0], "open": float(s[1]), "close": float(s[2]), "high": float(s[3]),
                         "low": float(s[4]), "volume": float(s[5]), "amount": float(s[6]),
                         "turnover": float(s[10]) if s[10] not in ("", "-") else None})
        except Exception:  # noqa: BLE001
            continue
    if not bars:
        raise DataError("东财K线为空: " + code)
    out = {"bars": bars, "source": "eastmoney_kline"}
    cache_put(key, out)
    return out


def get_turnover(code: str, bars, quote=None):
    """返回与 bars 对齐的换手率（%）。优先东财历史换手，失败按流通股本估算（quality=0.75）。"""
    n = len(bars or [])
    if n == 0:
        return None
    try:
        em = get_em_kline(code, count=max(300, n + 30))
        mp = {b["date"]: b["turnover"] for b in em["bars"] if b.get("turnover") is not None}
        vals = [mp.get(b["date"]) for b in bars]
        cov = sum(1 for v in vals if v is not None) / float(n)
        if cov >= 0.9:
            out, last = [], 1.0
            for v in vals:
                if v is not None:
                    last = v
                out.append(last)
            return {"turnover": out, "source": "eastmoney_history", "quality": 1.0, "coverage": round(cov, 2)}
    except DataError:
        pass
    try:
        q = quote or get_quote([code]).get(code, {})
        nmc, px = q.get("nmc_yi"), q.get("price") or q.get("preclose")
        if nmc and px:
            shares = nmc * 1e8 / px
            out = [min(90.0, (b["volume"] * 100.0) / shares * 100.0) for b in bars]
            return {"turnover": out, "source": "estimated_float_shares", "quality": 0.75, "coverage": 1.0}
    except Exception:  # noqa: BLE001
        pass
    return None


def get_lhb(code: str, days: int = 240):
    """东财龙虎榜个股记录（沪深/北交所）。无记录返回 []，接口失败抛 DataError。"""
    if market_of(code) == "hk":
        raise DataError("港股无沪深龙虎榜")
    key = "lhb_v3_%s" % code
    c = cache_get(key, 6 * 3600)
    if c is not None:
        return c
    filt = urllib.parse.quote('(SECURITY_CODE="%s")' % code[2:], safe="")
    url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_DAILYBILLBOARD_DETAILSNEW"
           "&columns=ALL&pageNumber=1&pageSize=100&sortColumns=TRADE_DATE&sortTypes=-1&filter=" + filt)
    d = _em_json(url, referer="https://data.eastmoney.com/")
    rows = ((d.get("result") or {}).get("data")) or []
    out = []
    for r in rows:
        def num(k):
            try:
                v = r.get(k)
                return None if v in (None, "") else float(v)
            except Exception:  # noqa: BLE001
                return None
        dt = str(r.get("TRADE_DATE") or "")[:10]
        if not dt:
            continue
        buy, sell = num("BILLBOARD_BUY_AMT") or 0.0, num("BILLBOARD_SELL_AMT") or 0.0
        out.append({"date": dt, "buy_yi": round(buy / 1e8, 3), "sell_yi": round(sell / 1e8, 3),
                    "net_yi": round((buy - sell) / 1e8, 3),
                    "deal_yi": round((num("BILLBOARD_DEAL_AMT") or 0.0) / 1e8, 3),
                    "amount_yi": round((num("ACCUM_AMOUNT") or 0.0) / 1e8, 3),
                    "explain": r.get("EXPLAIN") or r.get("EXPLANATION") or "",
                    "change_pct": num("CHANGE_RATE"), "d1": num("D1_CLOSE_ADJCHRATE"),
                    "d5": num("D5_CLOSE_ADJCHRATE"), "turnover": num("TURNOVERRATE")})
    out.sort(key=lambda x: x["date"], reverse=True)
    cache_put(key, out)
    return out


def get_lhb_seats(code: str, days: int = 240):
    """东财龙虎榜买方席位（近若干条记录，含营业部名称/买入/3日上涨概率）。"""
    if market_of(code) == "hk":
        raise DataError("港股无龙虎榜席位")
    key = "lhbseat_v2_%s" % code
    c = cache_get(key, 6 * 3600)
    if c is not None:
        return c
    filt = urllib.parse.quote('(SECURITY_CODE="%s")' % code[2:], safe="")
    url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_BILLBOARD_DAILYDETAILSBUY"
           "&columns=ALL&pageNumber=1&pageSize=60&sortColumns=TRADE_DATE&sortTypes=-1&filter=" + filt)
    d = _em_json(url, referer="https://data.eastmoney.com/")
    rows = ((d.get("result") or {}).get("data")) or []
    out = []
    for r in rows:
        def num(k):
            try:
                v = r.get(k)
                return None if v in (None, "") else float(v)
            except Exception:  # noqa: BLE001
                return None
        dt = str(r.get("TRADE_DATE") or "")[:10]
        if not dt:
            continue
        out.append({"date": dt, "name": r.get("OPERATEDEPT_NAME") or "",
                    "buy_yi": round((num("BUY") or 0.0) / 1e8, 3),
                    "sell_yi": round((num("SELL") or 0.0) / 1e8, 3),
                    "prob3": num("RISE_PROBABILITY_3DAY")})
    cache_put(key, out)
    return out


def get_sentiment_raw(force: bool = False):
    """东财涨停/炸板/跌停池快照（注意：接口 date 参数不稳定，只按最新交易日落盘/盘中快照使用）。"""
    key = "sent_v1_latest"
    if not force:
        c = cache_get(key, 300)
        if c is not None:
            return c
    base = ("https://push2ex.eastmoney.com/getTopic%sPool?ut=7eea3edcaed734bea9cbfc24409ed989"
            "&dpt=wz.ztzt&Pageindex=0&pagesize=500&sort=%s&date=%s")
    today = _now().strftime("%Y%m%d")
    out = {"fetched_at": _now().strftime("%Y-%m-%d %H:%M"), "date": today, "intraday": True}
    specs = (("zt", "ZT", "fbt:asc"), ("zb", "ZB", "fbt:asc"), ("dt", "DT", "fund:asc"))
    for key_name, pool_name, sort in specs:
        try:
            d = _em_json(base % (pool_name, sort, today))
            data = d.get("data") or {}
            pool = data.get("pool") or []
            qdate = str(data.get("qdate") or today)
            out["date"] = qdate
            items = []
            for x in pool:
                it = {"code": str(x.get("c") or ""), "name": x.get("n") or "",
                      "pct": round(float(x.get("zdp") or 0), 2),
                      "amount_yi": round(float(x.get("amount") or 0) / 1e8, 2),
                      "lbc": int(x.get("lbc") or 1), "zbc": int(x.get("zbc") or 0),
                      "fund_yi": round(float(x.get("fund") or 0) / 1e8, 2),
                      "hybk": x.get("hybk") or "",
                      "fbt": str(x.get("fbt") or ""), "lbt": str(x.get("lbt") or "")}
                items.append(it)
            out[key_name] = {"tc": int(data.get("tc") or len(items)), "pool": items}
        except DataError as e:
            out[key_name] = {"tc": None, "pool": [], "error": str(e)[:80]}
    out["intraday"] = _now().hour < 15
    cache_put(key, out)
    return out


def get_lockups(code: str):
    """东财限售解禁记录（按解禁日升序）。失败抛 DataError，无记录返回 []。"""
    if market_of(code) == "hk":
        raise DataError("港股无东财限售解禁数据")
    key = "lift_v1_%s" % code
    c = cache_get(key, 86400)
    if c is not None:
        return c
    filt = urllib.parse.quote('(SECURITY_CODE="%s")' % code[2:], safe="")
    url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_LIFT_STOCK"
           "&columns=ALL&pageNumber=1&pageSize=50&sortColumns=FREE_DATE&sortTypes=1&filter=" + filt)
    d = _em_json(url, referer="https://data.eastmoney.com/")
    rows = ((d.get("result") or {}).get("data")) or []
    out = []
    for r in rows:
        dt = str(r.get("FREE_DATE") or "")[:10]
        if not dt:
            continue
        def num(k):
            try:
                v = r.get(k)
                return None if v in (None, "") else float(v)
            except Exception:  # noqa: BLE001
                return None
        out.append({"date": dt, "shares_wan": num("ADD_LISTING_SHARES"),
                    "market_cap_yi": round((num("LIFT_MARKET_CAP") or 0.0) / 1e8, 2) if num("LIFT_MARKET_CAP") else None,
                    "ftype": r.get("FREE_SHARES_TYPE") or ""})
    cache_put(key, out)
    return out


def latest_quote_or_none():
    return _now().strftime("%Y-%m-%d %H:%M")


if __name__ == "__main__":
    # 冒烟自检：python datasource.py 600519
    arg = sys.argv[1] if len(sys.argv) > 1 else "600519"
    info = resolve(arg)
    print("resolve:", info)
    code = info["code"]
    for per, cnt in (("day", 60), ("week", 30), ("30m", 60)):
        try:
            k = get_kline(code, per, cnt)
            b = k["bars"]
            print(per, len(b), b[0]["date"], "->", b[-1]["date"], k["source"], "cache=" + str(k.get("from_cache")))
        except DataError as e:
            print(per, "DataError:", e)
    try:
        print("quote:", get_quote([code]).get(code))
    except DataError as e:
        print("quote err", e)
    if info["market"] in ("sh", "sz", "bj"):
        try:
            ff = get_fundflow(code, 5)
            print("ff:", [(x["date"], x["netamount"]) for x in ff])
        except DataError as e:
            print("ff err", e)
