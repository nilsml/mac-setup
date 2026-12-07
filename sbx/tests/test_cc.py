import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    SPEC = importlib.util.spec_from_file_location("cc_manager", ROOT / "cc.py")
    CC = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(CC)
    RSPEC = importlib.util.spec_from_file_location("cc_runtime", ROOT / "cc_runtime.py")
    RUNTIME = importlib.util.module_from_spec(RSPEC)
    RSPEC.loader.exec_module(RUNTIME)

SBX_BLOCK = "<!-- sbx:guidance start -->\nsbx\n<!-- sbx:guidance end -->\n"


class MergeTest(unittest.TestCase):
    def test_appends_after_sbx_block(self):
        result = RUNTIME.merged(SBX_BLOCK, "Hei")
        self.assertTrue(result.startswith(SBX_BLOCK))
        self.assertTrue(result.endswith("<!-- nml:start -->\nHei\n<!-- nml:end -->\n"))

    def test_second_run_replaces_instead_of_duplicating(self):
        once = RUNTIME.merged(SBX_BLOCK, "Hei")
        twice = RUNTIME.merged(once, "Ny tekst")
        self.assertEqual(twice.count("<!-- nml:start -->"), 1)
        self.assertIn("Ny tekst", twice)
        self.assertNotIn("Hei", twice)
        self.assertTrue(twice.startswith(SBX_BLOCK))

    def test_empty_file_gets_only_own_block(self):
        self.assertEqual(RUNTIME.merged("", "Hei"), "<!-- nml:start -->\nHei\n<!-- nml:end -->\n")


class StatuslineTest(unittest.TestCase):
    def test_only_statusline_changes_and_sbx_hooks_stay(self):
        settings = {"hooks": {"Stop": [{"x": 1}]}, "model": "sonnet",
                    "statusLine": {"type": "command", "command": "gammel"}}
        result = RUNTIME.with_statusline(settings)
        self.assertEqual(result["hooks"], settings["hooks"])
        self.assertEqual(result["model"], "sonnet")
        self.assertIn("statusline-command.sh", result["statusLine"]["command"])
        self.assertIn("claude-status", result["statusLine"]["command"])
        self.assertEqual(settings["statusLine"]["command"], "gammel")


class NameTest(unittest.TestCase):
    def test_name_is_stable_and_valid(self):
        name = CC.sandbox_name(Path("/Users/x/Dev/Solea/nfi"))
        self.assertEqual(name, CC.sandbox_name(Path("/Users/x/Dev/Solea/nfi")))
        self.assertRegex(name, r"^cs-nfi-[0-9a-f]{10}$")


if __name__ == "__main__":
    unittest.main()
