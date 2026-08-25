"""Minecraft Plugin Checker の自動テスト。

サンプルバグプラグイン (sample-buggy-plugin) に対して各ルールが期待通り発火することと、
正しい実装 (GoodListener) で誤検知が発生しないことを確認する。

実行: python3 -m unittest discover -s tests -v
"""

import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from checker.cli import apply_filters, build_parser, main, scan  # noqa: E402
from checker.finding import Severity  # noqa: E402
from checker.java import JavaSource, mask_source  # noqa: E402

SAMPLE = REPO / "sample-buggy-plugin"


def scan_sample() -> object:
    return scan(SAMPLE, [])


def rules_of(result) -> dict:
    out = {}
    for f in result.findings:
        out.setdefault(f.rule_id, []).append(f)
    return out


class MaskTest(unittest.TestCase):
    def test_mask_keeps_positions(self):
        src = 'int x = 1; // コメント "文字列"\nString s = "abc"; /* ブロック */\n'
        masked = mask_source(src)
        self.assertEqual(len(masked), len(src))
        self.assertEqual(masked.count("\n"), src.count("\n"))
        self.assertNotIn("abc", masked)
        self.assertIn('"', masked)          # 引用符は残る
        self.assertNotIn("コメント", masked)

    def test_mask_keeps_line_numbers(self):
        src = "int a;\n// c\nint b;\n"
        masked = mask_source(src)
        idx = masked.index("int b")
        line = masked.count("\n", 0, idx) + 1
        self.assertEqual(line, 3)   # コメント行を含めて 3 行目


class ParserTest(unittest.TestCase):
    def test_methods_and_annotations(self):
        src = (SAMPLE / "src/main/java/com/example/buggy/GuiListener.java").read_text()
        js = JavaSource(Path("GuiListener.java"), src)
        names = {m.name for m in js.methods}
        self.assertIn("onClick", names)
        self.assertIn("openMenu", names)
        onClick = next(m for m in js.methods if m.name == "onClick")
        self.assertIn("EventHandler", onClick.annotations)
        self.assertIn("InventoryClickEvent", onClick.params)

    def test_scheduler_regions(self):
        src = (SAMPLE / "src/main/java/com/example/buggy/AsyncSaveTask.java").read_text()
        js = JavaSource(Path("AsyncSaveTask.java"), src)
        self.assertTrue(any(r.is_async for r in js.scheduler_regions))
        good = (SAMPLE / "src/main/java/com/example/buggy/GoodListener.java").read_text()
        jg = JavaSource(Path("GoodListener.java"), good)
        self.assertTrue(any(not r.is_async for r in jg.scheduler_regions))


class RuleFireTest(unittest.TestCase):
    """サンプルに仕込んだバグが検知されること。"""

    @classmethod
    def setUpClass(cls):
        cls.result = scan_sample()
        cls.by_rule = rules_of(cls.result)

    def assertFired(self, rule_id, file_fragment):
        hits = self.by_rule.get(rule_id, [])
        self.assertTrue(hits, f"{rule_id} が発火していません")
        self.assertTrue(
            any(file_fragment in f.file for f in hits),
            f"{rule_id} が {file_fragment} で発火していません: {[f.file for f in hits]}",
        )

    def test_dup_rules(self):
        self.assertFired("DUP001", "GuiListener")
        self.assertFired("DUP002", "DupeShopCommand")
        self.assertFired("DUP003", "DupeShopCommand")
        self.assertFired("DUP004", "DeathDropListener")
        self.assertFired("DUP005", "DropRewardListener")
        self.assertFired("DUP006", "GuiListener")
        self.assertFired("DUP007", "GuiListener")

    def test_exc_rules(self):
        self.assertFired("EXC001", "AsyncSaveTask")
        self.assertFired("EXC002", "PlayerCache")
        self.assertFired("EXC003", "DupeShopCommand")
        self.assertFired("EXC004", "DupeShopCommand")
        self.assertFired("EXC005", "DupeShopCommand")
        self.assertFired("EXC006", "DupeShopCommand")
        self.assertFired("EXC007", "WarpCommand")
        self.assertFired("EXC008", "PlayerCache")
        self.assertFired("EXC009", "WarpCommand")

    def test_thr_rules(self):
        self.assertFired("THR001", "ChatListener")
        self.assertFired("THR002", "AsyncSaveTask")
        self.assertFired("THR003", "AsyncSaveTask")
        self.assertFired("THR004", "AsyncSaveTask")

    def test_mem_rules(self):
        self.assertFired("MEM001", "PlayerCache")
        self.assertFired("MEM002", "PlayerCache")

    def test_log_rules(self):
        self.assertFired("LOG001", "GuiListener")
        self.assertFired("LOG002", "WarpCommand")
        self.assertFired("LOG003", "WarpCommand")
        self.assertFired("LOG004", "WarpCommand")

    def test_misc_rules(self):
        self.assertFired("PRF001", "WarpCommand")
        self.assertFired("DEP001", "PlayerCache")
        self.assertFired("DEP002", "PlayerCache")
        self.assertFired("OTH001", "ChatListener")

    def test_all_30_rules_registered(self):
        from checker.rules import all_rules

        self.assertEqual(len(all_rules()), 30)

    def test_no_false_positive_on_good_listener(self):
        hits = [f for f in self.result.findings if "GoodListener" in f.file]
        self.assertEqual(
            hits, [],
            f"GoodListener (正しい実装) で誤検知: {[(f.rule_id, f.line) for f in hits]}",
        )


class CliTest(unittest.TestCase):
    def test_exit_code_1_when_findings(self):
        code = main([str(SAMPLE), "--no-color", "--quiet"])
        self.assertEqual(code, 1)

    def test_severity_filter(self):
        result = scan_sample()
        filtered = apply_filters(result, "critical", "")
        self.assertTrue(filtered.findings)
        self.assertTrue(all(f.severity == Severity.CRITICAL for f in filtered.findings))

    def test_category_filter(self):
        result = scan_sample()
        filtered = apply_filters(result, "all", "duplication")
        self.assertTrue(filtered.findings)
        self.assertTrue(all(f.category.value == "duplication" for f in filtered.findings))

    def test_missing_path(self):
        code = main(["/definitely/not/existing/path"])
        self.assertEqual(code, 2)

    def test_json_and_md_reports(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            jp = Path(td) / "r.json"
            mp = Path(td) / "r.md"
            code = main([str(SAMPLE), "--no-color", "--quiet", "--json", str(jp), "--md", str(mp)])
            self.assertEqual(code, 1)
            import json

            data = json.loads(jp.read_text(encoding="utf-8"))
            self.assertIn("findings", data)
            self.assertGreater(len(data["findings"]), 30)
            md = mp.read_text(encoding="utf-8")
            self.assertIn("Minecraft Plugin Checker レポート", md)
            self.assertIn("DUP002", md)

    def test_run_as_module(self):
        proc = subprocess.run(
            [sys.executable, "-m", "checker", str(SAMPLE), "--no-color", "--quiet"],
            capture_output=True, text=True, cwd=REPO,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("増殖バグ", proc.stdout)

    def test_list_rules(self):
        proc = subprocess.run(
            [sys.executable, "-m", "checker", "--list-rules"],
            capture_output=True, text=True, cwd=REPO,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("DUP002", proc.stdout)
        self.assertIn("EXC004", proc.stdout)


class RobustnessTest(unittest.TestCase):
    def test_broken_source_does_not_crash(self):
        weird = "public class {{{ (unterminated \" string\n void x( {\n"
        result = scan_for_text(weird)
        self.assertIsNotNone(result)   # クラッシュしない

    def test_empty_dir(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            result = scan(Path(td), [])
            self.assertEqual(result.findings, [])
            self.assertEqual(result.files, [])


def scan_for_text(text: str):
    import tempfile

    from checker.rules import run_all

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "Weird.java"
        p.write_text(text, encoding="utf-8")
        js = JavaSource(p, text)
        return run_all(js, "Weird.java")


if __name__ == "__main__":
    unittest.main()
