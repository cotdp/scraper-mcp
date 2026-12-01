# December 2026 repository maintenance

- [x] Confirm the repository, GitHub identity, and fetched default tip. Keep the original checkout isolated from this work.
- [x] Triage all open pull requests and alert endpoints. Check security issues and look for overlap with existing dependency updates.
- [x] Tighten the Markdown link assertion flagged by CodeQL. Verify the test checks the rendered link and its destination without changing application behavior.
- [x] Point Biome at the schema shipped with its locked package and verify dashboard asset checks pass.
- [x] Raise the lxml minimum and lock to 6.2.1. Verify the bundled libxml2 2.14.6 and libxslt 1.1.43 on amd64 and arm64; upstream backports cover a subset of the native advisories.
- [x] Pin uv 0.13.10 in CI and image builds. Verify it consumes the same locked dependency graph and exports the same requirements and hashes.
- [x] Run the locked quality checks and verify the wheel and source distribution build. Verify the amd64 offline smoke test and record remaining image validation in the handoff.
- [x] Review all changes against the fetched default branch and stage the fixes for one maintenance pull request.
