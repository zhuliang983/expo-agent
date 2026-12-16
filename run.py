# -*- coding: utf-8 -*-
"""会展立项策划Agent · 可执行流水线 v0.2

一句话用法：
  python3 run.py "2027西安国际抗衰老与长寿医学产业博览会" --city 西安 --year 2027 --research research.md

产出（out/<slug>/）：
  01_需求解析.md 02_四维评分.md 03_方案正文_一至六.md 04_方案正文_七至十一.md
  05_经费测算.md 06_招商启动包.md 07_一页纸概要.md
  交付.md（合并稿）  交付.docx  质检.md  manifest.json

设计：提示词+知识包+固定模板+确定性闸门=产品核心；平台只是外壳。
支持断点续跑：已存在的分阶段文件默认跳过，--force 重跑。
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prompts import build_system  # noqa
from quality import check_dir  # noqa
import md2docx  # noqa

BASE_URL = os.environ.get("EXPO_AGENT_BASE_URL", "https://api.openai.com/v1")
MODEL = os.environ.get("EXPO_AGENT_MODEL", "gpt-4o-mini")

STAGES = [
    ("01_需求解析.md", 5000),
    ("02_四维评分.md", 3000),
    ("03_方案正文_一至六.md", 9000),
    ("04_方案正文_七至十一.md", 9000),
    ("05_经费测算.md", 5000),
    ("06_招商启动包.md", 6000),
    ("07_一页纸概要.md", 2500),
]


def _key() -> str:
    k = os.environ.get("OPENAI_API_KEY") or os.environ.get("EXPO_AGENT_API_KEY")
    if k:
        return k
    sys.exit("缺少 API Key：请设置环境变量 OPENAI_API_KEY（或 EXPO_AGENT_API_KEY）")


USAGE = {"calls": 0, "tokens": 0}


def llm(system: str, user: str, max_tokens: int = 6000, temp: float = 0.2) -> str:
    from openai import OpenAI
    cli = OpenAI(api_key=_key(), base_url=BASE_URL)
    extra = {"reasoning_effort": "none"}  # 关思考链，否则思维 token 吃满 max_tokens 正文为空
    for attempt in range(3):
        try:
            try:
                r = cli.chat.completions.create(
                    model=MODEL,
                    messages=[{"role": "system", "content": system},
                              {"role": "user", "content": user}],
                    temperature=temp, max_tokens=max_tokens, **extra)
            except Exception as e:
                if extra and "reasoning_effort" in str(e):
                    extra = {}
                    r = cli.chat.completions.create(
                        model=MODEL,
                        messages=[{"role": "system", "content": system},
                                  {"role": "user", "content": user}],
                        temperature=temp, max_tokens=max_tokens)
                else:
                    raise
            USAGE["calls"] += 1
            if getattr(r, "usage", None):
                USAGE["tokens"] += r.usage.total_tokens or 0
            txt = (r.choices[0].message.content or "").strip()
            fr = r.choices[0].finish_reason
            if not txt:
                raise RuntimeError(f"正文为空（finish={fr}，疑似思考链占满 tokens）")
            if fr == "length" and max_tokens < 16000:
                max_tokens = min(max_tokens * 2, 16000)
                print(f"    [截断] 上调 max_tokens→{max_tokens} 重写", file=sys.stderr)
                continue
            if fr == "length":
                raise RuntimeError("达 16000 token 上限仍截断，需拆分阶段")
            return txt
        except Exception as e:
            if attempt == 2:
                raise
            time.sleep(4 * (attempt + 1))
            print(f"    [重试 {attempt+1}] {type(e).__name__}: {str(e)[:80]}", file=sys.stderr)


def _res(research: str, n: int = 9000) -> str:
    if not research:
        return "【无调研材料·盲测模式】所有数字必须写\"待核实\"，不得估算成具体数，不得编造企业名与联系方式。"
    return "【调研底稿·唯一数据来源，越界数字一律不许写】\n" + research[:n]


# ---------- 七个阶段 ----------
def s01(t, city, year, budget, rs):
    q = f"""立项委托：主题方向「{t}」，城市「{city}」，拟办年度「{year}」，预算量级「{budget or '未定'}」。
{_res(rs)}

输出"需求解析"，五节：
## 一、行业界定：所属产业赛道、上下游、可延展细分（各一句话，附规模数据与来源年份）
## 二、目标展商画像：3类，每类写企业类型、年营收/规模量级、参展动机、决策人岗位
## 三、目标买家画像：3类，写清采购决策链（谁提议、谁批、预算周期）
## 四、本项目把什么被低估的东西推上去：一句话，具体到产业或区域，不许写"促进交流"
## 五、十二问中当前无法回答的问题：逐条列，每条写"缺什么数据、去哪里查"

【硬性范围】只做需求解析，不得给任何评分、维度得分或总分（评分由下一阶段单独出具，自附分数会造成全文口径冲突）；提可行性只能写"详见四维评分"。"""
    return llm(build_system(), q, 5000)


def s02(t, city, rs, s1):
    q = f"""对主题「{t}」（{city}）做四维可行性评分。
{_res(rs)}

参考上一阶段需求解析（可引用，不得新编数据）：
{s1[:2500]}

严格按此格式：
## 四维评分
| 维度 | 得分(1-5) | 依据（数据带来源年份） | 风险点 |
|---|---|---|---|
| 产业规模 | | | |
| 竞品空白 | | | |
| 供需意愿 | | | |
| 外部条件 | | | |

**总分**：X/20　**判定**：可行／有条件可行／暂缓
**判定理由**：两句，每句必须有数据支撑，不得写"增速高于行业整体"这类无来源判断。

## 前置条件（仅判"有条件可行"时写，3项，可执行可验证）
## 最大风险：1条，写触发条件与止损线（止损时点必须晚于立项时点至少3个月）"""
    return llm(build_system(), q, 3000)


def s03(t, city, year, rs, s1, s2):
    q = f"""按11章结构写方案正文的**第一章至第六章**。主题「{t}」，城市「{city}」，年度「{year}」。
{_res(rs)}

需求解析结论：
{s1[:2000]}

四维判定（评分不得在正文重复给分）：
{s2[:1500]}

要求：
- 章标题严格写成"## 一、项目背景与政策依据"到"## 六、展区设置与核心内容"，不得改字。
- 第一章只写国家—省—市三级各一条最新文件（文件名+文号+年份），一段写完。
- 第二章每个数字后带来源年份；查不到写"待核实"。
- 第三章必须点明与同类项目的差异，并给出本项目避让的档期或题材。
- 第四章一句话定位≤20字；唯一性只用有证据的表述（无证据写"西北首个"并注明全国已有或将办项目）。
- 第五章规模给区间并注明参照依据；总投入不在此章给具体数，写"详见经费测算"。
- 第六章6-8个展区，含1-2个本地特色IP馆，每馆写内容/链主依据/差异化亮点。
- 所有二级标题用四字事务性词。只输出正文，不要开场白与总结。"""
    return llm(build_system(), q, 9000)


def s04(t, city, year, rs, s2):
    q = f"""继续写方案正文的**第七章至第十一章**（承接前六章，不重复已写内容）。主题「{t}」，城市「{city}」，年度「{year}」。
{_res(rs, 6000)}

四维判定摘要：
{s2[:1200]}

要求：
- 章标题严格写成"## 七、同期活动"到"## 十一、组织保障与风险防控"。
- 第七章：论坛/发布/对接/赛事，每项写主办、规模、价值；只写环节，不写精确时刻。
- 第八章：展商分层与数量目标、权益四档、定价区间、名单获取路径、倒排节奏（T-120/90/60/30）。
- 第九章：渠道、邀约机制、买家计划、流量目标（给区间与口径）。
- 第十章：只写预算原则、收入结构与保本逻辑，不给具体金额与表格，末尾写"逐项测算见经费测算表"。
- 第十一章：职责矩阵带KPI、倒排表、风险≥4项各配预案（含安全与舆情）、恳请支持事项3-5条落到具体部门职能。
- 严禁编造企业联系方式；具体企业名标"待联系确认"。只输出正文。"""
    return llm(build_system(), q, 9000)


def s05(t, city, year, budget, rs, s3):
    q = f"""为「{t}」（{city}，{year}）出经费测算。预算量级参考：{budget or '未定，按规模反推'}。
{_res(rs, 5000)}

前六章要点（规模口径以此为准，不得自行改规模）：
{s3[:2500]}

输出：
## 一、测算前提（面积/展位数/展商数/观众数，与第五章一致；单价来源口径）
## 二、支出测算
| 科目 | 测算口径（单价×数量） | 金额区间（万元） | 备注 |
（科目：场馆租金、主场搭建与特装管理、论坛与活动执行、招展招观人力与差旅、买家与VIP接待、
宣传推广与媒体、注册与信息化、现场服务、印刷物料、税费与不可预见费）
| **合计** | — | 低值-高值 | — |
## 三、收入测算
| 收入科目 | 测算口径 | 金额区间（万元） | 备注 |
（展位费、赞助、论坛参会、政府与协会补贴、广告与其他）
| **合计** | — | 低值-高值 | — |
## 四、三情景与保本点
| 情景 | 展位去化 | 赞助达成 | 收入 | 支出 | 盈亏 | 结论 |
（保守70%/50%、中性85%/70%、乐观95%/85%）
保本点：保本展位面积或保本赞助额，一句话说明距保本差额。
## 五、缺口与筹措（政府补贴未落地的缺口如实单列，不得用预估赞助填平）
## 六、待核实清单（单价待场馆/供应商报价的科目逐条列）

纪律：每行必须"单价×数量"，禁止无口径整数；区间不许单点假精确；表内明细必须与合计对得上。"""
    return llm(build_system(), q, 5000)


def s06(t, city, rs, s3, s5):
    q = f"""为「{t}」（{city}）出招商启动包（内部执行用，不对外发）。
{_res(rs, 5000)}

展区与规模（取自方案正文）：
{s3[:3000]}

经费测算摘要（定价须与之一致）：
{s5[:2000]}

输出：
## 一、展商三层结构（链主3-5家/核心/长尾：企业类型、数量目标、单价区间、对应展区）
## 二、权益四档（总冠名/战略合作/赞助商/展位：每档≤5项可兑现权益+报价区间）
## 三、名单获取路径（每类展商写清从哪个公开渠道拿名单：协会会员库/上市公司公告/主管部门目录/招投标/往届名录/海关库）
## 四、90天倒排（T-120/T-90/T-60/T-30：动作、负责人角色、KPI）
## 五、首批攻坚对象（10-15家公开可查的行业主体，标"待联系确认"；联系方式一律写"待查"，严禁编造）
## 六、招商话术要点（3条：对企业说什么、给什么证据、要求什么动作）

纪律：不写"诚邀莅临"这类空话；每条权益必须可兑现可验收。"""
    return llm(build_system(), q, 6000)


def s07(t, city, year, s3, s4, s5):
    q = f"""基于以下方案，写一页纸"项目概要"表格（决策者30秒看懂）。
主题「{t}」，城市「{city}」，年度「{year}」。

正文一至六章：{s3[:2500]}
正文七至十一章：{s4[:1500]}
经费测算：{s5[:1500]}

输出：
## 项目概要
| 字段 | 内容 |
| 项目名称 | |
| 拟办时间 | |
| 地点 | |
| 主题 | |
| 规模 | |
| 总投入 | |
| 预期效益（直接） | |
| 预期效益（综合） | |
| 拟请支持 | |
| 一句话定位 | |

表格后写"## 为什么现在做"三条判断句（每条≤40字，必须有依据）。
总投入给区间并标"以场馆正式报价为准"；规模与经费测算口径一致。"""
    return llm(build_system(), q, 2500)


def slugify(s: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fa5]+", "_", s.strip())[:60] or "project"


# 禁用词的确定性替换（模型偶发不改，这里兜一层）
FIX = {"闭环": "办结", "窗口期": "时段", "风口": "趋势", "护城河": "壁垒", "赋能": "支撑",
       "抓手": "切入点", "打法": "做法", "爆点": "亮点", "临门一脚": "最后一步",
       "一站式解决方案": "整体方案", "生态位": "位置", "重磅": "重要", "王炸": "王牌"}


def autofix(outdir: Path, res: dict) -> list:
    """对已产出分阶段文件做禁用词替换，返回改动清单。"""
    changed = []
    for fn, _ in STAGES:
        f = outdir / fn
        if not f.exists():
            continue
        old = f.read_text(encoding="utf-8")
        new = old
        for a, b in FIX.items():
            new = new.replace(a, b)
        if new != old:
            f.write_text(new, encoding="utf-8")
            res[fn[:2]] = new
            changed.append(fn)
    return changed


def assemble(t, city, year, res: dict, outdir: Path):
    def demote(md: str) -> str:
        out = []
        for ln in md.splitlines():
            s = ln.strip()
            if s.startswith("# "):
                continue
            if s.startswith("### "):
                out.append("#### " + s[4:])
            elif s.startswith("## "):
                out.append("### " + s[3:])
            else:
                out.append(ln)
        return "\n".join(out)

    parts = [f"# {t}｜立项策划交付包",
             f"> 生成：{time.strftime('%Y-%m-%d %H:%M')}　城市：{city}　年度：{year}",
             "> 数据纪律：无来源即标\"待核实\"，不入定稿；金额以场馆与供应商正式报价为准。"]
    order = [("01", "需求解析"), ("02", "四维可行性评分"), ("03", "方案正文（一至六章）"),
             ("04", "方案正文（七至十一章）"), ("05", "经费测算"), ("06", "招商启动包"),
             ("07", "一页纸项目概要")]
    for i, (k, name) in enumerate(order):
        parts.append(f"\n## 第{'一二三四五六七'[i]}部分　{name}\n\n" + demote(res.get(k, "")))
    md = "\n".join(parts)
    (outdir / "交付.md").write_text(md, encoding="utf-8")
    docx = outdir / f"{t}_立项策划交付包_{time.strftime('%Y%m%d')}.docx"
    md2docx.convert(outdir / "交付.md", docx)
    return md, docx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("topic")
    ap.add_argument("--city", default="")
    ap.add_argument("--year", default=str(time.localtime().tm_year + 1))
    ap.add_argument("--budget", default="", help="预算量级，如 500万")
    ap.add_argument("--research", default="", help="调研底稿 md（不给=盲测模式）")
    ap.add_argument("--out", default="", help="输出目录，默认 out/<slug>")
    ap.add_argument("--force", action="store_true", help="忽略缓存，全部重跑")
    ap.add_argument("--check", action="store_true", help="只测模型连通")
    ap.add_argument("--model", default="", help="模型名，默认取环境变量 EXPO_AGENT_MODEL 或 gpt-4o-mini")
    ap.add_argument("--base-url", default="", help="OpenAI 兼容接口地址，默认 api.openai.com/v1")
    ap.add_argument("--demo", action="store_true", help="用 examples/research.example.md 跑一遍演示")
    a = ap.parse_args()

    global MODEL, BASE_URL
    MODEL = a.model or MODEL
    BASE_URL = a.base_url or BASE_URL
    if a.demo and not a.research:
        a.research = str(HERE / "examples" / "research.example.md")
    if not a.city:
        a.city = "西安"

    if a.check:
        print(llm("你是连通性测试助手。", "只回复四个字：连接正常", 300))
        return

    research = ""
    if a.research and Path(a.research).exists():
        research = Path(a.research).read_text(encoding="utf-8")
    outdir = Path(a.out) if a.out else HERE / "out" / slugify(f"{a.year}{a.city}{a.topic}")
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"→ {outdir}\n  调研：{'有 %d 字' % len(research) if research else '无（盲测模式，产出将大量标注待核实）'}")

    res, times = {}, {}
    runner = {"01": lambda: s01(a.topic, a.city, a.year, a.budget, research),
              "02": lambda: s02(a.topic, a.city, research, res["01"]),
              "03": lambda: s03(a.topic, a.city, a.year, research, res["01"], res["02"]),
              "04": lambda: s04(a.topic, a.city, a.year, research, res["02"]),
              "05": lambda: s05(a.topic, a.city, a.year, a.budget, research, res["03"]),
              "06": lambda: s06(a.topic, a.city, research, res["03"], res["05"]),
              "07": lambda: s07(a.topic, a.city, a.year, res["03"], res["04"], res["05"])}

    for fn, _ in STAGES:
        key = fn[:2]
        f = outdir / fn
        if f.exists() and not a.force:
            res[key] = f.read_text(encoding="utf-8")
            print(f"  · {fn} 复用")
            continue
        t0 = time.time()
        for need in ("01", "02", "03", "04", "05"):
            if need in runner and need in res and key in ("02", "03", "04", "05", "06", "07"):
                pass
        txt = runner[key]()
        res[key] = txt
        f.write_text(txt, encoding="utf-8")
        times[key] = round(time.time() - t0, 1)
        print(f"  ✓ {fn}  {len(txt)}字  {times[key]}s")

    fixed = autofix(outdir, res)
    if fixed:
        print(f"  · 禁用词自动替换：{'、'.join(fixed)}")
    md, docx = assemble(a.topic, a.city, a.year, res, outdir)
    report = check_dir(outdir)

    qa = [f"# 质检报告\n", f"- 总字数：{report['chars']}", f"- 待核实/待测算：{report['unverified']} 处",
          f"- 结论：{'通过' if report['pass'] else '不通过，须返工'}\n"]
    for s in report["stars"]:
        qa.append(f"- ★ {s}")
    for s in report["suggests"]:
        qa.append(f"- ○ {s}")
    (outdir / "质检.md").write_text("\n".join(qa), encoding="utf-8")

    manifest = {"topic": a.topic, "city": a.city, "year": a.year, "budget": a.budget,
                "research_chars": len(research), "blind": not bool(research),
                "time": time.strftime("%Y-%m-%d %H:%M:%S"), "model": MODEL,
                "stage_seconds": times, "llm_calls": USAGE["calls"], "tokens": USAGE["tokens"],
                "chars": report["chars"], "quality_pass": report["pass"],
                "stars": report["stars"], "suggests": report["suggests"],
                "files": [fn for fn, _ in STAGES] + ["交付.md", docx.name, "质检.md"]}
    (outdir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n交付包：{docx}")
    print(f"质检：{'通过' if report['pass'] else '不通过'}")
    for s in report["stars"]:
        print("  ★", s)
    for s in report["suggests"]:
        print("  ○", s)
    print(f"字数 {report['chars']}｜待核实 {report['unverified']}｜调用 {USAGE['calls']} 次｜token {USAGE['tokens']}")
    sys.exit(0 if report["pass"] else 2)


if __name__ == "__main__":
    main()