# -*- coding: utf-8 -*-
"""模型客户端：一处配置，全流程共用。

要点：
- 只用 OpenAI 兼容接口，任何厂商都能接；
- 默认关闭思考链（reasoning_effort=none）：部分模型思考 token 会吃满 max_tokens，
  导致 content 为空，正文变成思维链——这是最容易交付废稿的坑；
- 被截断自动上调 max_tokens 重写；
- 累计调用次数与 token，写进 manifest 留痕。
"""
import os
import sys
import time

BASE_URL = os.environ.get("EXPO_AGENT_BASE_URL", "https://api.openai.com/v1")
MODEL = os.environ.get("EXPO_AGENT_MODEL", "gpt-4o-mini")
USAGE = {"calls": 0, "tokens": 0}


def configure(model: str = "", base_url: str = ""):
    global MODEL, BASE_URL
    MODEL = model or MODEL
    BASE_URL = base_url or BASE_URL


def api_key() -> str:
    k = os.environ.get("OPENAI_API_KEY") or os.environ.get("EXPO_AGENT_API_KEY")
    if not k:
        sys.exit("缺少 API Key：请设置环境变量 OPENAI_API_KEY（或 EXPO_AGENT_API_KEY）")
    return k


def chat(system: str, user: str, max_tokens: int = 6000, temp: float = 0.2) -> str:
    from openai import OpenAI
    cli = OpenAI(api_key=api_key(), base_url=BASE_URL)
    extra = {"reasoning_effort": "none"}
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