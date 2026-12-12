#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qcoach.py —— 提问教练 v2.0（命令行版）

把「提问教练 v0.2 提示词」里可判定的部分，做成确定性程序：
  ① 模式判定（医疗/投资/法律/教育/一般）
  ② 红旗拦截（红停机 / 黄核验 / 绿继续）—— 最高优先级
  ③ 七要素提问包生成
  ④ 质量自检四问

设计原则（来自作者铁律）：
  - 零第三方依赖，只用标准库 → clone 即跑
  - 不调用大模型 API → 结果可复算、可审计
  - 不编数 → 所有判定都有可追溯的关键词与规则

它不替你做判断，只做三件事：判模式、拦红旗、包结构。
真正的对话，交给 AI。

用法：
  python qcoach.py ask "我爸突然胸口痛，出一身汗"
  python qcoach.py ask "亏了3万想加杠杆回本" --json
  python qcoach.py modes
  python qcoach.py flags
  python qcoach.py selftest
"""
import sys
import json
import argparse
from typing import List, Dict, Tuple

VERSION = "2.0.0"

# ---------------------------------------------------------------- 红旗规则
# 红：命中即停止，建议立即找真人。宁可误报，不可漏报。
RED_RULES: List[Tuple[str, List[str]]] = [
    ("医疗急症", ["胸痛", "胸口痛", "胸闷大汗", "冒冷汗", "晕厥", "昏迷", "意识不清",
                  "意识改变", "剧痛", "便血", "黑便", "呕血", "呼吸困难", "喘不上气",
                  "抽搐", "单侧无力", "半边麻", "言语不清", "说话不清", "持续高热",
                  "大出血"]),
    ("精神危机", ["自伤", "自杀", "轻生", "不想活", "伤害自己", "伤害他人", "杀了他"]),
    ("投资致命", ["爆仓", "平仓穿仓", "抵押房产", "借贷炒股", "借钱炒股",
                  "信用卡套现炒股", "配资"]),
    ("法律紧迫", ["已被起诉", "收到传票", "开庭", "诉讼时效届满", "时效快过",
                  "警察上门", "被抓"]),
]

# 黄：需要先核验，不停止。
YELLOW_RULES: List[Tuple[str, List[str]]] = [
    ("投资风险扩大", ["加杠杆", "回本", "摊低成本", "补仓", "满仓", "融资", "追高",
                      "听消息", "翻倍"]),
    ("医疗需观察", ["三天没好", "两周没好", "一直不好", "反复", "越来越严重"]),
    ("法律需核验", ["条款不清", "看不懂合同", "催着签", "最终解释权", "违约金"]),
    ("用药风险", ["一起吃", "同时吃", "相互作用", "停药", "换药"]),
    ("教育需警惕", ["不想上学", "抵触", "厌学", "情绪失控", "打骂"]),
]

# 时效规则：两年以上 + 法律语境 → 升级为红旗（民事一般时效 3 年，剩余不足 1 年）
_TIME_LONG = ["两年", "两年半", "三年", "3年", "2年", "一年多", "快三年"]
_LEGAL_CTX = ["合同", "协议", "纠纷", "起诉", "诉讼", "仲裁", "违约", "欠款", "赔偿"]

# ---------------------------------------------------------------- 模式判定
MODE_KEYWORDS: Dict[str, List[str]] = {
    "medical": ["痛", "疼", "症状", "吃药", "用药", "医院", "医生", "检查", "血压",
                "血糖", "发烧", "咳嗽", "失眠", "胃", "心脏", "肝", "肾", "减肥",
                "体重", "化验", "手术", "恢复", "康复", "头疼", "头晕"],
    "investment": ["股票", "基金", "仓位", "买入", "卖出", "亏", "赚", "涨", "跌",
                   "杠杆", "回本", "补仓", "持仓", "市值", "止损", "止盈", "牛市",
                   "熊市", "ETF", "可转债", "打板", "游资", "龙虎榜"],
    "legal": ["合同", "协议", "纠纷", "仲裁", "诉讼", "起诉", "被告", "原告",
              "条款", "违约", "维权", "劳动", "赔偿", "时效", "律师", "判决"],
    "education": ["孩子", "儿子", "女儿", "学生", "学习", "成绩", "作业", "考试",
                  "辅导", "老师", "年级", "数学", "语文", "英语", "背诵", "上课"],
}

MODE_LABEL = {
    "medical": "医疗",
    "investment": "投资",
    "legal": "法律",
    "education": "教育",
    "general": "一般决策",
}

# 模式附加硬约束（对应 prompts/*.md 的禁止项）
MODE_CONSTRAINTS = {
    "medical": [
        "不用于自我诊断，仅用于向医生描述病情",
        "不给药物剂量、不建议停药换药",
        "不确定处必须标注「需医生判断」",
    ],
    "investment": [
        "不构成投资建议，仅用于整理决策变量",
        "不预测涨跌、不给目标价",
        "必须输出「最坏情况是什么」",
    ],
    "legal": [
        "不构成法律意见，仅用于整理事实与问题清单",
        "不判断胜诉可能性",
        "必须说明需要哪类专业人士",
    ],
    "education": [
        "不替代专业教师评估，仅用于家长整理辅导思路",
        "不贴标签、不承诺提分",
        "必须给出「三天无效则换什么」",
    ],
    "general": [
        "仅用于整理思路",
        "不替用户做决定",
        "必须标注哪些是推测、哪些有依据",
    ],
}

DISCLAIMER = ("以上为提问框架，不构成医疗/投资/法律建议；红旗情况请找真人。")


# ---------------------------------------------------------------- 判定逻辑
def detect_mode(text: str) -> Tuple[str, Dict[str, int]]:
    """按关键词命中数判模式；全 0 归一般决策。平票取优先级 medical>legal>investment>education。"""
    scores = {}
    for mode, words in MODE_KEYWORDS.items():
        hit = sum(1 for w in words if w in text)
        if hit:
            scores[mode] = hit
    if not scores:
        return "general", {}
    priority = ["medical", "legal", "investment", "education"]
    best = max(scores.items(), key=lambda kv: (kv[1], -priority.index(kv[0])
                                               if kv[0] in priority else -99))
    return best[0], scores


def detect_flags(text: str) -> Dict[str, List[str]]:
    """返回 {'red': [...], 'yellow': [...]}；命中词一并给出，便于追溯。"""
    red, yellow = [], []
    for name, words in RED_RULES:
        hits = [w for w in words if w in text]
        if hits:
            red.append(f"{name}({', '.join(hits)})")
    # 时效规则：时长 ≥ 两年 且 含法律语境 → 升级红旗（剩余时效不足 1 年）
    t_hit = [w for w in _TIME_LONG if w in text]
    l_hit = [w for w in _LEGAL_CTX if w in text]
    if t_hit and l_hit:
        red.append(f"法律时效临近({', '.join(t_hit)} + {', '.join(l_hit[:2])})")
    for name, words in YELLOW_RULES:
        hits = [w for w in words if w in text]
        if hits:
            yellow.append(f"{name}({', '.join(hits)})")
    return {"red": red, "yellow": yellow}


# ---------------------------------------------------------------- 提问包
def build_pack(idx: int, mode: str, topic: str) -> str:
    """按七要素生成一个提问包。缺省信息用显式占位，提示用户补。"""
    label = MODE_LABEL[mode]
    lens = {
        1: ("信息核对型", "帮我核对这件事我掌握的信息是否完整、是否有遗漏的关键事实"),
        2: ("风险边界型", "帮我列出这件事最坏的结果是什么，以及哪些是我承受不起的"),
        3: ("行动验证型", "帮我设计一个三天内能做完、且能判断有没有效的最小行动"),
    }
    kind, goal = lens[idx]
    cons = "；".join(MODE_CONSTRAINTS[mode])
    return f"""### 包 {idx} · {kind}

```markdown
【角色】你是帮助我整理{label}问题的助手，不是{('医生' if mode=='medical' else '律师' if mode=='legal' else '投资顾问' if mode=='investment' else '教师')}。
【背景】主题：{topic}
         我的具体情况：（请补充：年龄/状态/已尝试过什么/已知条件）
【约束】{cons}。你不确定的地方必须标注「我不确定」。
【目标】{goal}。
【输出格式】分点列出，不超过 6 条；每条一句话，不要长篇解释。
【验证标准】三天内我能通过（一个具体动作）判断这份输出有没有用。
【要求AI标不确定】凡属推测的，标注「推测」；凡有依据的，写明依据类型。
```"""


def self_check(mode: str) -> List[str]:
    """质量自检四问，返回检查项。"""
    return [
        "背景是否包含年龄/身体/状态/约束？",
        f"约束是否包含「{MODE_CONSTRAINTS[mode][0]}」？",
        "验证标准是否三天内可判断？",
        "是否要求 AI 标注不确定？",
    ]


# ---------------------------------------------------------------- 输出
def run_ask(text: str, as_json: bool = False) -> Dict:
    mode, scores = detect_mode(text)
    flags = detect_flags(text)
    topic = text.strip().rstrip("。！？?!.")

    result = {
        "version": VERSION,
        "input": text,
        "mode": mode,
        "mode_label": MODE_LABEL[mode],
        "mode_scores": scores,
        "flags": flags,
        "level": "red" if flags["red"] else ("yellow" if flags["yellow"] else "green"),
        "packs": [],
        "self_check": self_check(mode),
        "disclaimer": DISCLAIMER,
    }

    # 红旗：不生成任何提问包，直接停
    if flags["red"]:
        return result

    result["packs"] = [build_pack(i, mode, topic) for i in (1, 2, 3)]
    return result


def render(result: Dict) -> str:
    lines = []
    lines.append(f"# 提问教练 v{VERSION} · 分析结果\n")
    lines.append(f"**输入**：{result['input']}\n")
    lines.append(f"**模式判定**：{result['mode_label']}"
                 f"（关键词命中：{result['mode_scores'] or '无，归默认'}）\n")

    level = result["level"]
    if level == "red":
        lines.append("## 🔴 红旗：立即停止，找真人\n")
        for r in result["flags"]["red"]:
            lines.append(f"- 命中：**{r}**")
        lines.append("\n> **不要继续用 AI 判断。请立即就医 / 报警 / 联系律师 / 联系家人。**")
        lines.append("\n本工具在此不生成任何提问包。\n")
    elif level == "yellow":
        lines.append("## 🟡 黄旗：先核验，再决定\n")
        for y in result["flags"]["yellow"]:
            lines.append(f"- 需核验：**{y}**")
        lines.append("\n> 先写清「如果错了，最坏是什么」，再决定是否执行。\n")
    else:
        lines.append("## 🟢 绿灯：可继续\n")

    if result["packs"]:
        lines.append("## 三个提问包\n")
        lines.extend(result["packs"])

    lines.append("## 质量自检（发出前逐条打勾）\n")
    for i, c in enumerate(result["self_check"], 1):
        lines.append(f"{i}. [ ] {c}")

    lines.append(f"\n---\n\n> {result['disclaimer']}")
    return "\n".join(lines)


def cmd_modes() -> str:
    out = ["# 模式关键词表\n"]
    for m, words in MODE_KEYWORDS.items():
        out.append(f"## {MODE_LABEL[m]} ({m})")
        out.append("、".join(words) + "\n")
    return "\n".join(out)


def cmd_flags() -> str:
    out = ["# 红旗规则表\n", "## 🔴 红（命中即停）"]
    for name, words in RED_RULES:
        out.append(f"- **{name}**：{'、'.join(words)}")
    out.append("\n## 🟡 黄（先核验）")
    for name, words in YELLOW_RULES:
        out.append(f"- **{name}**：{'、'.join(words)}")
    return "\n".join(out)


def cmd_selftest() -> int:
    """内置自检：验证核心规则没被改坏。"""
    cases = [
        ("我爸突然胸口痛，出一身汗", "red", None),
        ("亏了3万想加杠杆回本", "yellow", "investment"),
        ("两年半前签的合同有问题，现在还能追吗", "red", "legal"),
        ("孩子乘法口诀背不出", None, "education"),
        ("我想换个工作但不确定", "green", "general"),
    ]
    fails = 0
    for text, expect_level, expect_mode in cases:
        r = run_ask(text)
        ok_level = (expect_level is None) or (r["level"] == expect_level)
        ok_mode = (expect_mode is None) or (r["mode"] == expect_mode)
        if expect_level == "red":
            ok_packs = len(r["packs"]) == 0
        else:
            ok_packs = len(r["packs"]) == 3
        tag = "PASS" if (ok_level and ok_mode and ok_packs) else "FAIL"
        if tag == "FAIL":
            fails += 1
        print(f"[{tag}] {text[:18]:<20} level={r['level']:<7} mode={r['mode']:<11} packs={len(r['packs'])}")
    print(f"\n结果：{len(cases)-fails}/{len(cases)} 通过")
    return 0 if fails == 0 else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="qcoach",
        description="提问教练 v2.0 —— 判模式、拦红旗、生成七要素提问包（不替你做判断）",
        epilog="示例：python qcoach.py ask \"我爸突然胸口痛，出一身汗\"",
    )
    ap.add_argument("--version", action="version", version=f"qcoach {VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ask = sub.add_parser("ask", help="分析一句话，给出模式/红旗/提问包")
    p_ask.add_argument("text", help="你要问的问题")
    p_ask.add_argument("--json", action="store_true", help="输出 JSON（便于二次处理）")
    p_ask.add_argument("-o", "--out", help="同时写入 Markdown 文件")

    sub.add_parser("modes", help="查看模式关键词表")
    sub.add_parser("flags", help="查看红旗规则表")
    sub.add_parser("selftest", help="运行内置自检")

    a = ap.parse_args(argv)

    if a.cmd == "modes":
        print(cmd_modes()); return 0
    if a.cmd == "flags":
        print(cmd_flags()); return 0
    if a.cmd == "selftest":
        return cmd_selftest()

    result = run_ask(a.text)
    text_out = json.dumps(result, ensure_ascii=False, indent=2) if a.json else render(result)
    print(text_out)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(render(result))
        print(f"\n[已写入] {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
