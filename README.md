# skill-lint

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

- **C01** pairs Always with Never and Sempre with Nunca. Only the first
  word ignores case. The remaining action must match exactly and cannot be empty.
- **D01** matches identical text after removing the list marker, trimming
  and collapsing whitespace. Case and punctuation matter.
- Each category counts candidate lines once across all bases. The estimate
  adds normalized D01 character counts, divides by four and rounds up once.
  It cannot predict model tokenization, context loading, costs or savings.

Only simple single-line `-` and `*` bullets in local UTF-8 regular files
are checked. Initial YAML and backtick or tilde fences are skipped.
An unclosed block hides the remaining lines. This is a line scanner with
no semantic analysis, translation or comparisons between bases.
It never follows document links, runs instructions or edits files.

Exit 0 means no matches for these checks or explicit help. Exit 1 means
review findings. Exit 2 means invalid arguments, unreadable input or
no recognizable rules on the base or candidate side.

Run the CLI tests with `python -B -m unittest discover -s tests -v`.
