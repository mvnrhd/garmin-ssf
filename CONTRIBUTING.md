# Contributing

## Pull request titles

Use the Conventional Commits format for pull request titles:

```text
<type>(optional-scope): <short summary>
```

Examples:

- `feat(cli): add week selection`
- `fix: handle empty training plans`
- `docs: clarify installation`
- `feat!: change the configuration format`

Use `feat` for user-facing functionality and `fix` for bug fixes. Add
`BREAKING CHANGE: <description>` in the commit body, or use `!` after the
type/scope, when a change is incompatible. These titles determine the
eventual release notes. Use squash merging with
the PR title as the squash commit message so the commit history consumed by
Release Please follows the same convention.

## Releases

Releases are managed by Release Please. Conventional commits merged into
`main` are collected in a release pull request, which updates the package
version and `CHANGELOG.md`. Merging that release pull request creates the
version tag and GitHub Release.
