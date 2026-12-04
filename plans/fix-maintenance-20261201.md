# December 2026 repository maintenance

- [x] Confirm the repository, GitHub identity, and fetched default tip. Keep the original checkout isolated from this work.
- [x] Triage all open pull requests and alert endpoints. Check security issues and look for overlap with existing dependency updates.
- [x] Tighten the Markdown link assertion flagged by CodeQL. Verify the test checks the rendered link and its destination without changing application behavior.
- [x] Point Biome at the schema shipped with its locked package and verify dashboard asset checks pass.
- [x] Raise the lxml minimum and lock to 6.2.1. Verify the bundled libxml2 2.14.6 and libxslt 1.1.43 on amd64 and arm64; upstream backports cover a subset of the native advisories.
- [x] Pin uv 0.13.10 in CI and image builds. Verify it consumes the same locked dependency graph and exports the same requirements and hashes.
- [x] Run the locked quality checks and verify the wheel and source distribution build. Verify the amd64 offline smoke test and record remaining image validation in the handoff.
- [x] Review all changes against the fetched default branch and stage the fixes for one maintenance pull request.
- [x] Verify the image build on amd64 and emulated arm64 with uv's bytecode timeout set to 300 seconds. Both builds passed. The amd64 offline smoke passed. The arm64 scan reported one critical and 90 high findings, with no fixed versions listed for those findings.
- [?] Verify Chromium on native arm64. The offline rendering check failed under local QEMU on both the published image and the maintenance candidate.
