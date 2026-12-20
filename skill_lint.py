"""Compare a candidate's list items with local project instructions."""

import argparse
import os
from pathlib import Path
import re
import sys
from collections import defaultdict
from typing import NamedTuple


EXAMPLE = "python skill_lint.py demo/AGENTS.md --add demo/SKILL.md"
OPPOSITE = {"always": "never", "never": "always",
            "sempre": "nunca", "nunca": "sempre"}


def safe(value):
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in str(value))


class Rule(NamedTuple):
    path: str
    line: int
    text: str

    def display(self):
        print(f"  {safe(self.path)}:{self.line}   {safe(self.text)}")

    def directive(self):
        word, _, action = self.text.partition(" ")
        return word.lower(), action


def rules(path):
    try:
        if str(path).startswith(("\\\\", "//")) or not path.is_file() or path.is_symlink():
            raise ValueError
        lines = path.read_text(encoding="utf-8-sig").split("\n")
    except (OSError, ValueError):
        raise ValueError(f"Cannot read {safe(path)}. Check the path, permissions "
                         "and UTF-8 encoding of a regular local file.") from None

    try:
        label = Path(os.path.relpath(path)).as_posix()
    except ValueError:  # Different Windows drive
        label = path.as_posix()

    yaml = lines[0].strip() == "---"
    fence = ""
    for number, line in enumerate(lines, 1):
        content = line.strip()
        if yaml:
            if number > 1 and content in ("---", "..."):
                yaml = False
            continue
        if fence:
            if content.startswith(fence) and not content.strip(fence[0]):
                fence = ""
            continue
        opening = re.match(r"(`{3,}|~{3,})", content)
        if opening:
            fence = opening[1]
        elif re.match(r"[-*]\s", content):
            yield Rule(label, number, " ".join(content[1:].split()))


def compare(base, candidate):
    exact = defaultdict(list)
    directives = defaultdict(list)
    for rule in base:
        exact[rule.text].append(rule)
        word, action = rule.directive()
        if word in OPPOSITE and action:
            directives[word, action].append(rule)

    conflicts, repeats = [], []
    for rule in candidate:
        word, action = rule.directive()
        matches = directives.get((OPPOSITE.get(word), action))
        if matches:
            conflicts.append((rule, matches))
        if rule.text in exact:
            repeats.append((rule, exact[rule.text]))

    print(f"skill-lint    + {safe(candidate[0].path)}")
    for title, group in [("C01  Possible conflict", conflicts),
                         ("D01  Repeated rule", repeats)]:
        for rule, sources in group:
            print("\n" + title)
            for source in sources:
                source.display()
            rule.display()
            if group is conflicts:
                print("  Review which instruction applies.")
            else:
                print("  Check whether both copies are needed.")

    if not conflicts and not repeats:
        print("\nNo matches found for the patterns checked.")
    tokens = (sum(len(rule.text) for rule, _ in repeats) + 3) // 4
    print(f"\n{len(conflicts)} possible conflict{'s' if len(conflicts) != 1 else ''} | "
          f"{len(repeats)} repeat{'s' if len(repeats) != 1 else ''} | "
          f"~{tokens} repeated tokens")
    return int(bool(conflicts or repeats))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        super().error(safe(message))


def main():
    parser = Parser(prog="skill_lint.py", allow_abbrev=False,
                                     epilog="Example: " + EXAMPLE)
    parser.add_argument("base", nargs="+", type=Path, help="Base Markdown files")
    parser.add_argument("--add", required=True, action="append", type=Path,
                        metavar="FILE", help="Candidate Markdown file")
    if len(sys.argv) == 1:
        parser.print_help()
        return 2
    args = parser.parse_args()
    if len(args.add) != 1:
        parser.error("Specify --add exactly once.")
    try:
        base = [rule for path in dict.fromkeys(args.base) for rule in rules(path)]
        candidate = list(rules(args.add[0]))
    except ValueError as error:
        parser.error(str(error))
    if not base or not candidate:
        side = "base" if not base else "candidate"
        parser.error(f"No evaluable rules in {side}. Example: - Use Python 3.")
    return compare(base, candidate)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
