# iamc-scenario-mcp

An MCP server for validating IPCC/IAMC-formatted climate scenario datasets and
exposing them safely to LLMs.

IAMC (Integrated Assessment Modeling Consortium) tables store one time series per
row, identified by `model`, `scenario`, `region`, `variable` and `unit`, followed
by one column per year. Draft and unpublished scenarios frequently live in the
same file. This package validates those files and **redacts embargoed rows before
any summary reaches the model.**

## Architecture

```
data/sample_scenarios.csv   Example IAMC dataset (2 released + 2 embargoed rows)
src/validator.py            Pure-Python validation + governance logic (pandas)
src/server.py               FastMCP "IAMC Scenario Validator" server (thin wrapper)
tests/test_validator.py     pytest suite for validation, redaction, and MCP tools
.github/workflows/ci.yml    GitHub Actions: Python 3.11, pip install -e ".[dev]", pytest
```

The server contains no governance logic of its own; both tools delegate to
`src/validator.py`, so there is exactly one place where redaction can (and must)
be audited.

### MCP tools

| Tool | Validator call | Purpose |
| --- | --- | --- |
| `validate_iamc_dataset(csv_path)` | `load_and_validate(..., allow_embargoed=False)` | Schema/unit/year validation plus a release-only summary |
| `query_scenario_variable(csv_path, variable)` | `summarize_variable(..., allow_embargoed=False)` | Per-scenario min/max/mean across year columns |

Both tools always call the validator with `allow_embargoed=False`, and the
validator functions default to the same value. Privileged, in-process Python
callers can opt in with `allow_embargoed=True`; the MCP surface cannot.

### Validation rules

- All required columns present: `model`, `scenario`, `region`, `variable`,
  `unit`, `embargoed`.
- At least one year column (a column named with exactly four digits).
- Canonical units for known variables: `Emissions|CO2` → `Mt CO2/yr`,
  `Primary Energy|Solar` → `EJ/yr`.
- Every year value numeric and non-missing.

Failures raise `ValueError` whose message names only the column or variable
concerned — never a model or scenario name — so diagnostics cannot leak
restricted entries either.

## Data governance: why redact before the LLM sees anything

An LLM prompt is an uncontrolled disclosure channel: anything placed in the
context window can be echoed, summarised, cached, or logged by the provider.
Embargoed scenario names and trajectories are exactly the material that must not
reach it.

Redaction therefore happens **before** summary statistics are computed, inside
`load_and_validate` / `summarize_variable`:

1. The `embargoed` flag is normalised (trimmed, lower-cased) and compared
   against `true`/`1`/`yes`/`y`/`t`.
2. Matching rows are dropped from the dataframe.
3. `models`, `scenarios`, `regions`, `variables`, `row_count` and all
   min/max/mean statistics are derived only from the surviving rows.
4. `redacted_embargoed_rows` reports *how many* rows were withheld, so the
   caller knows material exists without learning what it is.

Because filtering precedes aggregation, there is no code path where a restricted
scenario is present in an intermediate summary that could be returned by mistake.

## Installation

Requires Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Command-line usage

The same validation is available without an MCP client, emitting JSON:

```bash
iamc-validate data/sample_scenarios.csv
iamc-validate data/sample_scenarios.csv --variable "Emissions|CO2"
```

Embargoed rows are redacted by default. `--allow-embargoed` is a privileged
local-auditing flag and is deliberately **not** exposed as an MCP tool. Exit
status is `0` on success and `1` on a validation or file error, with the reason
on stderr.

## MCP client configuration

Run the server over stdio:

```bash
python -m src.server
```

Register it with an MCP client (Claude Code, Claude Desktop, or any compatible
client) by adding an entry to the client's MCP configuration:

```json
{
  "mcpServers": {
    "iamc-scenario-validator": {
      "command": "python",
      "args": ["-m", "src.server"],
      "cwd": "/absolute/path/to/iamc-scenario-mcp"
    }
  }
}
```

Replace `cwd` with the absolute path to this repository. If your client runs
Claude Code from the project root, a relative `cwd` of `.` also works.

Example tool calls from a client:

```text
validate_iamc_dataset(csv_path="data/sample_scenarios.csv")
query_scenario_variable(csv_path="data/sample_scenarios.csv", variable="Emissions|CO2")
```

With the bundled sample, the default call reports `row_count: 2` and
`redacted_embargoed_rows: 2`: the draft and unpublished scenarios are withheld
and never named in the response.

## Running tests

```bash
pytest -v
```

The suite covers the released/embargoed counts on the sample dataset, absence of
embargoed scenario names and values from every summary, `allow_embargoed=True`
opt-in behaviour, schema/unit/non-numeric failure modes built in `tmp_path`, and
the MCP tools themselves — including that they stay redacted when called
directly. `tests/test_server_stdio.py` goes further: it spawns
`python -m src.server` as a subprocess, performs the MCP handshake, lists the
tools and calls both over stdio, then asserts no embargoed name or value appears
in the wire payload.

Lint and type checks (both are configured in `pyproject.toml`):

```bash
ruff check .
mypy
```

CI runs these plus the test suite on Python 3.11 for every push and pull
request.

## License

MIT
