# WorkplaceOps MCP engineering guide

- Work within this directory. The enclosing Git repository includes unrelated projects. Never stage parent paths or push without explicit approval.
- Run uv run --locked pytest -q before and after changes. Use tmp_path SQLite databases and ephemeral signing keys. Never use workplace.db for tests or print bearer tokens.
- Keep SQL and workflow invariants in core.py. Bind SQL parameters. Preserve exclusive end dates, independent approval, atomic conflict and budget checks, and audit writes.
- Keep trusted process identities confined to STDIO. Require verified access tokens on HTTP. Define least privilege scopes and accurate annotations for every new tool. Test both allowed and denied operations through MCP.
- Preserve existing tool contracts. Document configuration, security boundaries, limitations and verified results in README.md. Keep uv.lock synchronized with pyproject.toml.
