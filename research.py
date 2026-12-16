# -*- coding: utf-8 -*-
"""自动调研模块：检索 → 留痕 → 蒸馏成带来源的调研底稿。

设计原则（不可改）：
1. 只写检索到的内容。模型只做"整理与摘录"，不做"补全与推算"；
2. 每条数据必须带来源（站点/标题 + 年份 + URL），没有就写"目前公开资料暂未发现"；
3. 原始检索结果全量落 research_raw.md，任何人可逐条复核——这是能拿去给政府看的底气。

用法：
  export TAVILY_API_KEY=tvly-...        # 推荐（tavily.com 每月有免费额度）
  # 或用国内博查：export BOCHA_API_KEY=sk-...
  # 或用 serper：export SERPER_API_KEY=...
  python3 research.py "2028成都国际宠物产业博览会" --city 成都 --year 2028 --out out/x
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import llm_client

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def _post(url: str, payload: dict, headers: dict = None, timeout: int = 30) -> dict:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def provider() -> str:
    if os.environ.get("TAVILY_API_KEY"):
        return "tavily"
    if os.environ.get("BOCHA_API_KEY"):
        return "bocha"
    if os.environ.get("SERPER_API_KEY"):
        return "serper"
    sys.exit("未配置检索服务：请设置 TAVILY_API_KEY（推荐）、BOCHA_API_KEY 或 SERPER_API_KEY。\n"
             "没有检索服务就必须手工写调研底稿，本模块拒绝用模型记忆代替检索。")


def search(q: str, n: int = 8) -> list:
    p = provider()
    if p == "tavily":
        r = _post("https://api.tavily.com/search",
                  {"api_key": os.environ["TAVILY_API_KEY"], "query": q,
                   "max_results": n, "search_depth": "basic", "include_raw_content": False})
        return [{"title": x.get("title", ""), "url": x.get("url", ""),
                 "snippet": (x.get("content") or "")[:600]} for x in r.get("results", [])]
    if p == "bocha":
        r = _post("https://api.bochaai.com/v1/web-search",
                  {"query": q, "summary": True, "count": n},
                  {"Authorization": "Bearer " + os.environ["BOCHA_API_KEY"]})
        pages = (((r.get("data") or {}).get("webPages") or {}).get("value") or [])
        return [{"title": x.get("name", ""), "url": x.get("url", ""),
                 "snippet": (x.get("summary") or x.get("snippet") or "")[:600]} for x in pages]
    r = _post("https://google.serper.dev/search", {"q": q, "gl": "cn", "hl": "zh-cn"},
              {"X-API-KEY": os.environ["SERPER_API_KEY"]})
    return [{"title": x.get("title", ""), "url": x.get("link", ""),
             "snippet": (x.get("snippet") or "")[:600]} for x in r.get("organic", [])]


def fetch_pages(urls: list, limit: int = 8) -> dict:
    """尽量取正文；失败不影响产出，只在留痕里标 failed。"""
    urls = [u for u in urls if u][:limit]
    if os.environ.get("TAVILY_API_KEY"):
        try:
            r = _post("https://api.tavily.com/extract",
                      {"api_key": os.environ["TAVILY_API_KEY"], "urls": urls}, timeout=60)
            return {x["url"]: (x.get("raw_content") or "") for x in r.get("results", [])}
        except Exception as e:
            print(f"  · 正文提取失败（继续用摘要）：{type(e).__name__}", file=sys.stderr)
            return {}
    out = {}
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                html = r.read(400_000).decode("utf-8", "ignore")
            html = re.sub(r"(?is)<(script|style|nav|footer).*?</\1>", " ", html)
            txt = re.sub(r"(?s)<[^>]+>", " ", html)
            out[u] = re.sub(r"\s+", " ", txt)[:6000]
        except Exception:
            continue
    return out


def build_queries(topic: str, city: str, year: str) -> list:
    core = re.sub(r"(20\d\d年?|国际|中国|第[一二三四五六七八九十]+届|博览会|展览会|展会|大会)", "", topic).strip()
    if city and city in core:
        core = core.replace(city, "").strip()
    core = core or topic
    y = int(year) if str(year).isdigit() else 2027
    return [
        f"{core} 市场规模 亿元 2025",
        f"{core} 行业 报告 增速 渗透率",
        f"{core} 展会 博览会 全国 2026",
        f"{core} 展 展商 面积 观众 数据",
        f"{city} {core} 产业 企业数量 规模",
        f"{city} {core} 政策 文件 {y-1}",
        f"{city} 会展 场馆 室内 面积 档期",
        f"{city} 会展业 补贴 支持 政策",
        f"{core} 龙头 上市公司 营收",
        f"{core} 展会 痛点 同质化 效果",
    ]


STATS = {"queries": 0, "failed": 0}


def _why(e: Exception) -> str:
    code = getattr(e, "code", None)
    if code in (432, 429):
        return "检索额度用尽或被限流（HTTP %s）" % code
    if code in (401, 403):
        return "检索服务鉴权失败（HTTP %s），检查 API Key" % code
    return f"{type(e).__name__}: {str(e)[:80]}"


def collect(topic: str, city: str, year: str, extract: bool = True, max_queries: int = 0) -> tuple:
    qs = build_queries(topic, city, year)
    if max_queries:
        qs = qs[:max_queries]
    hits, seen, last_err = [], set(), None
    for q in qs:
        try:
            rs = search(q)
        except Exception as e:
            last_err = e
            STATS["failed"] += 1
            print(f"  ! 检索失败「{q}」：{_why(e)}", file=sys.stderr)
            continue
        new = 0
        for x in rs:
            if not x["url"] or x["url"] in seen:
                continue
            seen.add(x["url"])
            hits.append({**x, "query": q})
            new += 1
        print(f"  · {q} → {len(rs)} 条（新增 {new}）")
        time.sleep(0.4)
    pages = fetch_pages([h["url"] for h in hits], limit=8) if extract else {}
    for h in hits:
        h["page"] = (pages.get(h["url"]) or "")[:6000]
    return hits


def raw_markdown(topic: str, hits: list) -> str:
    day = time.strftime("%Y-%m-%d")
    lines = [f"# 检索留痕｜{topic}",
             f"> 检索日期：{day}　检索服务：{provider()}　检索 {STATS['queries']} 组（失败 {STATS['failed']} 组）　命中：{len(hits)} 条",
             "> 本文件为机器检索原文摘录，未做任何加工；research.md 中的每条数据都应能在此找到出处。\n"]
    for i, h in enumerate(hits, 1):
        lines += [f"## [{i}] {h['title']}", f"- URL：{h['url']}", f"- 检索词：{h['query']}",
                  f"- 摘要：{h['snippet']}"]
        if h.get("page"):
            lines += ["- 正文摘录：", "```", h["page"][:5000], "```"]
        lines.append("")
    return "\n".join(lines)


DISTILL_SYS = """你是会展立项调研的信息整理员，只做摘录与归类，不做推断。
铁律：
1. 只能使用用户给出的检索原文里出现过的数字与表述；原文没有的，一律写"目前公开资料暂未发现"。
2. 不许换算、不许四舍五入、不许把"预计"写成"实际"、不许把不同机构口径平均。
3. 每个数据后跟括号注明（来源：站点或标题，年份，URL）。
4. 原文口径冲突时两条都列出，并标"口径差异待核实"。
5. 只输出 Markdown 表格与短句，不写分析、不写建议、不写结论性判断。"""

DISTILL_USER = """主题：{topic}　城市：{city}　拟办年度：{year}

以下是检索原文（{n} 条）：

{raw}

请整理成调研底稿，严格按此结构输出：

## 一、产业规模与增速（全国）
| 口径 | 数据 | 来源与年份 |

## 二、本省本市产业基础
| 项目 | 数据 | 来源与年份 |

## 三、全国同类展会
| 展会名称 | 主办/承办 | 届次与时间 | 规模 | 定价 | 亮点与短板 | 来源 |

## 四、场馆与外部条件
| 项目 | 内容 | 来源与年份 |

## 五、政策依据（国家—省—市各一条，取最新）
| 层级 | 文件名 | 文号 | 年份 | 与本项目的对应 |

## 六、买家与渠道
| 渠道 | 说明 | 来源 |

## 七、待核实清单
1. 逐条列出：原文没查到、或口径冲突、或只有预估的项

每张表 2—6 行，宁少不假。表格里没有的字段写"—"。"""


def distill(topic: str, city: str, year: str, hits: list) -> str:
    raw = raw_markdown(topic, hits)[:40000]
    return llm_client.chat(DISTILL_SYS,
                           DISTILL_USER.format(topic=topic, city=city, year=year, n=len(hits), raw=raw),
                           max_tokens=6000, temp=0.1)


def run(topic: str, city: str, year: str, outdir: Path, extract: bool = True, max_queries: int = 0) -> Path:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"→ 自动调研：{topic}（{city}，{year}），服务 {provider()}")
    hits = collect(topic, city, year, extract, max_queries=max_queries)
    if not hits:
        sys.exit("检索无结果：换检索服务、换 Key，或手工写调研底稿——禁止让模型凭记忆补数据。")
    (outdir / "research_raw.md").write_text(raw_markdown(topic, hits), encoding="utf-8")
    md = distill(topic, city, year, hits)
    head = (f"# 调研底稿｜{topic}\n> 生成：{time.strftime('%Y-%m-%d %H:%M')}　"
            f"检索命中 {len(hits)} 条　原始留痕见 research_raw.md\n\n")
    p = outdir / "research.md"
    p.write_text(head + md, encoding="utf-8")
    print(f"  ✓ {p.name}  {len(md)}字｜留痕 research_raw.md {len(hits)} 条"
          f"｜检索 {STATS['queries']} 组，失败 {STATS['failed']} 组")
    return p


def main():
    ap = argparse.ArgumentParser(description="自动调研：检索→留痕→带来源的调研底稿")
    ap.add_argument("topic")
    ap.add_argument("--city", default="")
    ap.add_argument("--year", default=str(time.localtime().tm_year + 1))
    ap.add_argument("--out", default=".")
    ap.add_argument("--no-extract", action="store_true", help="只取摘要，不抓正文（更快更省）")
    ap.add_argument("--queries", type=int, default=0, help="只跑前 N 组检索（省额度，默认 10 组全跑）")
    ap.add_argument("--model", default="")
    ap.add_argument("--base-url", default="")
    a = ap.parse_args()
    llm_client.configure(a.model, a.base_url)
    run(a.topic, a.city or "西安", a.year, Path(a.out), extract=not a.no_extract,
        max_queries=a.queries)


if __name__ == "__main__":
    main()