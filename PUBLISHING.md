# Publishing to PyPI

The `Release Please` workflow publishes built distributions to PyPI after it
creates a GitHub Release. Publishing uses PyPI Trusted Publishing (GitHub
Actions OIDC); no PyPI API token is stored in GitHub.

## One-time setup

1. In GitHub, create an environment named `pypi` for this repository.
2. In PyPI, add a trusted publisher (or a pending publisher if the project
   does not exist yet) with:
   - Owner: `mvnrhd`
   - Repository: `garmin-ssf`
   - Workflow: `release-please.yml`
   - Environment: `pypi`
3. After this change is merged, run **Actions → Release Please → Run workflow**
   on `main` and enter `v0.1.2` as the tag to publish the current release.

Future Release Please releases are built from their release tag and published
automatically by the same workflow.
