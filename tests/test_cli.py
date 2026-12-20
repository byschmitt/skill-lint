import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "skill_lint.py"


class CliTests(unittest.TestCase):
    def run_cli(self, status, *args):
        result = subprocess.run(
            [sys.executable, "-B", SCRIPT, *args], cwd=ROOT,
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

    def scan_json(self, status, *args):
        return json.loads(self.run_cli(status, "scan", self.folder, "--format", "json", *args))

    def test_private_reports(self):
        for name in ("secretA.md", "secretB.md", "secretC.md"):
            self.file(name, "- Use secret123.\n- See secret.md.\n- Use secret123.")
        data = self.scan_json(1)
        self.assertEqual((6, 4), (data["rules"], data["repeats"]))
        self.assertEqual([("reference", 3), ("rule", 3)], sorted(
            (g["kind"], g["occurrences"]) for g in data["duplicate_groups"]))
        for fmt in ("json", "markdown"):
            args = ("scan", self.folder, "--format", fmt)
            out = self.run_cli(1, *args)
            self.assertEqual(out, self.run_cli(1, *args))
            for private in ("secret", self.folder.name, "Use ", "See "):
                self.assertNotIn(private, out)
            for group in data["duplicate_groups"]:
                self.assertIn(group["id"], out)

    def test_opposite_actions(self):
        a = self.file("a.md", "Always run tests.\n\nSempre execute testes.")
        b = self.file("b.md", "Do not publish tests.\n\nNão execute scripts.")
        self.assertEqual(0, self.scan_json(0)["conflicts"])
        b.write_text("Do not run tests.\n\nNão execute testes.", encoding="utf-8")
        self.assertEqual(2, self.scan_json(1)["conflicts"])
        self.assertEqual(2, self.run_cli(1, "scan", a, b).count("C03"))

    def test_baseline_changes(self):
        a = self.file("a.md", "- Always run tests.\n- Never run tests.\n- Keep")
        self.file("b.md", "- Keep")
        old = self.scan_json(1)
        path = self.file("old.json", json.dumps(old))
        args = ("--baseline", path)
        a.rename(self.folder / "z.md")
        self.assertEqual({0}, set(self.scan_json(1, *args)["delta"].values()))
        self.file("z.md", "\n- Sempre execute testes.\n- Não execute testes.")
        delta = self.scan_json(1, *args)["delta"]
        self.assertEqual(dict(new_rules=2, removed_rules=3, new_conflicts=1,
                              resolved_conflicts=1, repeats=-1, repeated_tokens=-1), delta)
        for fmt in ("text", "markdown"):
            out = self.run_cli(1, "scan", self.folder, *args, "--format", fmt)
            self.assertIn("resolved conflicts: +1", out)
            self.assertIn("repeated tokens: -1", out)

    def test_bad_baseline(self):
        self.file("a.md", "- Use Python.")
        data = self.scan_json(0)
        for change in (None, {"version": True}, {"mode": "lists"}, {"model": "x"},
                       {"rules": 2}, {"conflict_ids": [None]}, {"coverage": []},
                       {"repeated_tokens": 1}, {"version": 99}):
            path = self.file("old.json", "{" if change is None else json.dumps(data | change))
            result = subprocess.run([sys.executable, "-B", SCRIPT, "scan",
                                     self.folder, "--format", "json", "--baseline", path],
                                    capture_output=True, encoding="utf-8", timeout=10)
            self.assertEqual((2, ""), (result.returncode, result.stdout))
            self.assertIn("baseline", result.stderr.lower())
            self.assertNotIn("Traceback", result.stderr)

    def test_skill_layout(self):
        manifest = ROOT / "SKILL.md"
        self.assertEqual([manifest], list(ROOT.rglob("SKILL.md")))
        start, header, body = manifest.read_text(encoding="utf-8").split("---", 2)
        self.assertEqual("", start)
        self.assertIn("name: skill-lint", header.splitlines())
        self.assertIn("license: MIT", header.splitlines())
        self.assertRegex(header, r"description: \S")
        self.assertIn(SCRIPT.relative_to(ROOT).as_posix(), body)
        self.assertFalse((ROOT / "examples/candidate.md").read_text().startswith("---"))

    def test_isolated_install_from_another_directory(self):
        installed = self.folder / "agent skills" / "skill-lint" / "scripts"
        installed.mkdir(parents=True)
        script = installed / SCRIPT.name
        script.write_bytes(SCRIPT.read_bytes())
        base = self.file("project rules.md", "- Always test.")
        candidate = self.file("new skill.md", "- Never test.")
        for args, status in [([base, "--add", candidate], 1), (["scan", base], 0)]:
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-S", script, *args],
                cwd=self.folder, capture_output=True, encoding="utf-8", timeout=10)
            self.assertEqual(status, result.returncode, result.stderr)
            self.assertEqual(bool(status), "C01" in result.stdout)
        self.assertEqual([script], list(installed.iterdir()))

    def test_demo_matches_readme(self):
        output = self.run_cli(1, "examples/project.md", "--add", "examples/candidate.md")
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
        self.run_cli(2, "examples/project.md")
        self.run_cli(2, "a", "--add", "b", "--add", "c")

    def test_ponytail_numbered(self):
        a = self.file("Ponytail.md", "---\n- Skip\n---\n1. **Simplicity:** Use `Python`.\n"
                      "2) **Never** add dependencies.\n~~~\n+ Skip\n~~~")
        b = self.file("other.md", "* Use Python.\n- Always add dependencies.\n- Skip")
        for args in [(a, "--add", b), ("scan", self.folder)]:
            out = self.run_cli(1, *args)
            self.assertIn("Ponytail.md:4", out)
            self.assertIn("Ponytail.md:5", out)
            self.assertIn("other.md:2", out)
            self.assertIn("1 possible conflict | 1 repeat", out)
            self.assertNotIn("Skip", out)

    def test_coverage_and_copies(self):
        for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
            self.file(name, "+ Test.\n- Test.")
        for name in (".git", "node_modules", ".venv", "custom"):
            (self.folder / name).mkdir()
            self.file(name + "/bad.md", "- Never test")
        self.file("custom/pyvenv.cfg", "")
        (self.folder / "sub").mkdir()
        b = self.file("sub/AGENTS.md", "+ Test.\n- Test.")
        c = self.file("explicit.txt", "1. Test.")
        self.file("sub/empty.MD", "")
        out = self.run_cli(1, "scan", self.folder, b, c)
        self.assertEqual(out, self.run_cli(1, "scan", c, b, self.folder))
        self.assertIn("6 files | 3 unique rules by source | 1 empty | 2 copies", out)
        self.assertIn("2 repeats", out)
        self.assertIn("explicit.txt:1", out)
        self.assertIn("CLAUDE.md =", out)
        self.assertIn("GEMINI.md =", out)

    def test_internal(self):
        a = self.file("a.md", "1) Nunca publique sem autorização.\n"
                      "+ Publique automaticamente após concluir.\n"
                      "- Never publish without permission.\n"
                      "- Publish automatically after completion.\n"
                      "- Sempre testar\n- Nunca testar")
        out = self.run_cli(1, "scan", a)
        self.assertEqual(2, out.count("C02"))
        self.assertEqual(1, out.count("C01"))
        for line in range(1, 7):
            self.assertIn(f"a.md:{line}", out)

    def test_publishing_limits(self):
        a = self.file("a.md", "- Nunca publique sem autorização.\n"
                      "- Never publish without authorization.")
        b = self.file("b.md", "- Publique automaticamente após autorização.\n"
                      "- Teste automaticamente após concluir.\n"
                      "- Publish automatically after approval.\n- Run automatically.")
        self.run_cli(0, "scan", a, b)
        self.run_cli(0, a, "--add", b)
        c = self.file("c.md", "- Automatically publish when done.")
        self.assertIn("C02", self.run_cli(1, a, "--add", c))

    def test_incomplete(self):
        self.file("blank.md", "# Title")
        self.assertIn("No evaluable", self.run_cli(2, "scan", self.folder))
        self.file("good.md", "+ Keep")
        (self.folder / "bad.md").write_bytes(b"\xff")
        out = self.run_cli(2, "scan", self.folder)
        self.assertIn("bad.md", out)
        self.assertNotIn("No matches", out)

    def test_links(self):
        real = self.file("real.txt", "- Hidden")
        self.file("visible.md", "- Visible")
        link = self.folder / "alias.md"
        try:
            link.symlink_to(real)
        except OSError:
            self.skipTest("Symlink creation unavailable")
        self.assertIn("1 files", self.run_cli(0, "scan", self.folder, link))

    def test_model_missing(self):
        result = subprocess.run([sys.executable, "-B", "-S", SCRIPT,
                                 "scan", "examples", "--model", "gpt-4"],
                                cwd=ROOT, capture_output=True, encoding="utf-8")
        self.assertEqual(2, result.returncode)
        self.assertIn("Install optional tiktoken", result.stderr)
        self.assertNotIn("~", result.stdout)

    def test_model_validation(self):
        import importlib.util
        if not importlib.util.find_spec("tiktoken"):
            self.skipTest("Requires tiktoken")
        out = self.run_cli(2, "scan", "examples", "--model", "unknown-synthetic")
        self.assertIn("Unknown model", out)
        self.assertNotIn("repeated tokens", out)

    def test_model_cache_errors(self):
        import importlib.util
        import os
        from unittest.mock import patch
        if not importlib.util.find_spec("tiktoken"):
            self.skipTest("Requires tiktoken")
        cache = self.folder / "cache"
        cache.mkdir()
        with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": str(cache)}):
            for state in ("empty", "corrupt"):
                with self.subTest(cache=state):
                    if state == "corrupt":
                        (cache / "9b5ad71b2ce5302211f9c61530b329a4922fc6a4").write_bytes(b"invalid")
                    out = self.run_cli(2, "scan", "examples", "--model", "gpt-4")
                    self.assertIn("Token tables unavailable", out)
                    self.assertNotIn("repeated tokens", out)

    def test_model_count(self):
        import os
        import importlib.util
        if not importlib.util.find_spec("tiktoken") or not os.getenv("TIKTOKEN_CACHE_DIR"):
            self.skipTest("Requires tiktoken and cached gpt-4 tables")
        a = self.file("a.md", "- hello")
        b = self.file("b.md", "- hello")
        out = self.run_cli(1, "scan", a, b, "--model", "gpt-4")
        self.assertIn("Model: gpt-4 (cl100k_base)", out.splitlines())
        self.assertTrue(out.strip().endswith("| 1 repeated tokens"), out)
        self.assertNotIn("~", out)

    def test_wrapped_paragraphs_and_list_mode(self):
        en = "Do not use timeouts or sleeps to synchronize tests. Wait for explicit signals."
        pt = "Não use esperas fixas para sincronizar testes. Aguarde sinais explícitos."
        a = self.file("a.md", "# Rules\n" + en.replace(". Wait", ".\nWait")
                      + "\n\n" + pt.replace(". Aguarde", ".\nAguarde"))
        b = self.file("b.md", f"- {en}\n+ {pt}")
        out = self.run_cli(1, "scan", a, b)
        self.assertIn("2 prose rules", out)
        self.assertIn("a.md:2   " + en, out)
        self.assertIn("a.md:5   " + pt, out)
        self.assertEqual(out.count("severity: medium | confidence: high"), 2)
        self.assertIn("2 repeats", out)
        self.assertIn("0 prose rules", self.run_cli(0, "scan", "--lists-only", a, b))
        self.run_cli(2, "scan", a, "--lists-only")
        self.run_cli(2, a, "--add", b)

    def test_nested_lists_in_both_modes(self):
        path = self.file("family.md", """1. Primeiro
   - Filho
     - Neto
       - Bisneto
     - Outro neto
2. Segundo

    - Filho após linha em branco
""")
        for flags in ([], ["--lists-only"]):
            with self.subTest(flags=flags):
                out = self.run_cli(0, "scan", path, *flags)
                self.assertIn("7 unique rules", out)
                self.assertIn("0 prose rules", out)

    def test_nested_fences_and_isolated_code(self):
        path = self.file("code.md", """- Parent
    + Child
      ~~~
      - Hidden
Run hidden.
      ~~~
    - ```text
      * Hidden again
      ```
    + Sibling

# Outside

    - Code
    Never count this.
    ```
- Last
""")
        for flags in ([], ["--lists-only"]):
            with self.subTest(flags=flags):
                out = self.run_cli(0, "scan", path, *flags)
                self.assertIn("4 unique rules", out)
                self.assertIn("0 prose rules", out)

    def test_prose_exclusions(self):
        a = self.file("a.md", """---
Always skip YAML.
---
# Run heading
Use heading
===========

A story about work.
Run inside the story.

Example: Run the example.

~~~
Execute fenced code.
~~~

    Never count code.
    - Run code.

> Use quoted text.
Never count a lazy quote.

Run header | Notes
--- | ---
Use row | Notes

- Keep this.
  Run continuation.
Always ignore lazy continuation.

Execute checks.

Use Python.

Run tests.
""")
        out = self.run_cli(0, "scan", a)
        self.assertIn("4 unique rules", out)
        self.assertIn("3 prose rules", out)

    def test_prose_confidence(self):
        a = self.file("a.md", "Always run tests.\n\nNunca publique sem autorização.")
        b = self.file("b.md", "- Never run tests.\n- Publique automaticamente após concluir.")
        out = self.run_cli(1, "scan", a, b)
        self.assertIn("C01  Possible conflict [severity: high | confidence: high]", out)
        self.assertIn("C02  Suspected conflict (automatic publishing) "
                      "[severity: high | confidence: medium]", out)
        self.assertIn("2 possible conflicts", out)

    def test_informational_references(self):
        data = "- [Guide](guide.md)\n- https://example.org\n- See AGENTS.md.\n- Consulte regras.md."
        a = self.file("a.md", data)
        b = self.file("b.md", data)
        out = self.run_cli(1, "scan", a, b)
        self.assertEqual(out.count("R01  Repeated reference [severity: low | confidence: medium]"), 4)
        self.assertNotIn("D01", out)
        self.assertIn("4 repeats", out)
        self.assertIn("a.md:3", out)
        self.assertIn("b.md:3", out)
