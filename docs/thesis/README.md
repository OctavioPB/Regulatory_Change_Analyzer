# Thesis

An academic-style review of the system, in the OPB Reference Series format (24 Letter pages). Edition 2
covers the repository as of 2026-12-26: PRs up to #18, plus the demo database and the navigation
prototypes in review. Edition 1 (2026-12-22, after PR #13) is in the git history.

| Language | PDF | Source |
|---|---|---|
| English | [Thesis.pdf](Thesis.pdf) | [Thesis.html](Thesis.html) |
| Español | [Thesis-esp.pdf](Thesis-esp.pdf) | [Thesis-esp.html](Thesis-esp.html) |

The two versions have the same structure: an abstract, 19 chapters and references. Edition 2 adds
chapter 12 (triage, remediation and obligations, ADR-001–003), chapter 13 (the public radar and metric
impact, ADR-004–011) and a navigation audit in chapter 14. Every figure comes from the repository: the
eval runs in [evals/runs/](../../evals/runs/), the tests and CI, and the decision logs. The
question-answering and drafting cases are synthetic; the change-detection cases are real SEC and DOF
amendments; the triage, deadline and metric-impact labels are the developer's, not a lawyer's.

## Rebuilding the PDFs

The HTML files are self-contained apart from web fonts, the screenshots in [../img/](../img/) (the
current UI in [../img/thesis/](../img/thesis/), taken on 2026-12-26 from the demo database of
[../DEMO.md](../DEMO.md)) and the chart in [../metric-impact/](../metric-impact/). Print
them from any Chromium browser (paper size Letter, margins none, background graphics on), or from the
command line:

```bash
msedge --headless --no-pdf-header-footer --print-to-pdf=Thesis.pdf Thesis.html
msedge --headless --no-pdf-header-footer --print-to-pdf=Thesis-esp.pdf Thesis-esp.html
```

A script at the end of each HTML file fills in the page numbers and the index. To check that no page
overflows, open a file with `?check` appended to its URL: the script adds a line `OVERFLOW[...]` at the
end of the document that lists any page whose content runs into the footer.
