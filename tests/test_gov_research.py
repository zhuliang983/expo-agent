# -*- coding: utf-8 -*-
"""报政府版与自动调研的纯逻辑测试（不联网、不调模型）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gov  # noqa
import research  # noqa

GOOD = """
## 九、恳请支持事项
1. 恳请市商务局在年度重点展会名录方面给予支持：纳入名录。
2. 恳请市财政局在展位补贴方面给予支持：按总投入 50% 以内给予支持。
3. 恳请市博览局在协调场馆档期方面给予支持：锁定 2028 年上半年档期。
4. 恳请市卫健委在医疗救护配置方面给予支持：开通审批绿色通道。
5. 恳请属地区政府在场地方面给予支持：落实赛事场地。
## 八、风险防控与安全保障
- 人流熔断阈值：单日到场达核定容量 80% 即停止放行；医疗点每 5000 人次 1 个。
风险处置按部门分工执行。
"""


def test_good_gov_passes():
    assert gov.check(GOOD) == []


def test_internal_leak_flagged():
    stars = gov.check(GOOD + "\n首年展位去化目标 85%，毛利率 22%。")
    assert any("内部口径" in s for s in stars)


def test_missing_requests_flagged():
    stars = gov.check("## 一、项目概要\n无\n## 八、风险防控与安全保障\n人流熔断与医疗点已配置。")
    assert any("恳请支持事项不足" in s for s in stars)


def test_support_over_50_flagged():
    stars = gov.check(GOOD + "\n拟请财政支持占比 65%。")
    assert any("超过 50%" in s for s in stars)


def test_province_scope_flagged():
    stars = gov.check(GOOD + "\n本项目面向全省招展。")
    assert any("全省" in s for s in stars)


def test_unsourced_amount_flagged():
    stars = gov.check(GOOD + "\n预计带动消费 32亿元。")
    assert any("无来源数字" in s for s in stars)


def test_queries_no_city_duplication():
    qs = research.build_queries("2028成都国际宠物产业博览会", "成都", 2028)
    assert all("成都 成都" not in q for q in qs)
    assert any("成都" in q for q in qs)
    assert len(qs) == 10