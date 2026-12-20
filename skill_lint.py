"""Review local Markdown instructions without executing them."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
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

    def alternative(self):
        for lang, yes, no in [("en", "always", r"do not|don't|don’t"),
                              ("pt", "sempre", "não")]:
            match = re.fullmatch(f"({yes}|{no}) (.+)", self.key.casefold().rstrip(".!"))
            if match:
                return lang, match[2], match[1] == yes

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
    r"^(?:never|always|do not|don't|don’t|nunca|sempre|não|use|run|execute|publish|"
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


def load(paths, scan=False, prose=False, coverage=None, verbose=True):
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
    if scan and coverage is not None:
        coverage.update(files=len(targets), empty=len(empty), copies=len(copies),
                        prose=sum(r.prose for r in result))
    if scan and verbose:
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


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def report(base, conflicts, repeats, tokens, coverage, mode, model):
    counts = Counter(digest(r.key) for r in base)
    refs = {digest(r.key) for r, _ in repeats if REFERENCE.match(r.key)}
    return dict(version=1, mode=mode, model=digest(model) if model else None,
                coverage=coverage, rules=len(base), rule_ids=dict(sorted(counts.items())),
                conflicts=len(conflicts), conflict_ids=sorted(conflicts), repeats=len(repeats),
                repeated_tokens=tokens,
                duplicate_groups=[dict(id=k, occurrences=n,
                                       kind="reference" if k in refs else "rule")
                                  for k, n in sorted(counts.items()) if n > 1])


def number(n):
    return type(n) is int and n >= 0


def valid_id(key):
    return isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key)


def validate(old, current):
    if not isinstance(old, dict) or not old.keys() >= current.keys():
        raise ValueError
    if not number(old["version"]) or old["version"] != current["version"]:
        raise ValueError("Unsupported baseline version.")
    for field in ("mode", "model"):
        if old[field] != current[field]:
            raise ValueError(f"Incompatible baseline {field}.")
    c = old["coverage"]
    if not isinstance(c, dict) or c.keys() != current["coverage"].keys():
        raise ValueError
    if not all(number(v) for v in c.values()) or not all(
            number(old[k]) for k in ("rules", "conflicts", "repeats", "repeated_tokens")):
        raise ValueError
    sources = c["files"] - c["empty"] - c["copies"]
    ids, conflicts = old["rule_ids"], old["conflict_ids"]
    if not isinstance(ids, dict) or not isinstance(conflicts, list):
        raise ValueError
    if not all(valid_id(k) and number(n) and 0 < n <= sources for k, n in ids.items()):
        raise ValueError
    if not all(valid_id(k) for k in conflicts) or len(set(conflicts)) != len(conflicts):
        raise ValueError
    if (not 0 < sources <= old["rules"] == sum(ids.values())
            or c["prose"] > old["rules"] or (old["mode"] == "lists" and c["prose"])
            or old["conflicts"] != len(conflicts) or len(conflicts) > len(ids)*(len(ids)-1)//2
            or old["repeats"] != old["rules"] - len(ids)
            or bool(old["repeats"]) != bool(old["repeated_tokens"])):
        raise ValueError
    groups = old["duplicate_groups"]
    expected = {k: n for k, n in ids.items() if n > 1}
    if not isinstance(groups, list) or len(groups) != len(expected):
        raise ValueError
    for g in groups:
        if (not isinstance(g, dict) or g["kind"] not in ("rule", "reference")
                or not number(g["occurrences"]) or expected.pop(g["id"]) != g["occurrences"]):
            raise ValueError


def differences(path, current):
    try:
        targets = files([path], False)
        old = json.loads(targets[0].read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, IndexError, RecursionError):
        raise ValueError("Cannot read baseline. Supply a local UTF-8 JSON report.") from None
    try:
        validate(old, current)
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, ValueError) and str(error):
            raise
        raise ValueError("Invalid baseline report. Check fields and counts.") from None
    before, after = Counter(old["rule_ids"]), Counter(current["rule_ids"])
    a, b = set(old["conflict_ids"]), set(current["conflict_ids"])
    return dict(new_rules=(after-before).total(), removed_rules=(before-after).total(),
                new_conflicts=len(b-a), resolved_conflicts=len(a-b),
                repeats=current["repeats"]-old["repeats"],
                repeated_tokens=current["repeated_tokens"]-old["repeated_tokens"])


def render(data, fmt):
    if fmt == "json":
        print(json.dumps(data, sort_keys=True))
        return
    if fmt == "markdown":
        print("# skill-lint scan\n")
        print(f"Mode: {data['mode']} | Tokens: " + ("model" if data["model"] else "estimate"))
        for k, v in data["coverage"].items():
            print(f"- {k}: {v}")
        for k in ("rules", "conflicts", "repeats", "repeated_tokens"):
            print(f"- {k.replace('_', ' ')}: {data[k]}")
        if data["duplicate_groups"]:
            print("\n## Duplicate groups\n")
            for g in data["duplicate_groups"]:
                print(f"- {g['kind']} `{g['id']}` ({g['occurrences']} occurrences)")
    if "delta" in data:
        print("\n" + ("## " if fmt == "markdown" else "") + "Baseline changes\n")
        for k, v in data["delta"].items():
            value = f"{v:+d}" if v else "0"
            print(f"- {k.replace('_', ' ')}: {value}")


def compare(base, candidate, model, encoder, data=None, verbose=True):
    scan = candidate is None
    exact, directives, actions = defaultdict(list), defaultdict(list), defaultdict(list)
    literal, suspected, repeats = [], [], []

    variants, alternatives = defaultdict(list), []

    conflict_ids = set()

    def record(group, rule, matches):
        if not matches:
            return
        if not scan:
            group.append((rule, matches))
            return
        if group is not alternatives:
            group.append((rule, matches[:1]))
        if data is None and group is not alternatives:
            return
        if rule.key not in exact:
            for other in matches:
                pair = "".join(sorted((digest(rule.key), digest(other.key))))
                conflict_ids.add(digest(pair))
                if group is alternatives:
                    group.append((rule, [other]))

    def index(rule):
        if scan and (variant := rule.alternative()):
            variants[variant].append(rule)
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
        record(literal, rule, matches)
        publishing = rule.publishing()
        if publishing:
            lang, positive = publishing
            matches = actions.get((lang, not positive))
            record(suspected, rule, matches)
        if scan and (variant := rule.alternative()):
            lang, task, positive = variant
            record(alternatives, rule, variants.get((lang, task, not positive)))
        if rule.key in exact:
            repeats.append((rule, exact[rule.key][:1] if scan else exact[rule.key]))
        elif scan:
            index(rule)

    if encoder is None:
        total = (sum(len(r.key) for r, _ in repeats) + 3) // 4
    else:
        total = sum(len(encoder.encode_ordinary(r.key)) for r, _ in repeats)
    if scan and data is not None:
        data.update(report(base, conflict_ids, repeats, total, **data))
        if not verbose:
            return int(bool(conflict_ids or repeats))

    references = []
    if scan:
        references = [pair for pair in repeats if REFERENCE.match(pair[0].key)]
        duplicates = [pair for pair in repeats if not REFERENCE.match(pair[0].key)]
    else:
        duplicates = repeats
    for title, group, severity, confidence in [
            ("C01  Possible conflict", literal, "high", "high"),
            ("C02  Suspected conflict (automatic publishing)", suspected, "high", "medium"),
            ("C03  Suspected conflict (opposite instructions)", alternatives, "high", "medium"),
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

    count = len(literal) + len(suspected) + len(alternatives)
    if not count and not repeats:
        print("\nNo matches found for the patterns checked.")
    tokens = ("~" if encoder is None else "") + str(total)
    if encoder is not None:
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
        parser.add_argument("--format", choices=("text", "json", "markdown"), default="text")
        parser.add_argument("--baseline", type=Path, help="Compare with a previous JSON scan")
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
        verbose = not scan or args.format == "text"
        coverage = {}
        base = load(args.paths, scan, scan and not args.lists_only, coverage, verbose)
        candidate = None if scan else load(args.add)
    except OSError as error:
        parser.error(f"Cannot read {error.filename}. Check path and permissions.")
    except ValueError as error:
        parser.error(str(error))
    if not base or candidate == []:
        side = "scan" if scan else "base" if not base else "candidate"
        parser.error(f"No evaluable rules in {side}. Example: - Use Python 3.")
    if not scan:
        return compare(base, candidate, args.model, encoder)
    data = dict(coverage=coverage, mode="lists" if args.lists_only else "full", model=args.model)
    if verbose and not args.baseline:
        return compare(base, candidate, args.model, encoder)
    status = compare(base, candidate, args.model, encoder, data, verbose)
    if args.baseline:
        try:
            data["delta"] = differences(args.baseline, data)
        except ValueError as error:
            parser.error(str(error))
    render(data, args.format)
    return status


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
