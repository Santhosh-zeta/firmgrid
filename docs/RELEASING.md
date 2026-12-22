# Releasing

1. Update `__version__` in `src/firmgrid/__init__.py` and move the `Unreleased`
   section of `CHANGELOG.md` under the new version and date.
2. Merge to `main` and wait for CI to pass.
3. On GitHub, create a release with a tag `vX.Y.Z` that matches the version.

Publishing the release runs `.github/workflows/release.yml`, which builds the
package, publishes it to PyPI and moves the `v0` tag so the Action's users get
the release.

## One-time setup

- On PyPI, add a trusted publisher for the project `firmgrid`: owner
  `Santhosh-zeta`, repository `firmgrid`, workflow `release.yml`, environment
  `pypi`.
- In the repository settings, create an environment named `pypi`.
