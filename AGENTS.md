# AGENTS.md

## About

To learn about this project, view the @README.md at the root of this repo.

## Responses

Always respond to the user in plain language using asd-ste100 simplified technical english.

## Git & Github

- use the `gh` cli if it is available
- run `uv run ruff format` before committing/pushing any Python changes

## Contributing

See [CONTRIBUTING.MD](./CONTRIBUTING.MD) to assist with contributing.

## History

The initial work in this repo was geared towards using AI to create a digital edition of the Leningrad Codex via a pipeline.

When that work was completed, v1.0.0 was released. The pipeline steps are no longer relevant.

There may still be references to code and pipeline logic that are no longer relevant.

## Structure

Some of the most important directories are:

- `edition/`: this contains the XML files that compose the digital edition of the Leningrad Codex
- `site/`: this contains the code for transforming the XML files and building a public facing website
- `scripts/`: one off scripts used for processing files


## Versioning

Use the `/bump-version` skill to update the versioning for the `edition/` files.

In `site/`, the version in `package.json` is not related to the main versioning

## Glossary

See [GLOSSARY.md](./GLOSSARY.md) for definitions of terms used in this project.
