# Contributing

Thanks for helping improve the framework.

## What fits

Contributions that **fix or improve this framework's philosophy**:

- Durable, file-based, tool-agnostic memory.
- Generic agent roles; project and stack specifics live only in a user's `PROJECT.md`.
- Separated duties (writer of code is not the editor of tests, reviewer is adversarial and independent).
- Generated files come from scripts, never by hand.
- Short always-loaded instructions, detail loaded on demand.

Good examples: bug fixes in scripts, clearer docs, better portability to other agent tools, stronger validation, a new generic optional role, a hook-script fix with tests.

## What belongs in a fork

If you want to change the philosophy (a different memory model, project- or stack-specific agents, a different workflow), please **fork** and build your own version. We would be glad to see it, but it will not be merged here.

## Ground rules

- Read [`AGENTS.md`](AGENTS.md) and follow its rules and validation commands.
- Do not add memory entries, project names, stack-specific instructions, personal data or secrets.
- Keep changes small and explain the reason in the PR description.
- Note whether you tested hook changes against synthetic input.

## License

By contributing, you agree your contribution is licensed under the Apache License 2.0 (see `LICENSE`).
