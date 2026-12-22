# skill-tree

skill-tree generates custom lessons and exercises from your documents, for example PDF files. It organizes the concepts of a subject in a skill tree, and helps you to learn and repeat them.

The app is in development. See [TODO.md](TODO.md) for the planned functions.

## Requirements

- [Docker](https://docs.docker.com/engine/install/) with Compose
- [uv](https://docs.astral.sh/uv/)
- [Node.js](https://nodejs.org/) 24
- [pnpm](https://pnpm.io/) 12
- GNU Make

## Start

```sh
make setup
make run-all
```

`make setup` creates `.env` from `.env.example` if `.env` does not exist. It also installs the dependencies and the git hooks.

`make run-all` starts the database, applies the migrations, and starts the backend and the frontend. The servers reload when a file changes. Press Ctrl+C to stop all parts. The database keeps its data.

| Part | Address |
| --- | --- |
| Frontend | <http://localhost:9000> |
| API documentation | <http://localhost:8000/api/docs> |
| PostgreSQL | `localhost:5432` |

To open the app from a phone or a different computer, set its address in `ALLOWED_HOSTS` in `.env`, for example `ALLOWED_HOSTS=192.168.1.5`. Then start the frontend with `pnpm dev -H 0.0.0.0` in `frontend/`. The app has no login, so do this only in a network that you trust.

Change the ports in `.env`. Run `make` to see all commands.

## Ingest a document

Set the LLM and embedding variables in `.env`. The LLM must accept images. Each LLM role, for example the page reader or the writer, can use a different service. Then run:

```sh
make ingest file=book.pdf subject="Linear algebra"
```

The command shows a draft of themes and concepts. You can condense, approve or reject it. After the approval, the command writes the lessons and exercises, which can need some hours for a large document. The text and the page images go to the configured LLM service. The first run downloads the docling models (about 1.1 GB).

## Documents

- [CONTRIBUTING.md](CONTRIBUTING.md): development guidelines
- [docs/adr](docs/adr/README.md): architectural and technical decisions
- [TODO.md](TODO.md): planned functions

## License

[GPL-3.0-or-later](LICENSE)
