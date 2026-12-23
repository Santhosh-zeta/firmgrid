# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-24

The first public release.

### Added

- Job spec v1: board family, flash images, declarative serial steps, fail patterns.
- Coordinator API with project and node tokens, artifact storage with SHA-256,
  job queue, leases with one retry, cancellation and a public network summary.
- Node agent: heartbeat, lease, checksum-verified downloads, esptool flashing,
  serial step engine, clean shutdown.
- `firmgrid` CLI for projects, nodes and coordinator admins.
- GitHub Action wrapping `firmgrid job run`.
- Documentation: architecture, job spec, running a node, security model, roadmap.
- Simulated board mode: `firmgrid node run --simulate` and `scripts/demo.sh`
  run the whole loop with no hardware (#4).
- Public status page at `/`: nodes and boards online, queue, recent results (#5).
- A limit on queued or running jobs per project, 20 by default (#7).
- USB power cycling with uhubctl before each job and after errors (#6).
- Optional container sandbox for esptool: no network, read-only, one device (#8).
- Release workflow: PyPI trusted publishing and a moving `v0` tag for the Action (#17).
- Contributor guides: starter tasks, support page, full code of conduct, a docs
  issue form, code owners, citation file and CodeQL scanning.

[Unreleased]: https://github.com/Santhosh-zeta/firmgrid/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Santhosh-zeta/firmgrid/releases/tag/v0.1.0
