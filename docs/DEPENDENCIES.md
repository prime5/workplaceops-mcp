# Dependency and licensing review · v0.4.0

**Repository license recommendation** — [MIT](https://opensource.org/license/mit) is a short permissive option for the original portfolio code and documentation. It permits reuse with preservation of the copyright and permission notice. The owner has yet to select a license. This recommendation grants no rights by itself.

The source release includes dependency declarations and a lockfile. It excludes environments, wheels and third-party source distributions. Each dependency keeps its own terms.

## Scope and method

The table covers all 55 third-party packages in [uv.lock](../uv.lock), including development and platform-specific dependencies. For the 52 packages installed on macOS, the review used distribution metadata and license classifiers. For colorama, httpx2-jsfetch and pywin32, the review used wheel metadata and license files after comparing the downloaded wheel hashes to the lockfile. PyPI links identify each reviewed version. License names are summarized where metadata lacks an SPDX expression.

## Redistribution considerations

- Keep the applicable copyright, license and attribution notices with any dependencies you redistribute. Review bundled components separately before shipping wheels, containers or executables.
- certifi declares MPL-2.0. Review [Mozilla's distribution guidance](https://www.mozilla.org/en-US/MPL/2.0/FAQ/) before redistributing covered files or modifications.
- The Windows-only pywin32 wheel includes distinct component notices, including LGPL-2.1 text for adodbapi, MIT for MAPIStubLibrary, and separate Scintilla and win32 terms. The package-level PSF label alone is insufficient for a bundled distribution.
- The inventory describes package-level declarations for this lockfile. It does not establish licensing for all nested native code, external services or separately installed tools such as Codex, uv and MCP Inspector.

## Locked packages

| Distribution | Version | Declared license or summary |
| --- | --- | --- |
| [annotated-doc](https://pypi.org/project/annotated-doc/0.0.7/) | 0.0.7 | MIT |
| [annotated-types](https://pypi.org/project/annotated-types/0.8.0/) | 0.8.0 | MIT |
| [anyio](https://pypi.org/project/anyio/4.16.0/) | 4.16.0 | MIT |
| [attrs](https://pypi.org/project/attrs/26.1.0/) | 26.1.0 | MIT |
| [certifi](https://pypi.org/project/certifi/2026.11.20/) | 2026.11.20 | MPL-2.0 |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 |
| [charset-normalizer](https://pypi.org/project/charset-normalizer/3.5.3/) | 3.5.3 | MIT |
| [click](https://pypi.org/project/click/8.5.1/) | 8.5.1 | BSD-3-Clause |
| [colorama](https://pypi.org/project/colorama/0.4.6/) | 0.4.6 | BSD (see bundled LICENSE.txt) |
| [cryptography](https://pypi.org/project/cryptography/51.0.1/) | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| [griffelib](https://pypi.org/project/griffelib/2.4.1/) | 2.4.1 | ISC |
| [h11](https://pypi.org/project/h11/0.16.0/) | 0.16.0 | MIT |
| [httpcore](https://pypi.org/project/httpcore/1.0.9/) | 1.0.9 | BSD-3-Clause |
| [httpcore2](https://pypi.org/project/httpcore2/2.18.1/) | 2.18.1 | BSD-3-Clause |
| [httpx](https://pypi.org/project/httpx/0.29.0/) | 0.29.0 | BSD-3-Clause |
| [httpx-sse](https://pypi.org/project/httpx-sse/0.4.3/) | 0.4.3 | MIT |
| [httpx2](https://pypi.org/project/httpx2/2.18.1/) | 2.18.1 | BSD-3-Clause |
| [httpx2-jsfetch](https://pypi.org/project/httpx2-jsfetch/1.0/) | 1.0 | BSD-3-Clause |
| [idna](https://pypi.org/project/idna/3.22/) | 3.22 | BSD-3-Clause |
| [iniconfig](https://pypi.org/project/iniconfig/2.3.1/) | 2.3.1 | MIT |
| [jiter](https://pypi.org/project/jiter/0.19.0/) | 0.19.0 | MIT |
| [jsonschema](https://pypi.org/project/jsonschema/4.26.0/) | 4.26.0 | MIT |
| [jsonschema-specifications](https://pypi.org/project/jsonschema-specifications/2025.9.1/) | 2025.9.1 | MIT |
| [markdown-it-py](https://pypi.org/project/markdown-it-py/4.3.0/) | 4.3.0 | MIT |
| [mcp](https://pypi.org/project/mcp/1.30.0/) | 1.30.0 | MIT |
| [mdurl](https://pypi.org/project/mdurl/0.1.2/) | 0.1.2 | MIT |
| [openai](https://pypi.org/project/openai/3.70.0/) | 3.70.0 | Apache-2.0 |
| [openai-agents](https://pypi.org/project/openai-agents/0.27.0/) | 0.27.0 | MIT |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Apache-2.0 OR BSD-2-Clause |
| [pluggy](https://pypi.org/project/pluggy/1.7.0/) | 1.7.0 | MIT |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause |
| [pydantic](https://pypi.org/project/pydantic/2.14.4/) | 2.14.4 | MIT |
| [pydantic-core](https://pypi.org/project/pydantic-core/2.50.5/) | 2.50.5 | MIT |
| [pydantic-settings](https://pypi.org/project/pydantic-settings/2.16.4/) | 2.16.4 | MIT |
| [pygments](https://pypi.org/project/pygments/2.21.0/) | 2.21.0 | BSD-2-Clause |
| [pyjwt](https://pypi.org/project/pyjwt/2.15.1/) | 2.15.1 | MIT |
| [pytest](https://pypi.org/project/pytest/9.2.0/) | 9.2.0 | MIT |
| [python-dotenv](https://pypi.org/project/python-dotenv/1.2.4/) | 1.2.4 | BSD-3-Clause |
| [python-multipart](https://pypi.org/project/python-multipart/0.0.34/) | 0.0.34 | Apache-2.0 |
| [pywin32](https://pypi.org/project/pywin32/312/) | 312 | PSF with component-specific notices |
| [referencing](https://pypi.org/project/referencing/0.37.0/) | 0.37.0 | MIT |
| [requests](https://pypi.org/project/requests/2.34.2/) | 2.34.2 | Apache-2.0 |
| [rich](https://pypi.org/project/rich/15.0.0/) | 15.0.0 | MIT |
| [rpds-py](https://pypi.org/project/rpds-py/2026.9.1/) | 2026.9.1 | MIT |
| [shellingham](https://pypi.org/project/shellingham/1.5.4/) | 1.5.4 | ISC |
| [sniffio](https://pypi.org/project/sniffio/1.3.1/) | 1.3.1 | MIT OR Apache-2.0 |
| [sse-starlette](https://pypi.org/project/sse-starlette/3.8.0/) | 3.8.0 | BSD-3-Clause |
| [starlette](https://pypi.org/project/starlette/1.10.0/) | 1.10.0 | BSD-3-Clause |
| [truststore](https://pypi.org/project/truststore/0.10.5/) | 0.10.5 | MIT |
| [typer](https://pypi.org/project/typer/0.29.3/) | 0.29.3 | MIT |
| [typing-extensions](https://pypi.org/project/typing-extensions/4.16.0/) | 4.16.0 | PSF-2.0 |
| [typing-inspection](https://pypi.org/project/typing-inspection/0.4.5/) | 0.4.5 | MIT |
| [urllib3](https://pypi.org/project/urllib3/2.8.1/) | 2.8.1 | MIT |
| [uvicorn](https://pypi.org/project/uvicorn/0.57.0/) | 0.57.0 | BSD-3-Clause |
| [websockets](https://pypi.org/project/websockets/17.4/) | 17.4 | BSD-3-Clause |
