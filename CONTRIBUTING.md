# Contributing to PRAYOGA

Bug reports, questions and pull requests are welcome on
[GitHub](https://github.com/prayoga-qp/prayoga/issues). Security problems: please do not open an issue - see
[SECURITY.md](SECURITY.md).

## Reporting a problem

Please include the version (the About text of the web app, or `python -c "import prayoga_core; print(prayoga_core.__version__)"`),
what you did (the recipe, or the steps in the web app), what you expected and what happened (the job's log or the
full error), and, if you can share them, the input files.

## Pull requests

* Add or update tests for every change of behaviour (`tests/`, `server/tests/`, the web app's `*.test.tsx`); the
  suites must pass.
* Every new source file starts with the `SPDX-License-Identifier: AGPL-3.0-or-later` line and the copyright line
  (`tools/licensing/headers.py`).
* Keep recipe formats and file formats backwards compatible, or document the change in `docs/RELEASE_NOTES.md`.
* Do not add data you may not redistribute, and no personal data (e-mail addresses included) in examples or tests.

## Licence of contributions (Contributor Licence Agreement)

PRAYOGA is distributed under the GNU Affero General Public License v3.0 or later. The Indian Institute of Technology
Bombay, which holds its copyright, may also offer it under other licences. To keep that possible, contributions are
accepted under a Contributor Licence Agreement: before a pull request is merged you will be asked to confirm that

1. you wrote the contribution, or otherwise have the right to submit it under these terms; and
2. you grant the Indian Institute of Technology Bombay a perpetual, worldwide, non-exclusive, royalty-free,
   irrevocable licence to use, modify and distribute your contribution under the AGPL-3.0-or-later and to relicense
   it under other licences, open source or commercial.

You keep the copyright of your contribution and may use it in any other way you like. Questions:
support@prayoga-qp.in.
