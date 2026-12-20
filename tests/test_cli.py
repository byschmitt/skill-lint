from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def run_cli(self, status, *args):
        result = subprocess.run(
            [sys.executable, "-B", "skill_lint.py", *args], cwd=ROOT,
            capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(status, result.returncode, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout + result.stderr

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def file(self, name, text):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_demo_matches_readme(self):
        output = self.run_cli(1, "demo/AGENTS.md", "--add", "demo/SKILL.md")
        self.assertIn(output, (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn("1 possible conflict | 1 repeat | ~4 repeated tokens", output)
        self.assertLess(output.index("C01"), output.index("D01"))

    def test_origins_and_round_once(self):
        a = self.file("a.md", "- A\n* B c\n- A")
        b = self.file("b.md", "- A\n- B c")
        c = self.file("c.md", " * A \n- B\t   c\n* A")
        output = self.run_cli(1, a, b, "--add", c)
        for label in ("a.md:1", "a.md:3", "b.md:1", "c.md:3"):
            self.assertIn(label, output)
        self.assertIn("3 repeats | ~2 repeated tokens", output)
        self.assertEqual(output, self.run_cli(1, a, b, "--add", c))

    def test_front_matter_and_fences(self):
        a = self.file("a.md", "\ufeff---\n- Skip\n---\n~~~~py\n- Skip\n~~~\n"
                      "- Skip\n~~~~\n```js\n* Skip\n```\n* Keep")
        c = self.file("c.md", "- Skip\n- Keep")
        output = self.run_cli(1, a, "--add", c)
        self.assertIn("a.md:12", output)
        self.assertNotIn("Skip", output)

    def test_conflicts(self):
        a = self.file("a.md", "- SEMPRE testar\n- never Run!\n- Always Run!")
        c = self.file("c.md", "* Nunca testar\n- ALWAYS Run!")
        output = self.run_cli(1, a, "--add", c)
        self.assertIn("2 possible conflicts | 0 repeats", output)

    def test_clean(self):
        a = self.file("a.md", "- Always Run!\n- Never Run!\n- Always\n- Test.")
        c = self.file("c.md", "- Never\n- Never run!\n- Never Run! today\n"
                      "- Never Run! if ready\n- Never Stop!\n- Nunca Run!\n"
                      "- test.\n- Test\n+ Test.\n1. Test.\n- Never Run")
        self.assertIn("No matches", self.run_cli(0, a, "--add", c))

    def test_display_and_read_only(self):
        a = self.file("a.md", "- Ação\x1b[31m\u202e\n[link](missing.md)")
        c = self.file("c.md", a.read_text(encoding="utf-8"))
        before = [p.read_bytes() for p in (a, c)]
        output = self.run_cli(1, a, "--add", c)
        self.assertIn("Ação", output)
        self.assertNotIn("\x1b", output)
        self.assertNotIn("\u202e", output)
        self.assertEqual(before, [p.read_bytes() for p in (a, c)])

    def test_input_errors(self):
        empty = self.file("empty.md", "# Title")
        valid = self.file("valid.md", "- Read")
        invalid = self.folder / "bad.md"
        invalid.write_bytes(b"\xff")
        for path in (invalid, self.folder, self.folder / "missing.md"):
            self.assertIn(path.name, self.run_cli(2, valid, "--add", path))
        self.assertIn("base", self.run_cli(2, empty, "--add", valid))
        self.assertIn("candidate", self.run_cli(2, valid, "--add", empty))

    def test_usage(self):
        self.assertIn("Example", self.run_cli(0, "--help"))
        self.assertIn("Example", self.run_cli(2))
        self.run_cli(2, "demo/AGENTS.md")
        self.run_cli(2, "a", "--add", "b", "--add", "c")
