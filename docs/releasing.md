# Releasing Indexa

Releases are built and published by [`.github/workflows/release.yml`](../.github/workflows/release.yml) when a version tag is pushed.

**Publishing is public.** A package on PyPI can be downloaded by anyone, and its source package contains all of Indexa's source code, even while the GitHub repository is private. Decide that before the first release.

## What the workflow does

1. Builds the browser interface (`apps/web`, `npm run build`) into `src/indexa/ui/static`. That folder is generated and git-ignored, so a package built without this step would install without an interface.
2. Builds the wheel and source package, runs `twine check --strict`, and runs [`scripts/check_dist.py`](../scripts/check_dist.py), which fails if the interface, `pricing.json`, the report schema or the prompt packs are missing, or if local data files (`.env`, `indexa.toml`, run data) got in.
3. Checks the tag matches the version built.
4. Installs the wheel into a fresh environment and runs the whole test suite against it, then starts the installed app and loads its pages.
5. Publishes to PyPI, for tags only.

Run it by hand (Actions → Release → Run workflow) to do steps 1–4 without publishing.

## One-time setup

PyPI's trusted publishing lets the workflow publish without an API token stored in GitHub.

1. Sign in to [pypi.org](https://pypi.org) (create an account with two-factor authentication if needed).
2. Under **Your account → Publishing**, add a *pending publisher* for project `indexa`: owner `AhzamMehdi`, repository `indexa`, workflow `release.yml`, environment `pypi`. The project is created by the first upload. (On 2026-12-28 no PyPI project was called `indexa`; PyPI confirms a name only at the first upload.)
3. In the GitHub repository, **Settings → Environments → New environment** named `pypi`. Adding yourself as a required reviewer makes every publish wait for your approval.
4. Pushing changes to `.github/workflows/` needs a credential with the `workflow` scope. If a push is refused, run `gh auth refresh -h github.com -s workflow`.

## Each release

1. Set the version in `src/indexa/__init__.py` (`__version__`); `pyproject.toml` reads it from there.
2. Commit, then tag and push:

   ```bash
   git tag v0.1.0
   git push origin v0.1.0
   ```

3. Watch the Release workflow; approve the `pypi` environment if you required a reviewer.
4. Check it installs: `pipx install indexa` (or `pip install indexa`), then `indexa`.

## Building locally

```bash
cd apps/web && npm ci && npm run build && cd ../..
python -m pip install build
python -m build
python scripts/check_dist.py dist
```
