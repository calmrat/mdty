# `.setup/` — reproducibility helpers

Run-from-the-repo scripts, nothing installed, no dependencies beyond bash and
python3 (the workspace venv when it exists).

| Script | What it does |
|---|---|
| [`serve-demo.sh`](serve-demo.sh) | Builds `examples/_demo/` if it is missing, then serves it on `http://127.0.0.1:8798/` (rebuild with `--rebuild`, pick a port with `--port`, open a browser with `--open`) |
| [`scripts/rebuild.py`](scripts/rebuild.py) | Exports every example into `examples/_demo/` in every static target (the clizero command over `bdutils_mdtyparse.tools.demo`; `serve-demo.sh` calls it) |
| [`scripts/bump_version.py`](scripts/bump_version.py) | The shared pre-commit version bumper |

The package's own setup lives at the repo root — `setup.sh` creates
`~/.bdutils/mdtyparse/`, and `uv sync` here installs the CLI (its bdutils libs
are path sources into the sibling `bdutils` checkout).

## Why the demo needs a server

`examples/_demo/html/` is a *mirror*: pages link to each other relatively and
to their `.mdty` sources, and the panes let htmx fetch fragments on first open.
A `file://` page treats every file as a separate origin, so those links and
fetches do not behave (htmx logs `unsafe attempt to load URL file://…`).
Serving the tree is one command:

```bash
.setup/serve-demo.sh            # → http://127.0.0.1:8798/html/index.html
```

The whole `examples/_demo/` tree is served, so `html/`, `md/`, `revealjs/` and
every other exported target are reachable by URL — and `index.html` in `html/`
is the catalog: one card per example, plus the copied `README.md`.
