"""Review local Markdown instructions without executing them."""

import argparse
from collections import defaultdict
import hashlib
import os
from pathlib import Path
import re
import sys
from typing import NamedTuple

EXAMPLE = "python skill_lint.py demo/AGENTS.md --add demo/SKILL.md"
OPPOSITE = {"always": "never", "never": "always",
            "sempre": "nunca", "nunca": "sempre"}
IGNORE = {".git", "node_modules", ".venv", "venv", "env", ".env", ".tox"}
ALIASES = {"agents.md", "claude.md", "gemini.md"}


def safe(value):
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in str(value))


def label(path):
    try:
        return Path(os.path.relpath(path)).as_posix()
    except ValueError:
        return path.as_posix()


class Rule(NamedTuple):
    path: str
    line: int
    text: str
    key: str
    prose: bool

    def display(self):
        print(f"  {safe(self.path)}:{self.line}   {safe(self.text)}")

    def directive(self):
        word, _, action = self.key.partition(" ")
        return word.lower(), action

    def publishing(self):
        text = self.key.casefold().rstrip(".!")
        for lang, negative, positive in [
            ("pt", r"(?:nunca|não) publi(?:que|car) sem (?:autorização|permissão|aprovação)",
             r"publi(?:que|car) automaticamente(?: após concluir| ao concluir)?"),
            ("en", r"(?:never|do not|don't) publish without (?:authorization|permission|approval)",
             r"(?:publish automatically|automatically publish)(?: after completion| upon completion| when complete| when done| after finishing| when finished| once complete| after completing)?")
        ]:
            if re.fullmatch(negative, text):
                return lang, False
            if re.fullmatch(positive, text):
                return lang, True


IMPERATIVE = re.compile(
    r"^(?:never|always|do not|don't|nunca|sempre|não|use|run|execute|publish|"
    r"automatically publish|publique|wait|aguarde|check|verify|verifique|"
    r"avoid|evite|keep|mantenha|read|leia|write|escreva|test|teste|"
    r"see|refer to|veja|consulte)\s+\S", re.I)
REFERENCE = re.compile(
    r"^(?:(?:see|refer to|veja|consulte)\s+.*(?:\.md\b|https?://|\]\(|#)|"
    r"<?https?://\S+>?$|\[.+?\]\([^)]+\)[.!]?$|[\w./-]+\.md[.]?$)", re.I)


def blocks(data, scan, prose):
    """Emit list items and whole paragraphs, including narrative for filtering later."""
    parents = []  # Content columns of open list items.
    paragraph = []
    continuation = False
    lines = data.decode("utf-8-sig").splitlines()
    yaml = bool(lines and lines[0].strip() == "---")
    fence = ""
    for number, line in enumerate(lines + [""], 1):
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
        item = re.match(r"([-*+]|\d+[.)])\s+(.+)", content)
        expanded = line.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip(" "))
        indented = indent >= 4
        if scan and content:
            while parents and indent < parents[-1]:
                parents.pop()
            base = parents[-1] if parents else 0
            if indent >= base + 4:
                item = opening = None
            elif item:
                parents.append(len(line[:line.index(content) + item.start(2)].expandtabs(4)))
                opening = re.match(r"(`{3,}|~{3,})", item[2])
        heading = re.fullmatch(r"=+|-+", content)
        if heading:
            paragraph.clear()
        if prose and content and not (opening or item or heading or indented
                                      or content.startswith(("#", ">", "|"))
                                      or "|" in content):
            if not continuation:
                if not paragraph:
                    start = number
                paragraph.append(content)
            continue
        if paragraph:
            yield start, " ".join(paragraph), True
            paragraph.clear()
        if not content:
            continuation = False
        elif opening:
            fence = opening[1]
            continuation = False
        elif item:
            continuation = True
            marker, text = item.groups()
            if not scan and (marker == "+" or
                             (marker[0].isdigit() and re.fullmatch(r"\w+\.", text))):
                continue
            yield number, text, False
        elif content.startswith(">"):
            continuation = True
        elif content.startswith("#"):
            continuation = False


def rules(path, data, scan, prose):
    for number, text, is_prose in blocks(data, scan, prose):
        plain = re.sub(r"\*\*(.+?)\*\*|__(.+?)__|`([^`]+)`",
                       lambda m: next(g for g in m.groups() if g), text)
        key = " ".join(plain.split())
        if is_prose and (key.endswith(("?", ":")) or text.startswith("`")):
            continue
        prefix, sep, rest = key.partition(": ")
        label_allowed = not is_prose or text.startswith(("**", "__")) or prefix.lower() in OPPOSITE
        if label_allowed and sep and re.fullmatch(r"[\w -]{1,48}", prefix):
            key = prefix + " " + rest if prefix.lower() in OPPOSITE else rest
        if is_prose and not IMPERATIVE.match(key):
            continue
        if key:
            yield Rule(label(path), number, text, key, is_prose)


def files(paths, scan):
    found = set()

    def visit(path, explicit):
        if path.is_symlink() or path.is_junction():
            if not scan:
                raise ValueError(f"Cannot read link {safe(path)}.")
            return
        if scan and path.is_dir():
            if path.name.lower() in IGNORE or (path / "pyvenv.cfg").exists():
                return
            for child in path.iterdir():
                visit(child, False)
        elif explicit or path.suffix.lower() in (".md", ".markdown"):
            if not path.is_file():
                raise ValueError(f"Cannot read {safe(path)}. Check the regular file path.")
            found.add(path)

    for path in paths:
        if str(path).startswith(("\\\\", "//")):
            raise ValueError(f"Cannot read network path {safe(path)}")
        if ".." in path.parts and any(p.is_symlink() or p.is_junction() for p in reversed(path.parents)):
            continue
        path = Path(os.path.abspath(path))
        if str(path).startswith(("\\\\", "//")):
            raise ValueError(f"Cannot read network path {safe(path)}")
        for parent in reversed(path.parents):
            if parent.is_symlink() or parent.is_junction() or (
                scan and (parent.name.lower() in IGNORE or (parent / "pyvenv.cfg").exists())
            ):
                if not scan:
                    raise ValueError(f"Cannot read linked path {safe(path)}.")
                break
        else:
            visit(path, True)
    return sorted(found)


def load(paths, scan=False, prose=False):
    result, copies, empty, seen = [], [], [], {}
    targets = files(paths, scan)
    for path in targets:
        data = path.read_bytes()
        if scan and path.name.lower() in ALIASES:
            key = path.parent, hashlib.sha256(data).digest()
            if key in seen:
                copies.append((path, seen[key]))
                continue
            seen[key] = path
        try:
            items = list(rules(path, data, scan, prose))
        except UnicodeError:
            raise ValueError(f"Cannot read {safe(path)}. Check UTF-8 encoding.") from None
        if scan:
            unique = {}
            for rule in items:
                unique.setdefault(rule.key, rule)
            items = list(unique.values())
        if not items:
            empty.append(path)
        result.extend(items)
    if scan:
        print("skill-lint    scan")
        print(f"{len(targets)} files | {len(result)} unique rules by source | "
              f"{len(empty)} empty | {len(copies)} copies")
        print(f"{sum(r.prose for r in result)} prose rules (included above)")
        for path in empty:
            print("  No rules:", safe(label(path)))
        for path, original in copies:
            print("  Copy:", safe(label(path)), "=", safe(label(original)))
    return result


def tokenizer(model):
    if model is None:
        return None
    try:
        import tiktoken
        import tiktoken.load
    except ImportError:
        raise ValueError("Install optional tiktoken for --model.") from None

    # Only read verified local tables. The normal loader downloads cache misses.
    def cached(url, expected_hash=None):
        directory = os.environ.get("TIKTOKEN_CACHE_DIR")
        if not directory or directory.startswith(("\\\\", "//")) or not expected_hash:
            raise ValueError
        data = (Path(directory) / hashlib.sha1(url.encode()).hexdigest()).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise ValueError
        return data

    from unittest.mock import patch
    try:
        with patch.object(tiktoken.load, "read_file_cached", cached):
            return tiktoken.encoding_for_model(model)
    except KeyError:
        raise ValueError(f"Unknown model: {safe(model)}") from None
    except (ValueError, OSError, AttributeError, ImportError):
        raise ValueError("Token tables unavailable. Check local TIKTOKEN_CACHE_DIR.") from None


def compare(base, candidate, model, encoder):
    scan = candidate is None
    exact, directives, actions = defaultdict(list), defaultdict(list), defaultdict(list)
    literal, suspected, repeats = [], [], []

    def index(rule):
        exact[rule.key].append(rule)
        word, action = rule.directive()
        if word in OPPOSITE and action:
            directives[word, action].append(rule)
        publishing = rule.publishing()
        if publishing:
            actions[publishing].append(rule)

    if not scan:
        print(f"skill-lint    + {safe(candidate[0].path)}")
        for rule in base:
            index(rule)
    for rule in base if scan else candidate:
        word, action = rule.directive()
        matches = directives.get((OPPOSITE.get(word), action))
        if matches:
            literal.append((rule, matches[:1] if scan else matches))
        publishing = rule.publishing()
        if publishing:
            lang, positive = publishing
            matches = actions.get((lang, not positive))
            if matches:
                suspected.append((rule, matches[:1] if scan else matches))
        if rule.key in exact:
            repeats.append((rule, exact[rule.key][:1] if scan else exact[rule.key]))
        if scan:
            index(rule)

    references = []
    if scan:
        references = [pair for pair in repeats if REFERENCE.match(pair[0].key)]
        duplicates = [pair for pair in repeats if not REFERENCE.match(pair[0].key)]
    else:
        duplicates = repeats
    for title, group, severity, confidence in [
            ("C01  Possible conflict", literal, "high", "high"),
            ("C02  Suspected conflict (automatic publishing)", suspected, "high", "medium"),
            ("D01  Repeated rule", duplicates, "medium", "high"),
            ("R01  Repeated reference", references, "low", "medium")]:
        for rule, sources in group:
            rating = f" [severity: {severity} | confidence: {confidence}]" if scan else ""
            print("\n" + title + rating)
            for source in sources:
                source.display()
            rule.display()
            if group is references:
                print("  Informational only. Separate readers may need this reference.")
            elif group is duplicates:
                print("  Check whether both copies are needed.")
            else:
                print("  Review which instruction applies.")

    count = len(literal) + len(suspected)
    if not count and not repeats:
        print("\nNo matches found for the patterns checked.")
    if encoder is None:
        tokens = "~" + str((sum(len(r.key) for r, _ in repeats) + 3) // 4)
    else:
        tokens = str(sum(len(encoder.encode_ordinary(r.key)) for r, _ in repeats))
        print(f"\nModel: {safe(model)} ({safe(encoder.name)})")
    print(f"\n{count} possible conflict{'s' if count != 1 else ''} | "
          f"{len(repeats)} repeat{'s' if len(repeats) != 1 else ''} | "
          f"{tokens} repeated tokens")
    return int(bool(count or repeats))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        super().error(safe(message))


def main():
    scan = sys.argv[1:2] == ["scan"]
    parser = Parser(prog="skill_lint.py" + (" scan" if scan else ""), allow_abbrev=False,
                    epilog="Example: " + EXAMPLE + " or python skill_lint.py scan demo")
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--model", help="Count repeated tokens using cached tiktoken tables")
    if scan:
        parser.add_argument("--lists-only", action="store_true", help="Skip prose paragraphs")
    else:
        parser.add_argument("--add", required=True, action="append", type=Path)
    if len(sys.argv) == 1:
        parser.print_help()
        return 2
    args = parser.parse_args(sys.argv[2 if scan else 1:])
    if not scan and len(args.add) != 1:
        parser.error("Specify --add exactly once.")
    try:
        encoder = tokenizer(args.model)
        base = load(args.paths, scan, scan and not args.lists_only)
        candidate = None if scan else load(args.add)
    except OSError as error:
        parser.error(f"Cannot read {error.filename}. Check path and permissions.")
    except ValueError as error:
        parser.error(str(error))
    if not base or candidate == []:
        side = "scan" if scan else "base" if not base else "candidate"
        parser.error(f"No evaluable rules in {side}. Example: - Use Python 3.")
    return compare(base, candidate, args.model, encoder)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
