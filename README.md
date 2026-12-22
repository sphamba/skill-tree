# skill-tree

skill-tree generates custom lessons and exercises from your documents, for example PDF files. It organizes the concepts of a subject in a skill tree, and helps you to learn and repeat them.

The app is in development. See [TODO.md](TODO.md) for the planned functions.

## Requirements

- [Docker](https://docs.docker.com/engine/install/) with Compose
- [uv](https://docs.astral.sh/uv/)
- [Node.js](https://nodejs.org/) 24
- [pnpm](https://pnpm.io/) 12
- GNU Make
- Optional: [bubblewrap](https://github.com/containers/bubblewrap) 0.8 or later on Linux, or `sandbox-exec` on macOS (a part of the system). They isolate the Python scripts that an LLM writes for the exercises, so that a script cannot read your files or use the network.

## Start

```sh
make setup
make run-all
```

`make setup` creates `.env` from `.env.example` if `.env` does not exist. It also installs the dependencies and the git hooks.

`make run-all` starts the database, applies the migrations, and starts the backend and the frontend. The servers reload when a file changes. Press Ctrl+C to stop all parts. The database keeps its data.

`make setup` and `make run-all` show a warning if the sandbox for scripts does not work. Ubuntu 24.04 can block bubblewrap with AppArmor, and a container can also block it. The app then runs no scripts. If the app runs in your own container or virtual machine, you can set `SCRIPTS_WITHOUT_SANDBOX=true` in `.env`. The scripts then run with the rights of your user.

| Part | Address |
| --- | --- |
| Frontend | <http://localhost:9000> |
| API documentation | <http://localhost:8000/api/docs> |
| PostgreSQL | `localhost:5432` |

To open the app from a phone or a different computer, set its address in `ALLOWED_HOSTS` in `.env`, for example `ALLOWED_HOSTS=192.168.1.5`. Then start the frontend with `pnpm dev -H 0.0.0.0` in `frontend/`. The app has no login, so do this only in a network that you trust.

Change the ports in `.env`. Run `make` to see all commands.

## Ingest a document

Set the `LLM_` and `EMBEDDING_` variables in `.env`, and start the app again. The LLM must accept images. Each LLM role, for example the page reader or the writer, can use a different service. The text and the page images go to the configured LLM service.

1. In the app, select "New subject". Write a name, add a document (PDF, PNG, JPEG or WebP), and start to read.
2. The app reads the document and shows a draft of themes and concepts. The first document also downloads the docling models (about 1.1 GB).
3. Examine the draft. You can condense, approve or reject it.
4. After the approval, the app writes the lessons and exercises. This can take 30 minutes or more for a large document, but you can start with the first concepts after a few minutes.

To add a document to a subject, open its references.

You can also ingest a document from the command line:

```sh
make ingest file=book.pdf subject="Linear algebra"
```

## Documents

- [CONTRIBUTING.md](CONTRIBUTING.md): development guidelines
- [docs/adr](docs/adr/README.md): architectural and technical decisions
- [TODO.md](TODO.md): planned functions

## License

[GPL-3.0-or-later](LICENSE)
