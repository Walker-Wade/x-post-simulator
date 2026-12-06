"""Chinese lexicon for topics, hype, and claims a person still has to check.

This is a word list, not a model and not a verdict. A hit means "look at this",
never "this will travel" or "this is true".
"""

from __future__ import annotations

import re

from x_post_simulator.offline_review import Note

# Public writing habits. A hit is context, not a score.
TOPICS = (
    "开源",
    "模型",
    "提示词",
    "接口",
    "部署",
    "评测",
    "代理",
    "工作流",
    "命令行",
    "本地",
    "智能体",
    "agent",
    "上下文",
)

# Words that inflate a claim. Not a forecast of how the post will do.
HYPE = (
    "绝对",
    "颠覆",
    "炸裂",
    "爆款",
    "必火",
    "封神",
    "遥遥领先",
    "史诗级",
    "所有人",
    "改变世界",
    "YYDS",
    "天花板",
    "吊打",
    "秒杀",
    "碾压",
    "震惊",
    "必看",
    "史上最",
    "躺赚",
    "一夜暴富",
)

# Comparisons and quantities a human should check before posting.
VERIFY = (
    "快了",
    "慢了",
    "提升了",
    "提高了",
    "下降了",
    "降低了",
    "省了",
    "倍",
    "百分之",
    "最快",
    "最强",
    "最便宜",
    "首个",
    "美元",
)


def _hits(draft: str, words: tuple[str, ...]) -> list[str]:
    found: list[str] = []
    for word in words:
        if word.lower() in draft.lower() and word not in found:
            found.append(word)
    return found


def chinese_notes(draft: str) -> list[Note]:
    notes: list[Note] = []
    topics = _hits(draft, TOPICS)
    if topics:
        notes.append(Note("zh_topic", "、".join(topics), "info"))
    hype = _hits(draft, HYPE)
    if hype:
        notes.append(Note("zh_hype", "、".join(hype)))
    verify = _hits(draft, VERIFY)
    if re.search(r"\d+(?:\.\d+)?\s*[%％]", draft):
        verify.append("%")
    if verify:
        notes.append(
            Note(
                "zh_needs_verification",
                "、".join(verify) + "。需要人核对，工具不判真假。",
            )
        )
    return notes
