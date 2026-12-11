# CMS AGC with LLMs

A harness for testing how well Claude (via the `claude` CLI) can implement the
[Analysis Grand Challenge](https://agc.readthedocs.io/) **CMS Open Data ttbar**
analysis ([original code](https://github.com/iris-hep/analysis-grand-challenge/tree/main/analyses/cms-open-data-ttbar)):
fileset construction, ServiceX data retrieval, a coffea processor with systematics,
histogram plotting, and a cabinetry fit. Claude gets domain *skills*
(`agc_claude/.claude/skills/`), a set of starting files, and a task prompt; the harness
captures what it produces so trials can be compared with each other and with the
reference implementation.

The default target environment is [coffea-casa](https://coffea-casa.readthedocs.io/en/latest/)
at UNL: Claude runs **directly** on the analysis facility (no container), so it can use
the facility's Dask cluster and xrootd storage.

## Sources and credits

This repository is assembled from two existing projects; see them for the original
history, authorship, and license terms.

- **LLM test harness**: taken from
  [eigenforesi/agc_with_llms](https://github.com/eigenforesi/agc_with_llms)
  (commit `f16a251`), keeping only the CMS parts: `study_manager.py`,
  `claude_controller.py`, `prompts.py`, `analyze.py`, `study_analyser.py`, the CMS
  entries of `study_dict.json`, the `implement_cms_agc*` queries, the
  `start_files_cms*` directories, and `agc_claude/` (skills, `RULES.md`,
  `run_automate.sh`). The ATLAS H→ZZ* parts of that repository are not included.
  Changes made here: local (no-apptainer) runner, per-study `keep_files`,
  `study_analyser.py` command-line argument, coffea-casa `env_notes.txt`.
- **CMS Open Data ttbar analysis** (`cms_original_agc/`, and the reference code inside
  `start_files/start_files_cms*/`): from the IRIS-HEP
  [Analysis Grand Challenge](https://github.com/iris-hep/analysis-grand-challenge),
  directory [`analyses/cms-open-data-ttbar`](https://github.com/iris-hep/analysis-grand-challenge/tree/main/analyses/cms-open-data-ttbar)
  (documentation: [agc.readthedocs.io](https://agc.readthedocs.io/)). Its own README
  is kept at `cms_original_agc/README.md`. The only code changes made here are the
  coffea-casa / coffea 2026 compatibility fixes listed under
  [Reference implementation](#reference-implementation-cms_original_agc).
- **Input data**: 2015 CMS Open Data, pre-converted to NanoAOD for the AGC
  ([dataset description](https://github.com/iris-hep/analysis-grand-challenge/tree/main/datasets/cms-open-data-2015)),
  read from `xrootd-local.unl.edu`.
- **Target environment**: [coffea-casa](https://coffea-casa.readthedocs.io/en/latest/)
  analysis facility at UNL.

## Quick start (coffea-casa)

```bash
cd agc_claude                                   # all scripts must be run from here
python ../study_manager.py cms_agc -n 1         # full pipeline in one prompt, 1 trial
```

- Generated files: `generated_files/cms_agc_iterNNNN/` (largest NNNN = most recent run)
- Claude's output/error log per trial: `run_archives/cms_agc_iterNNNN_results.jsonl`
- Interactive one-prompt-at-a-time mode: `python ../claude_controller.py`

Prerequisites: the `claude` CLI logged in on the facility, and the Python environment of
coffea-casa (coffea, cabinetry, servicex, correctionlib, ...). ServiceX is configured
by coffea-casa in `~/.servicex`.

## Studies

Defined in `study_dict.json`; each one copies a `start_files/` directory into
`agc_claude/claude_sandbox/`, sends one query from `queries/`, and moves everything
Claude produced into `generated_files/`.

| Study | Query | Start files | Task |
|---|---|---|---|
| `cms_agc` | `implement_cms_agc` | `start_files_cms` | the whole pipeline (stages 1–6) from scratch |
| `cms_agc_config` | `implement_cms_agc_1_config_fileset` | `start_files_cms` | stage 1: configuration flags and fileset |
| `cms_agc_dataset` | `implement_cms_agc_2_dataset_retrieval` | `start_files_cms_dataset` | stage 2: func_adl / UprootRaw queries, ServiceX delivery |
| `cms_agc_processor` | `implement_cms_agc_3_coffea_processor` | `start_files_cms_processor` | stage 3: `TtbarAnalysis` processor with systematics and ML inference |
| `cms_agc_pipeline` | `implement_cms_agc_4_pipeline_execution` | `start_files_cms_pipeline` | stage 4: executor, `Runner`, processing |
| `cms_agc_histograms` | `implement_cms_agc_5_histograms_plotting` | `start_files_cms_histograms` | stage 5: plots and saving histograms |
| `cms_agc_statistics` | `implement_cms_agc_6_statistical_analysis` | `start_files_cms_statistics` | stage 6: cabinetry workspace, fit, `results.json` |
| `bench_ht_4j1b` | `bench_ht_4j1b` | none | benchmark: H<sub>T</sub> in 4j1b for one ttbar file, through a facility's MCP server (`AGC_RUNNER=remote` only; see [BENCHMARK.md](BENCHMARK.md)) |

The per-stage start files contain the reference implementation of all earlier stages.

```bash
python ../study_manager.py <study> [-n N_TRIALS]
python ../study_analyser.py cms_agc_iter0001   # plot poi_val ± poi_err (ttbar_norm) across trials
```

## How Claude is launched

`claude_controller.promptClaude` builds the prompt as
*one-shot prefix* + `agc_claude/env_notes.txt` (if present) + the query, then:

- **`AGC_RUNNER=local` (default)**: runs `claude -p` with `agc_claude/claude_sandbox/`
  as its working directory. Skills in `agc_claude/.claude/skills/` are still discovered
  (Claude Code looks in parent directories). Tools are granted with `--allowedTools`
  (`Bash Read Edit Write Skill Glob Grep`) because `permissions.allow` in
  `.claude/settings.json` is ignored for directories that were never trusted
  interactively, and in `-p` mode anything needing approval is refused.
  **There is no filesystem isolation in this mode**: Claude runs as your user and can
  write outside the sandbox (e.g. scratch files in `/tmp`).
- **`AGC_RUNNER=remote`**: runs `claude -p` on a laptop that reaches the facility only
  through its MCP server: no built-in tools except Skill, only the MCP server of the
  facility profile in `benchmarks/facilities/` (`AGC_FACILITY`). See [BENCHMARK.md](BENCHMARK.md).
- **`AGC_RUNNER=apptainer`**: the original isolated mode, via `agc_claude/run_automate.sh`
  (needs apptainer, `agc_claude/.container/image.sif`, and a token from
  `claude setup-token`; see the comments in that script).

`AGC_TIMEOUT` (seconds, default 3600) limits each query. `AGC_SKILLS=0` turns the skills off,
`AGC_MODEL` picks the model. The local and remote runners use `--output-format stream-json`:
each trial's archive record gets the final answer as `output_log` and a `metrics` record
(tools called, tool errors, turns, tokens, cost, time), and the raw stream is kept in
`run_archives/streams/`. `python ../bench_report.py <archives>` prints one row per trial.

`agc_claude/env_notes.txt` tells Claude facts about coffea-casa that are not part of the
task itself: Dask scheduler address, xrootd vs https access, ServiceX status, missing
packages, coffea version. Edit it if the facility changes, or delete it to test Claude
without that help.

## Reference implementation (`cms_original_agc/`)

The original AGC CMS ttbar code plus reference outputs (`histograms.root`,
`workspace.json`, `histograms_ml.root`, `workspace_ml.json`, from a 5-files-per-sample run
with ServiceX and ML inference) and `reference/histos_*_file_per_process.json` for
`validate_histograms.py`. The cabinetry template cache (`histograms/*.npz`, the
`HistogramFolder` of `cabinetry_config*.yml`) is not tracked; it is rebuilt from
`histograms.root` whenever the statistical-analysis stage runs.

To run it on coffea-casa:

```bash
# run from a copy: the pipeline writes histograms.root, workspace.json, figures/ ...
# into its own directory and would overwrite the reference outputs
cp -r cms_original_agc ~/cms_reference_run && cd ~/cms_reference_run
# in ttbar_analysis_pipeline.py: set N_FILES_MAX_PER_SAMPLE (>= 2, see Known issues),
# USE_DASK = True, USE_SERVICEX = False, USE_INFERENCE = False unless xgboost is installed
MPLBACKEND=Agg python ttbar_analysis_pipeline.py
```

Compare a Claude-generated `histograms.root` with the reference bin by bin with uproot,
or use `validate_histograms.py` against `reference/histos_{1,10,100,200}_file_per_process.json`.

Changes relative to upstream, so that it runs on coffea-casa with coffea 2026
(applied identically to `cms_original_agc/` and every `start_files/start_files_cms*/`):

- `utils/config.py`: `"AF"` and `"AF_NAME"` set to `"coffea_casa"`
  (Dask client at `tls://localhost:8786`).
- `utils/file_input.py`: for `af_name == "coffea_casa"`, input paths are rewritten from
  `https://xrootd-local.unl.edu:1094` to `root://xrootd-local.unl.edu:1094` (the https
  endpoint presents a self-signed certificate chain).
- `ttbar_analysis_pipeline.py`: `run(fileset, TtbarAnalysis(...), treename=treename)`;
  in coffea 2026 `processor_instance` is the second positional argument and `treename`
  is keyword-only. (The `.ipynb` notebooks still contain the old call.)

## Known issues

- **ServiceX transforms fail** on coffea-casa for these inputs (every file, both
  `https://` and `root://` URLs, even a one-branch query); details are only in the
  facility's Kibana logs. Run with `USE_SERVICEX = False`.
- **xgboost is not installed** on coffea-casa, so `USE_INFERENCE = True` fails.
- **Bad input metadata**: the first `single_top_s_chan` nominal file contains 100 events,
  but `nanoaod_inputs.json` records 632,000. With 1 file per sample no s-channel events
  pass the selection and the cabinetry fit fails; at 2–5 files the s-channel normalization
  is underestimated (tiny background, negligible effect on the fit). This affects the
  reference implementation too.
- `pt_res_up` uses random jet-pT smearing, so those templates (and the fit result, at the
  ~0.005 level) differ slightly between runs.

## Repository layout

```
agc_cms_with_llms/
├── BENCHMARK.md           # the agent benchmark: run grid, tasks, facility profiles, scoring
├── claude_controller.py   # interactive REPL; promptClaude() launches Claude (local, remote or apptainer)
├── bench.py               # runners, facility profiles, stream-json metrics
├── bench_report.py        # one row per trial from run_archives/*.jsonl
├── benchmarks/            # check_histograms.py, facilities/<name>.json
├── study_manager.py       # CLI for repeated trials of a study from study_dict.json
├── study_dict.json        # CMS study registry
├── prompts.py             # Prompt / PromptDict data model + JSONL (de)serialization
├── analyze.py             # diff a Claude-generated config against a reference config
├── study_analyser.py      # plot a results.json parameter across a study's trials
├── queries/               # implement_cms_agc*.txt task prompts
├── start_files/           # start_files_cms*/ seeds for claude_sandbox
├── cms_original_agc/      # reference CMS ttbar implementation and outputs
├── generated_files/       # study outputs: <study>_iterNNNN/<prompt_id>/...
├── run_archives/          # JSONL logs of queries/outputs per study run
├── analyser_plots/        # plots from study_analyser.py
└── agc_claude/            # MUST be the cwd when running the scripts
    ├── .claude/skills/    # dataset-retrieval, coffea-processing, corrections-systematics,
    │                      # hist-plotter, cabinetry-analysis
    ├── env_notes.txt      # coffea-casa facts prepended to every query
    ├── claude_sandbox/    # Claude's working directory (created on demand, gitignored)
    ├── run_automate.sh    # apptainer launcher (AGC_RUNNER=apptainer only)
    └── RULES.md
```
