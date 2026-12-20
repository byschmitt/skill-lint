# skill-lint v0.4.1

Will a new skill contradict your project rules? Compare local Markdown
files and see the two lines behind each warning. Scan a collection to
find repeated instructions or check what changed since your last review.

Works offline with Python 3.12 and the standard library. Supports English
and Portuguese. No API key required.

## Install as an agent skill

With Node.js and npx available, run

```sh
npx skills add byschmitt/skill-lint
```

For a manual project install, copy the following files from this repository
into the directory for your agent. Preserve the folder structure.

- Codex uses `.agents/skills/skill-lint/`
- Claude Code uses `.claude/skills/skill-lint/`

```text
skill-lint/
  SKILL.md
  LICENSE
  scripts/
    skill_lint.py
```

Example request to your agent

> Use skill-lint to compare AGENTS.md with proposed/SKILL.md. Show the
> possible conflicts first and leave both files unchanged.

## Try the CLI

From the repository root, run the bundled example directly with Python.
No agent installation is required.

```sh
python -I -B scripts/skill_lint.py examples/project.md --add examples/candidate.md
```

Exit code 1 is expected. Both files mention Python and disagree on testing.

```text
skill-lint    + examples/candidate.md

C01  Possible conflict
  examples/project.md:2   Always run tests before release.
  examples/candidate.md:2   Never run tests before release.
  Review which instruction applies.

D01  Repeated rule
  examples/project.md:3   Use Python 3.
  examples/candidate.md:3   Use Python 3.
  Check whether both copies are needed.

1 possible conflict | 1 repeat | ~4 repeated tokens
```

## Review your files

Run from your project directory with the path to the installed script.
For example, with the manual Codex layout, run

```sh
python -I -B ".agents/skills/skill-lint/scripts/skill_lint.py" "AGENTS.md" --add "proposed/SKILL.md"
```

List one or more base paths before `--add` and one candidate after it.
Each finding lists base locations first and the candidate last. Decide which
rule applies, edit manually if needed, then run the same command again.

## Scan a collection

```sh
python -I -B scripts/skill_lint.py scan examples
python -I -B scripts/skill_lint.py scan examples examples/candidate.md
python -I -B scripts/skill_lint.py scan examples --lists-only
python -I -B scripts/skill_lint.py scan examples --model gpt-4
```

The last command requires the optional tokenizer setup below.
The first two commands produce the same report. Both start with
`2 files | 4 unique rules by source | 0 empty | 0 copies`.
Explicit local files can have any extension. Directories include .md and
.markdown recursively in sorted path order. Overlapping paths count once.
Skip symlinks, junctions, .git, node_modules, .tox, env, .env, venv,
.venv and directories containing pyvenv.cfg. Use local disks only.

Scan counts byte-identical AGENTS.md, CLAUDE.md and GEMINI.md files in
one directory as one source and lists the other paths as copies. Empty
means a retained source has no recognized rules. Within each source only
the first occurrence of each normalized rule counts. Each later source
repeating it points to the first. Conflicts can occur inside one file too.
A report describes the selected files only. Copies imply no actual savings.

### Reading paragraphs

By default, scan also recognizes paragraphs starting with common English or
Portuguese directives such as Never, Always, Do not, Nunca, Sempre, Não,
Use, Run or Execute. For example, these two lines form one rule at line 1.

```text
Do not use timeouts or sleeps to synchronize tests.
Wait for explicit signals.
```

Separate paragraphs with a blank line. Simple wraps become spaces. The
prose count is part of the unique total, based on the first occurrence
per source. Use `scan --lists-only` for a v0.2-style comparison. The
`--add` command still reads lists only.

Both scan modes track the content column of each parent list item across
blank lines. A child marker or fence can start up to three spaces past
that column. Dedenting out of the list closes its context. With no parent,
four leading spaces indicate code. Use a separate heading to clearly end
a list before an indented code example.

Scan skips headings, quotes, pipe tables and unmarked list continuations.
This is a heuristic. Unusual spacing, shell pipelines, uncommon verbs
and directives buried in narrative can be missed. Narrative beginning
with a recognized verb can look like an instruction.

### Scan priorities

Severity indicates review order. Confidence describes the text pattern.
Neither tells you whether files load together or whether to remove a rule.

- C01 has high severity and high confidence for literal opposition.
- C02 has high severity and medium confidence because approval is uncertain.
- D01 has medium severity and high confidence for identical normalized rules.
- R01 has low severity and medium confidence for a repeated standalone
  Markdown link, HTTP(S) URL, Markdown path or short pointer such as
  “See AGENTS.md.” or “Consulte regras.md.” Different instructions
  containing the same link are not grouped. Keep useful pointers.

## Compare revisions locally

Run these commands from the repository root in a UTF-8 shell. Keep reports
outside the scanned directory, especially Markdown reports. The shell
creates the files. A scan of `examples` returns 1 because it has findings.

```sh
python -I -B scripts/skill_lint.py scan examples --format json > baseline.json
python -I -B scripts/skill_lint.py scan examples --baseline baseline.json
python -I -B scripts/skill_lint.py scan examples --baseline baseline.json --format json
python -I -B scripts/skill_lint.py scan examples --baseline baseline.json --format markdown
```

With unchanged inputs all six changes are zero. Exit status describes
current findings, even when nothing changed. JSON schema version 1 includes
coverage, normalized rule IDs with source counts, unique conflict pair IDs,
repeat and repeated token totals and one group per repeated key (rule or
reference). Three sources give three occurrences and two repeats.
Text keeps the original first-match locations for C01 and C02, so its
alert count may differ from the distinct pairs in compact reports.

A baseline must be a local UTF-8 JSON scan with the same schema version,
reading mode (including `--lists-only`) and model choice. Compare the same
scope yourself. Moving rules or changing line numbers leaves IDs intact.
The delta counts added and removed occurrences separately, new and resolved
pairs separately, then signed changes in repeats and repeated tokens.
Only basic consistency is checked. A baseline is not authenticated.

JSON and Markdown omit wording, paths, filenames and raw model names.
IDs use unsalted SHA-256 of normalized UTF-8 keys or sorted pairs of rule
hashes. Someone can guess common rules and compare hashes or link reports.
Review before sharing. Keep stderr and detailed text private.

## Patterns and privacy

Use single-line UTF-8 lists with -, *, +, 1. or 1). Initial YAML and
backtick or tilde fences are skipped through their closing lines or EOF.
For compatibility, --add skips + and numbered single words ending in a
period. Scan accepts both. Simple bold, inline backticks, short leading
labels followed by a colon and space, and extra whitespace are removed
for comparison. A meaningful prefix can be mistaken for a label.
Default text reports show original wording with wrapped prose joined. Keep terminal output private.

- C01 pairs Always/Never or Sempre/Nunca with identical remaining text.
  Only the first word ignores case.
- C02 flags a possible policy mismatch within English or Portuguese.
  For example, “Never publish without permission.” and “Publish automatically
  after completion.” require review. Automatic publishing could already
  include approval. Only a short list of publishing phrases matches.
- C03 (scan only, high severity, medium confidence) matches “Always run
  tests.” against “Do not run tests.” or “Sempre execute testes.” against
  “Não execute testes.” The action must match within a language ignoring
  case and final periods or exclamation marks. Contractions also match.
  Case-sensitive names can give false positives.
- D01 compares normalized text with case and punctuation intact.

These checks miss paraphrases, translations, complex Markdown and context.
No instructions are executed. The CLI reads local files without editing
them, following document links, downloading tables or sending content.

## Repeated tokens

The default ~ estimate divides total normalized repeat characters (D01 and R01) by four,
rounding up once. Each repeated candidate line counts once in --add.
For tokenizer counts, install optional tiktoken in a virtual environment (isolated Python ignores user site packages) and set TIKTOKEN_CACHE_DIR
to a local directory containing its verified tables. Prepare the cache
separately on a connected machine using the same environment variable
and `python -c "import tiktoken; tiktoken.encoding_for_model('gpt-4')"`.
This setup downloads public tables only. Use --model after scan or with
--add. Model mapping follows tiktoken, including its recognized prefixes.
Missing packages, unmapped names or unavailable tables produce an error
without an estimate. Each repeated string is encoded separately as ordinary
text. Counts exclude formatting, prompts and message overhead and cannot
predict billing or what an agent loads.

## Exit codes

- 0 for help or no findings in the checked patterns.
- 1 for any finding, even informational references alone.
- 2 for usage, baseline, model or read errors, no rules overall in scan, or
  no rules on either required side of --add.

## Tests

Run `python -B -m unittest discover -s tests -v` with Python 3.12.
The model count integration test requires cached gpt-4 tables.

## Test in GitHub Actions

Example only. The optional tokenizer tests can skip without local tables.

```yaml
name: tests
on: [push, pull_request]
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: python -B -m unittest discover -s tests -v
```

[MIT License](LICENSE)
