# skill-lint v0.2

Review a skill before loading it with your project instructions. Run this from
the repository root with Python 3.12. Only the standard library is required.

```sh
python skill_lint.py demo/AGENTS.md --add demo/SKILL.md
```

This example exits with status 1. Its output is:

```text
skill-lint    + demo/SKILL.md

C01  Possible conflict
  demo/AGENTS.md:2   Always run tests before release.
  demo/SKILL.md:5   Never run tests before release.
  Review which instruction applies.

D01  Repeated rule
  demo/AGENTS.md:3   Use Python 3.
  demo/SKILL.md:6   Use Python 3.
  Check whether both copies are needed.

1 possible conflict | 1 repeat | ~4 repeated tokens
```

## Review your files

List one or more base paths before `--add` and one candidate after it.
Each finding lists base locations first and the candidate last. Decide which
rule applies, edit manually if needed, then run the same command again.

## Scan a collection

```sh
python skill_lint.py scan demo
python skill_lint.py scan demo demo/SKILL.md
python skill_lint.py scan demo --model gpt-4
```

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

## Patterns and privacy

Use single-line UTF-8 lists with -, *, +, 1. or 1). Initial YAML and
backtick or tilde fences are skipped through their closing lines or EOF.
For compatibility, --add skips + and numbered single words ending in a
period. Scan accepts both. Simple bold, inline backticks, short leading
labels followed by a colon and space, and extra whitespace are removed
for comparison. A meaningful prefix can be mistaken for a label.
Reports show original lines. Keep terminal output private.

- C01 pairs Always/Never or Sempre/Nunca with identical remaining text.
  Only the first word ignores case.
- C02 flags a possible policy mismatch within English or Portuguese.
  For example, “Never publish without permission.” and “Publish automatically
  after completion.” require review. Automatic publishing could already
  include approval. Only a short list of publishing phrases matches.
- D01 compares normalized text with case and punctuation intact.

These checks miss paraphrases, translations, complex Markdown and context.
No instructions are executed. The CLI reads local files without editing
them, following document links, downloading tables or sending content.

## Repeated tokens

The default ~ estimate divides total normalized D01 characters by four,
rounding up once. Each repeated candidate line counts once in --add.
For tokenizer counts, install optional tiktoken and set TIKTOKEN_CACHE_DIR
to a local directory containing its verified tables. Prepare the cache
separately on a connected machine using the same environment variable
and `python -c "import tiktoken; tiktoken.encoding_for_model('gpt-4')"`.
This setup downloads public tables only. Use --model after scan or with
--add. Model mapping follows tiktoken, including its recognized prefixes.
Missing packages, unmapped names or unavailable tables produce an error
without an estimate. Each D01 string is encoded separately as ordinary
text. Counts exclude formatting, prompts and message overhead and cannot
predict billing or what an agent loads.

## Exit codes

- 0 for help or no findings in the checked patterns.
- 1 for findings requiring review.
- 2 for usage, model or read errors, no rules overall in scan, or
  no rules on either required side of --add.

Run `python -B -m unittest discover -s tests -v` with Python 3.12.
The model count integration test requires cached gpt-4 tables.
