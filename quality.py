# -*- coding: utf-8 -*-
"""交付质检闸门 v0.2（确定性检查，不依赖模型）

用法：
  python3 quality.py out/<slug>/            # 检查目录下 01-07 全部 md
  from quality import check_dir
"""
import json
import re
import sys
from pathlib import Path

BANNED = ["闭环", "窗口期", "风口", "蓝海", "护城河", "赋能", "抓手", "打法", "爆点",
          "王炸", "一站式解决方案", "生态位", "临门一脚", "最能打的牌", "重磅"]
PLACEHOLDER = ["TODO", "待补", "示例文本", "XX公司", "某某公司", "【】"]
# 只抓"本项目自封第一"的情形；引用竞品的"全球首个"、否定句"不称全国首个"不算
UNIQUE = re.compile(r"(本项目|本次|本届|该展|定位为|定位是)[^。；\n]{0,25}?(全国首个|全国唯一|全球首个|世界首个|首个国家级)"
                    r"|(全国首个|全国唯一|全球首个|世界首个)[^。；\n]{0,12}?(独立展|专题展|专业展|博览会)")
NEG = ("不称", "不主张", "不使用", "而非", "并未", "非全国", "不表述", "不宣称",
       "不作", "不做", "不设", "无法判定", "未取得", "暂无", "待检索", "待核实", "不适用", "暂定")
NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(亿元|亿美元)")
SRC = re.compile(r"(20\d\d|来源|据|统计|数据|报告|公告|年报|白皮书|年鉴|官网|报道|新闻|发布|规划|方案|《|待核实|待测算|预估|区间|假设|口径)")
CN_NUM = "一二三四五六七八九十"


def _tables(md: str):
    out, cur = [], []
    for ln in md.splitlines():
        s = ln.strip()
        if s.startswith("|"):
            if re.fullmatch(r"[\s:\-|]+", s):
                continue
            cur.append([c.strip() for c in s.strip("|").split("|")])
        elif cur:
            if len(cur) >= 3:
                out.append(cur)
            cur = []
    if len(cur) >= 3:
        out.append(cur)
    return out


def _pair(cell: str):
    """把 '60—225' / '494—1,176' / '1,290-2,050（100%口径）' 解析成 (低, 高)。

    先剥离括注与百分比，避免 '按100%去化上限' 这类说明被当成金额端点。
    """
    s = re.sub(r"[（(][^）)]*[）)]", "", cell)
    s = re.sub(r"\d+(?:\.\d+)?\s*[%％]", "", s)
    nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]
    if not nums:
        return None
    return (nums[0], nums[-1]) if len(nums) > 1 else (nums[0], nums[0])


def _check_budget(budget: str):
    stars = []
    for tbl in _tables(budget):
        hdr = tbl[0]
        idx = next((i for i, c in enumerate(hdr) if "金额" in c), None)
        if idx is None:
            continue
        declared, rows = None, []
        for r in tbl[1:]:
            if idx >= len(r):
                continue
            joined = "".join(r)
            if any(x in r[0] for x in ("合计", "总计", "小计")):
                declared = _pair(r[idx])
            else:
                p = _pair(r[idx])
                if p:
                    rows.append(p)
        if not declared or not rows:
            continue
        lo, hi = sum(r[0] for r in rows), sum(r[1] for r in rows)
        dl, dh = declared
        if dl and abs(lo - dl) > max(3.0, dl * 0.03):
            stars.append(f"预算账不平：明细低值合计 {lo:.0f} ≠ 声称 {dl:.0f}")
        if dh and abs(hi - dh) > max(3.0, dh * 0.03):
            stars.append(f"预算账不平：明细高值合计 {hi:.0f} ≠ 声称 {dh:.0f}")
    return stars


def check_dir(d) -> dict:
    d = Path(d)
    text = {f.name: f.read_text(encoding="utf-8") for f in sorted(d.glob("0*.md"))}
    all_text = "\n".join(text.values())
    stars, suggests = [], []

    # 1 章节完整性（正文分两个文件：03 一至六、04 七至十一）
    body = "\n".join(v for k, v in text.items() if k[:2] in ("03", "04"))
    missing = [f"{n}、" for n in CN_NUM[:11] if not re.search(rf"^#{{2,4}}\s*{n}、", body, re.M)]
    if missing:
        stars.append(f"方案正文章节缺失：{' '.join(missing)}（11章须齐）")

    # 2 禁用词
    hits = [w for w in BANNED if w in all_text]
    if hits:
        suggests.append("禁用词出现：" + "、".join(hits) + "（须改写）")

    # 3 无来源的市场规模类数字（只查分析/正文/测算，画像与执行包里的目标数不算）
    bad = []
    for name, txt in text.items():
        if name[:2] not in ("02", "03", "04", "05"):
            continue
        for ln in txt.splitlines():
            if SRC.search(ln) or ln.strip().startswith("|"):
                continue
            for m in NUM.finditer(ln):
                seg = ln[max(0, m.start() - 6):m.end() + 4]
                if "—" in seg or "-" in seg:  # 区间值多为测算/预估
                    continue
                bad.append(f"{name}: {ln.strip()[:50]}")
                break
    if bad:
        stars.append(f"无来源数字 {len(bad)} 处（首条 {bad[0]}）")

    # 4 自封唯一性
    claims = []
    for ln in all_text.splitlines():
        for m in UNIQUE.finditer(ln):
            s = max(0, m.start() - 12)
            if any(n in ln[s:m.end() + 12] for n in NEG):
                continue
            claims.append(m.group(0)[:30])
    if claims:
        stars.append(f"自封唯一性表述 {len(set(claims))} 处：须有检索证据，否则改'西北首个'并注明全国同题材项目")

    # 5 占位残留
    ph = [p for p in PLACEHOLDER if p in all_text]
    if ph:
        suggests.append("占位残留：" + "、".join(ph))

    # 6 预算对账
    stars += _check_budget(next((v for k, v in text.items() if k.startswith("05")), ""))

    # 7 待核实清点
    n_unverified = all_text.count("待核实") + all_text.count("待测算")
    if n_unverified > 60:
        suggests.append(f"待核实/待测算 {n_unverified} 处偏多：调研不足，先补数据再定稿")

    # 8 空章
    for name, txt in text.items():
        if len(txt) < 400:
            stars.append(f"{name} 仅 {len(txt)} 字，疑似未产出")

    return {"files": list(text), "chars": len(all_text), "stars": stars,
            "suggests": suggests, "unverified": n_unverified, "pass": not stars}


def main():
    d = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    r = check_dir(d)
    print(json.dumps({k: r[k] for k in ("chars", "unverified", "pass")}, ensure_ascii=False))
    for s in r["stars"]:
        print("★", s)
    for s in r["suggests"]:
        print("○", s)
    sys.exit(0 if r["pass"] else 2)


if __name__ == "__main__":
    main()