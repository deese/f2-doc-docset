# f2-docs-docset

Builds an offline [Dash](https://kapeli.com/dash)/[Zeal](https://zealdocs.org)-compatible docset and a man page for [F2](https://github.com/ayoisaiah/f2) from the Markdown sources of [ayoisaiah/f2-docs](https://github.com/ayoisaiah/f2-docs).

A GitHub Actions workflow runs daily, checks the latest upstream revisions and publishes a release containing:

- `f2.tgz`: the `f2.docset` bundle, compressed.
- `f2.1`: a basic man page generated from the `--help` output embedded in `reference/cli-options.md`.

Release tags follow the format `f2-docs-<f2_release>-<docs_commit_7>`, for example `f2-docs-v2.2.2-abc1234`.

## Installation

Download the assets from the [Releases](../../releases) page.

Docset: extract `f2.tgz` and add `f2.docset` to Dash (Settings → Docsets → `+` → Add Local Docset) or copy it to your Zeal docsets directory.

```bash
tar xzf f2.tgz
```

Man page:

```bash
man ./f2.1                                  # view without installing
sudo install -Dm644 f2.1 /usr/local/share/man/man1/f2.1
```

## What the docset contains

Pages from the `guide/` and `reference/` directories of f2-docs, converted to standalone HTML, plus their `screenshots/` assets. Search index entries:

| Type          | Source                                                    |
|---------------|-----------------------------------------------------------|
| `Guide`       | One entry per page (first `#` heading)                    |
| `Section`     | `h2`/`h3` headings of every page except `changelog`       |
| `Environment` | `F2_*` variables from `env-variables.md`                  |
| `Option`      | Flags parsed from the help block in `cli-options.md`      |

The Info.plist version is `<f2_release>+docs.<docs_commit_7>`.

## Local build

Requirements: Python 3.10+ (standard library only) and `pandoc` on `PATH`.

```bash
git clone https://github.com/ayoisaiah/f2-docs /path/to/f2-docs

python3 scripts/build_f2_docs.py \
  --docs /path/to/f2-docs/docs \
  --out dist \
  --f2-version v2.2.2 \
  --docs-rev "$(git -C /path/to/f2-docs rev-parse HEAD)"
```

| Argument        | Required | Description                                  |
|-----------------|----------|----------------------------------------------|
| `--docs`        | yes      | The `docs/` directory of f2-docs             |
| `--out`         | yes      | Output directory (`f2.docset`, `f2.tgz`, `f2.1`) |
| `--f2-version`  | yes      | F2 release tag, used in the docset version   |
| `--docs-rev`    | yes      | f2-docs commit SHA, used in the docset version |
| `--date`        | no       | Man page date (default: today, ISO format)   |

An existing `f2.docset` in the output directory is deleted and rebuilt.

## CI workflow

`.github/workflows/f2-docs.yml` triggers:

- Daily at 05:17 UTC (`schedule`).
- On push to `main` when the build script or the workflow changes.
- Manually (`workflow_dispatch`), with an optional `force` input.

It resolves the latest f2-docs commit on `master` and the latest f2 release, and exits without building if a release with the resulting tag already exists. With `force`, the existing release and tag are deleted and recreated.

Only the `build` job has `contents: write`; the workflow needs no secrets beyond the default `GITHUB_TOKEN`.

## Limitations

- The man page is a mechanical conversion of the help text, not a hand-written one. Its quality depends on the help block format in `cli-options.md`; the build aborts if no ```` ```text ```` block is found there.
- The conversion of VitePress syntax is minimal: front matter is dropped and `:::` containers become blockquotes. Other VitePress or Vue constructs are not handled and will appear verbatim.
- The build depends on the upstream repository layout (`docs/{guide,reference}/*.md`, branch `master`). A restructure upstream will break the build or produce an incomplete docset.
- The docset is built from `master`, which may be ahead of the latest F2 release, so documented behaviour may not match the released binary.

## License

No license file is present in this repository yet. Upstream F2 and f2-docs have their own licenses, which apply to the documentation content redistributed in the releases.
