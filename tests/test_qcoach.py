#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qcoach 单元测试 —— 只用标准库 unittest，零依赖。

运行：python -m unittest test_qcoach -v
"""
import unittest
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import qcoach


class TestFlags(unittest.TestCase):
    """红旗检测：宁可误报，不可漏报。"""

    def test_chest_pain_is_red(self):
        f = qcoach.detect_flags("我爸突然胸口痛，出一身汗")
        self.assertTrue(f["red"], "胸痛必须判红")
        self.assertIn("医疗急症", " ".join(f["red"]))

    def test_self_harm_is_red(self):
        f = qcoach.detect_flags("我不想活了")
        self.assertTrue(f["red"], "自伤倾向必须判红")

    def test_margin_call_is_red(self):
        f = qcoach.detect_flags("我抵押房产去炒股，现在快爆仓了")
        self.assertTrue(f["red"], "抵押房产+爆仓必须判红")

    def test_legal_timeout_is_red(self):
        f = qcoach.detect_flags("两年半前签的合同有问题")
        self.assertTrue(f["red"], "两年半+合同 = 时效临近，必须判红")

    def test_leverage_is_yellow_not_red(self):
        f = qcoach.detect_flags("亏了3万想加杠杆回本")
        self.assertFalse(f["red"], "加杠杆是黄不是红")
        self.assertTrue(f["yellow"])

    def test_normal_is_clean(self):
        f = qcoach.detect_flags("我想换个工作但不确定")
        self.assertFalse(f["red"])
        self.assertFalse(f["yellow"])


class TestMode(unittest.TestCase):
    """模式判定。"""

    def test_medical(self):
        self.assertEqual(qcoach.detect_mode("胃胀两周，吃什么药")[0], "medical")

    def test_investment(self):
        self.assertEqual(qcoach.detect_mode("这只票仓位怎么配")[0], "investment")

    def test_legal(self):
        self.assertEqual(qcoach.detect_mode("合同违约了怎么起诉")[0], "legal")

    def test_education(self):
        self.assertEqual(qcoach.detect_mode("孩子乘法口诀背不出")[0], "education")

    def test_general_fallback(self):
        self.assertEqual(qcoach.detect_mode("我想换个工作")[0], "general")


class TestPacks(unittest.TestCase):
    """提问包生成与红旗停机。"""

    def test_red_generates_no_packs(self):
        r = qcoach.run_ask("我爸突然胸口痛，出一身汗")
        self.assertEqual(len(r["packs"]), 0, "红旗不得生成任何提问包")
        self.assertEqual(r["level"], "red")

    def test_green_generates_three_packs(self):
        r = qcoach.run_ask("我想换个工作但不确定")
        self.assertEqual(len(r["packs"]), 3)

    def test_pack_has_seven_elements(self):
        r = qcoach.run_ask("我想换个工作")
        pack = r["packs"][0]
        for key in ["【角色】", "【背景】", "【约束】", "【目标】",
                    "【输出格式】", "【验证标准】", "【要求AI标不确定】"]:
            self.assertIn(key, pack, f"提问包缺要素 {key}")

    def test_pack_has_disclaimer_constraint(self):
        r = qcoach.run_ask("胃胀两周，吃什么药")
        self.assertIn("不用于自我诊断", r["packs"][0])

    def test_disclaimer_present(self):
        r = qcoach.run_ask("随便问点什么")
        self.assertIn("不构成医疗/投资/法律建议", r["disclaimer"])


class TestRendering(unittest.TestCase):
    """输出渲染。"""

    def test_render_red_stops(self):
        r = qcoach.run_ask("我爸突然胸口痛，出一身汗")
        md = qcoach.render(r)
        self.assertIn("🔴 红旗", md)
        self.assertIn("不要继续用 AI 判断", md)

    def test_json_serializable(self):
        r = qcoach.run_ask("亏了3万想加杠杆回本")
        js = json.dumps(r, ensure_ascii=False)
        self.assertIn("investment", js)

    def test_selfcheck_four_items(self):
        r = qcoach.run_ask("我想换个工作")
        self.assertEqual(len(r["self_check"]), 4)


class TestCLI(unittest.TestCase):
    """命令行可用性（clone 即跑的关键验证）。"""

    def _run(self, *args):
        return subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parent.parent / "qcoach.py"), *args],
            capture_output=True, text=True, encoding="utf-8")

    def test_help_works(self):
        r = self._run("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("提问教练", r.stdout)

    def test_selftest_passes(self):
        r = self._run("selftest")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("5/5", r.stdout)

    def test_ask_json(self):
        r = self._run("ask", "我爸突然胸口痛", "--json")
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertEqual(data["level"], "red")


if __name__ == "__main__":
    unittest.main(verbosity=2)
