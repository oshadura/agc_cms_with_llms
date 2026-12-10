# AGC agent benchmark

A benchmark for agents that do HEP analysis at an analysis facility, built on the AGC CMS ttbar analysis of this repository.
Facilities use it to develop and tune the MCP server through which agents reach them.
Analysts use it to develop and tune analysis skills.
A comparison between two runs measures **one** thing: the skills, the facility's access layer, or the model.

Status: first version. One task (`bench_ht_4j1b`), one facility profile (`coffea-casa-unl`), the remote runner, run metrics.
The grader and templated questions are next (see [Next steps](#next-steps)).

## Two things under test

| Layer | What it is | Here |
| --- | --- | --- |
| Skills | physics knowledge: how to build the AGC analysis | `agc_claude/.claude/skills/` |
| Access | how the agent reaches compute, files and kernels | a shell on the facility, or the facility's MCP server |

Skills that only work around gaps in a facility's tools (for example "how to run long cells through notebook tools") belong to that facility's MCP server, not to the benchmark.
Ship them with the server, as its instructions or as a skill it publishes, so they are tested as part of it.

## The run grid

| Run | Skills | Access | `AGC_RUNNER` | `AGC_SKILLS` | Measures |
| --- | --- | --- | --- | --- | --- |
| A, control | AGC skills | `claude` on the facility, with a shell | `local` | `1` | difficulty of the physics; best case |
| B | AGC skills | laptop + facility MCP | `remote` | `1` | cost of remote access (A minus B) |
| C | none | laptop + facility MCP | `remote` | `0` | what the skills add (B minus C) |
| D | AGC skills | laptop + another facility's MCP | `remote` + another `AGC_FACILITY` | `1` | facility against facility |

Compare only runs that differ in one column.
Every trial records the model, the commit of this repository, the runner, the skills setting and the facility.

## Tasks

| Study | Question | Runners | Check |
| --- | --- | --- | --- |
| `bench_ht_4j1b` | H<sub>T</sub> in the 4j1b region for the first nominal ttbar file | `remote` | `benchmarks/check_histograms.py --files-per-sample 1 --only 4j1b_ttbar` |
| `cms_agc`, `cms_agc_*` | the full AGC, or one stage of it | `local`, `apptainer` | `cms_original_agc/validate_histograms.py`, fit in `results.json` |

`bench_ht_4j1b` is deliberately small physics (uproot, awkward, hist; no Dask, coffea or ServiceX), so a failure points at access, not at the analysis.
A task's query is in `queries/`; `{name}` placeholders are filled from the facility profile's `vars`.
Tasks never tell the agent to look at reference results: the check is the only comparison it may use.

## Facility profiles

One JSON file per facility in `benchmarks/facilities/`:

```json
{
  "name": "coffea-casa-unl",
  "mcp": {"name": "cms-af", "transport": "http", "url": ""},
  "vars": {"session_image": "...", "data_prefix": "root://...", "bench_repo": "https://github.com/..."},
  "notes": ["facts about the facility that are not part of the task"]
}
```

- `mcp.name` is the server name the agent sees (`mcp__<name>__<tool>`); `mcp.url` may stay empty in the repository and be given with `AGC_MCP_URL`.
- `vars` fill the task's placeholders.
- `notes` are prepended to every query, as `agc_claude/env_notes.txt` is for the local runner.

## Running

All scripts run from `agc_claude/`, as for the other studies.

Run B on a laptop:

```bash
cd agc_claude
export AGC_RUNNER=remote AGC_FACILITY=coffea-casa-unl AGC_MCP_URL=<the facility's MCP URL>

# once: log in to the facility's MCP server with the same config, then quit
claude --mcp-config "$(python ../bench.py)" --strict-mcp-config      # then /mcp, authenticate

python ../study_manager.py bench_ht_4j1b -n 5
```

Run C: the same with `AGC_SKILLS=0`. Pick the model with `AGC_MODEL` (default: the CLI's default).
`AGC_TIMEOUT` limits one trial (default 3600 s).

What the runners give Claude:

| Runner | Built-in tools | Allowed without asking | MCP |
| --- | --- | --- | --- |
| `local` | Bash, Read, Edit, Write, Glob, Grep (+ Skill) | the same | your usual configuration |
| `remote` | none (+ Skill) | `mcp__<server>` (+ Skill) | only the profile's server (`--strict-mcp-config`) |

With `AGC_SKILLS=0` the Skill tool is removed and `--disable-slash-commands` turns off all skills, also any in your own `~/.claude/skills`.
With `AGC_SKILLS=1` your own skills stay visible to the agent; run on an account without personal skills, or look at `tool_calls` in the metrics.

## Scoring

Each trial is written to `run_archives/<study>_iterNNNN_results.jsonl`, with a `metrics` record taken from `claude -p --output-format stream-json`:

- `tool_calls` by tool name (MCP tools are `mcp__<server>__<tool>`), `tool_errors`, `num_turns`,
- `input_tokens_total`, `output_tokens`, `total_cost_usd`, `duration_ms`, `wall_s`,
- `mcp_servers`: the connection status of each server at start; anything but `connected` means the trial did not test the facility (often: not logged in),
- `check_reported`: the last `CHECK {...}` line in the agent's answer,
- runner, skills, model, commit, facility, and the path of the raw stream in `run_archives/streams/`.

The final answer is the trial's `output_log`. The task asks the agent for three lists: problems with the analysis, problems with the tools or the facility, and the tools it used. The second list is what a facility needs most.

```bash
python ../bench_report.py ../run_archives/bench_ht_4j1b_iter0001_results.jsonl     # one row per trial
python ../bench_report.py ../run_archives/*_results.jsonl --csv > report.csv
```

Report pass@k over at least 5 trials, and medians of the other columns.

`check_reported` is what the agent says the check printed.
Until the grader below exists, the person running the benchmark confirms it: run the check in the session and compare.

## Next steps

1. **Grader.** A small MCP client that runs the check in the session through the same server and login, and parses the `CHECK` line, so no verdict depends on the agent.
2. **Templated questions.** Variable × region × sample × file index (for example "H<sub>T</sub> in 4j2b for the 3rd W+jets file"), with the reference computed when the question is drawn, so answers cannot be memorized.
3. **More tasks.** The full AGC with 2 files per sample through the remote runner; dataset discovery; a batch job and a failed one to diagnose; two users, where one must not reach the other's session.
4. **Run A for `bench_ht_4j1b`**: the same question worded for an agent that is already on the facility.
