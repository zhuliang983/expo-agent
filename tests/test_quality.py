# -*- coding: utf-8 -*-
"""质检闸门单元测试：不需要 API Key，全部本地判定。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quality import check_dir  # noqa

CH = ["一、项目背景与政策依据", "二、产业基础与市场需求", "三、同类项目调研与竞品对标",
      "四、项目定位与差异化", "五、总体方案", "六、展区设置与核心内容", "七、同期活动",
      "八、招商招展方案", "九、观众与买家组织", "十、经费预算与筹措", "十一、组织保障与风险防控"]


def _write(tmp_path, **files):
    for name, text in files.items():
        (tmp_path / name.replace("__", "_")).write_text(text, encoding="utf-8")
    return tmp_path


def _body(upto=11, extra=""):
    return "\n".join(f"## {c}\n\n正文内容，说明做法与口径。" for c in CH[:upto]) + "\n" + extra


def test_all_chapters_pass(tmp_path):
    _write(tmp_path, **{"01__需求解析.md": "x" * 500, "02__四维.md": "x" * 500,
                        "03__正文上.md": _body(6) + "x" * 300,
                        "04__正文下.md": "\n".join(f"## {c}" for c in CH[6:]) + "x" * 900})
    assert check_dir(tmp_path)["pass"], check_dir(tmp_path)["stars"]


def test_missing_chapter_flagged(tmp_path):
    _write(tmp_path, **{"03__正文上.md": _body(6) + "x" * 300,
                        "04__正文下.md": "## 七、同期活动\n" + "x" * 300})
    r = check_dir(tmp_path)
    assert not r["pass"]
    assert any("章节缺失" in s for s in r["stars"])


def test_unsourced_market_number_flagged(tmp_path):
    _write(tmp_path, **{"03__正文上.md": _body(6) + "\n\n行业规模达到 3200亿元。"})
    assert any("无来源数字" in s for s in check_dir(tmp_path)["stars"])


def test_sourced_number_ok(tmp_path):
    _write(tmp_path, **{"03__正文上.md": _body(6) + "\n\n行业规模达到 3200亿元（某某研究院《报告》，2025年）。"})
    assert not any("无来源数字" in s for s in check_dir(tmp_path)["stars"])


def test_unique_claim_flagged(tmp_path):
    _write(tmp_path, **{"03__正文上.md": _body(6) + "\n\n本项目是全国首个长寿医学专题展。"})
    assert any("唯一性" in s for s in check_dir(tmp_path)["stars"])


def test_unique_negation_not_flagged(tmp_path):
    _write(tmp_path, **{"03__正文上.md": _body(6) + "\n\n本项目不称全国首个，只主张西北首个。"})
    assert not any("唯一性" in s for s in check_dir(tmp_path)["stars"])


def test_budget_balance(tmp_path):
    tbl = """
| 科目 | 口径 | 金额区间（万元） |
|---|---|---|
| 场馆租金 | 100×5天 | 60—225 |
| 搭建 | 800×面积 | 45—95 |
| **合计** | — | 105—320 |
"""
    _write(tmp_path, **{"05__经费测算.md": tbl + "x" * 400})
    assert not any("账不平" in s for s in check_dir(tmp_path)["stars"])


def test_budget_mismatch_flagged(tmp_path):
    tbl = """
| 科目 | 口径 | 金额区间（万元） |
|---|---|---|
| 场馆租金 | 100×5天 | 60—225 |
| 搭建 | 800×面积 | 45—95 |
| **合计** | — | 900—1000 |
"""
    _write(tmp_path, **{"05__经费测算.md": tbl + "x" * 400})
    assert any("账不平" in s for s in check_dir(tmp_path)["stars"])