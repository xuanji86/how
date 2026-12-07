# Contributing

- **Day-to-day changes run only `scripts/selftest.sh`.** It covers the checkers (against `tests/fixtures/run-sample/`), the run-directory hook, and all unit tests in a few seconds, without calling a model.
- If a change alters a checker's output on purpose, regenerate the expected files with `HOW_UPDATE_EXPECTED=1 python3 -m unittest discover -s tests` and review the diff before committing.
- The real-model run is the **pre-release smoke test** in `README.md`. Run it once before a release, not for routine changes.
- Scripts and hooks are Python 3.9+ standard library only. `pyrightconfig.json` makes the test imports resolve in editors.
- Keep `skills/how/references/` close to upstream (poteto/how) so upstream changes still merge; put new rules in new files where possible.
- Bump the version in both `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, and run `claude plugin validate --strict .`.
