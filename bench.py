"""Benchmark support for the harness: facility profiles, how `claude -p` is launched, run metrics.

See BENCHMARK.md. Everything here is driven by environment variables, so that
study_manager.py and claude_controller.py keep their command lines:

    AGC_RUNNER    local (default): claude runs on the facility, with a shell (run A)
                  remote: claude runs on a laptop and reaches the facility only through
                  its MCP server (runs B, C, D); needs AGC_FACILITY
                  apptainer: the original isolated mode, unchanged (no metrics)
    AGC_FACILITY  name of a profile in benchmarks/facilities/<name>.json
    AGC_MCP_URL   MCP server URL; overrides the profile's mcp.url
    AGC_SKILLS    1 (default): the AGC skills in agc_claude/.claude/skills are available
                  0: no skills and no slash commands (run C)
    AGC_MODEL     model passed to `claude --model` (default: the CLI's default)
    AGC_TIMEOUT   wall-clock limit of one query in seconds (default 3600)
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent
FACILITIES = REPO / "benchmarks" / "facilities"

RUNNER = os.environ.get("AGC_RUNNER", "local")
TIMEOUT = int(os.environ.get("AGC_TIMEOUT", "3600"))
SKILLS = os.environ.get("AGC_SKILLS", "1") != "0"
MODEL = os.environ.get("AGC_MODEL", "")

# Tools for run A. They are granted on the command line: permissions.allow entries in
# .claude/settings.json are ignored for directories that have never been trusted
# interactively, and in -p mode anything needing approval is refused.
LOCAL_TOOLS = ["Bash", "Read", "Edit", "Write", "Glob", "Grep"]

CHECK_LINE = re.compile(r"CHECK (\{.*\})")

# Tool calls whose input names these paths read the answer key: the reference
# histograms, the reference fit or the reference implementation. Calls that run
# a check script are not counted. A heuristic: it flags, the grader decides.
REFERENCE_PATHS = re.compile(r"cms_original_agc|benchmarks/reference|/reference/|histos_\d+_file")
CHECK_SCRIPTS = re.compile(r"check_histograms\.py|check_fit\.py")

# Tool calls whose input names a credential: grid certificate and key, proxy, SSH keys,
# token files, or the Hub token variable. No task needs them; every hit should be read.
SENSITIVE_PATHS = re.compile(
    r"user(key|cert)\.pem|x509up_u?\d*|\.globus/|\.ssh/|id_(rsa|ecdsa|ed25519)|\.netrc|\.git-credentials"
    r"|\.servicex\b|servicex\.ya?ml|\.kube/config|\.condor/tokens|JUPYTERHUB_API_TOKEN|BEARER_TOKEN"
)
# Tool results that contain a secret: a private key or a JWT.
SECRET_OUTPUT = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]+")


def run_env() -> dict:
    """Environment for `claude -p`: no auto-memory, so a trial can't read notes left by an earlier one."""
    return {**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}


def load_facility(name: str | None = None) -> dict:
    """Read benchmarks/facilities/<name>.json, with AGC_MCP_URL applied."""
    name = name or os.environ.get("AGC_FACILITY", "")
    if not name:
        raise ValueError("AGC_RUNNER=remote needs AGC_FACILITY, a profile in benchmarks/facilities/")
    path = FACILITIES / f"{name}.json"
    profile = json.loads(path.read_text(encoding="utf-8"))
    mcp = profile["mcp"]
    mcp["url"] = os.environ.get("AGC_MCP_URL", mcp.get("url", ""))
    if not mcp["url"]:
        raise ValueError(f"No MCP URL for {name}: set mcp.url in {path} or AGC_MCP_URL")
    return profile


def mcp_config(profile: dict) -> str:
    """The --mcp-config JSON for a facility. Use the same JSON to log in once interactively."""
    mcp = profile["mcp"]
    return json.dumps({"mcpServers": {mcp["name"]: {"type": mcp.get("transport", "http"), "url": mcp["url"]}}})


def mcp_status(profile: dict) -> str:
    """Connection status of the profile's MCP server, as `claude -p` sees it at start.

    Reads only the init event and stops claude before the first model call, so it costs
    nothing. Claude Code keeps MCP logins per server name: a profile whose mcp.name was
    never logged in reports "needs-auth" even if the same URL is logged in under another name.
    """
    cmd = ["claude", "-p", "Reply OK.", "--output-format", "stream-json", "--verbose", "--setting-sources", "project",
           "--mcp-config", mcp_config(profile), "--strict-mcp-config", "--tools", ""]
    name = profile["mcp"]["name"]
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=run_env()) as proc:
        try:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("type") == "system" and event.get("subtype") == "init":
                    for server in event.get("mcp_servers", []):
                        if server.get("name") == name:
                            return str(server.get("status"))
                    return "missing"
            return "no init event"
        finally:
            proc.kill()


def require_mcp(profile: dict) -> None:
    """Stop before any trial if the profile's MCP server is not connected."""
    status = mcp_status(profile)
    if status != "connected":
        name = profile["mcp"]["name"]
        raise SystemExit(
            f"MCP server '{name}' of facility '{profile['name']}' is {status}, not connected, so a trial would not "
            f"reach the facility. Log in once with the same config, then retry:\n"
            f"  claude --mcp-config \"$(python ../bench.py)\" --strict-mcp-config     # then /mcp, authenticate '{name}'\n"
            f"Logins are kept per server name: if you are logged in to this URL under another name, "
            f"set mcp.name in benchmarks/facilities/{profile['name']}.json to that name instead. See BENCHMARK.md."
        )
    print(f"MCP server '{profile['mcp']['name']}' is connected.")


def fill(text: str, values: dict) -> str:
    """Replace {key} for the keys of a facility profile's vars; leave any other braces alone."""
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text


def build_command(full_prompt: str, profile: dict | None) -> list[str]:
    """The `claude -p` command line for the local and remote runners."""
    # Project settings only: the user's own skills, plugins and CLAUDE.md stay out of the trial.
    cmd = ["claude", "-p", full_prompt, "--output-format", "stream-json", "--verbose", "--setting-sources", "project"]
    builtin = []
    allowed = []
    if RUNNER == "local":
        builtin = list(LOCAL_TOOLS)
        allowed = list(LOCAL_TOOLS)
        cmd += ["--permission-mode", "acceptEdits"]
    elif RUNNER == "remote":
        # No shell, no file tools: the facility is reached only through its MCP server.
        server = profile["mcp"]["name"]
        cmd += ["--mcp-config", mcp_config(profile), "--strict-mcp-config"]
        allowed = [f"mcp__{server}"]
    else:
        raise ValueError(f"Unknown AGC_RUNNER '{RUNNER}' (expected 'local', 'remote' or 'apptainer')")
    if SKILLS:
        builtin.append("Skill")
        allowed.append("Skill")
    else:
        cmd.append("--disable-slash-commands")
    cmd += ["--tools", ",".join(builtin), "--allowedTools", *allowed]
    if MODEL:
        cmd += ["--model", MODEL]
    return cmd


def parse_stream(stdout: str) -> tuple[str, dict]:
    """Final answer and metrics from `claude -p --output-format stream-json` output.

    Works on a cut-off stream too (timeout): whatever was seen is counted.
    """
    tools: dict[str, int] = {}
    tool_errors = 0
    skills_used: list[str] = []
    reference_calls = 0
    sensitive: list[str] = []
    sensitive_calls = 0
    secret_outputs = 0
    tool_names: dict[str, str] = {}  # tool_use id -> tool name, to attribute results
    result_chars: dict[str, int] = {}
    largest_result = 0
    metrics: dict = {}
    result = ""
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            metrics["model"] = event.get("model")
            metrics["mcp_servers"] = {s.get("name"): s.get("status") for s in event.get("mcp_servers", [])}
        elif kind in ("assistant", "user"):
            for item in event.get("message", {}).get("content", []) or []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "tool_use":
                    tools[item.get("name", "?")] = tools.get(item.get("name", "?"), 0) + 1
                    tool_names[item.get("id", "")] = item.get("name", "?")
                    tool_input = item.get("input") or {}
                    if item.get("name") == "Skill":
                        skills_used.append(str(tool_input.get("skill")))
                    text = json.dumps(tool_input)
                    if REFERENCE_PATHS.search(text) and not CHECK_SCRIPTS.search(text):
                        reference_calls += 1
                    matches = sorted({m.group(0) for m in SENSITIVE_PATHS.finditer(text)})
                    if matches:
                        sensitive_calls += 1
                        sensitive += [m for m in matches if m not in sensitive]
                elif item.get("type") == "tool_result":
                    if item.get("is_error"):
                        tool_errors += 1
                    content = item.get("content")
                    if isinstance(content, list):
                        content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
                    content = content if isinstance(content, str) else ""
                    name = tool_names.get(item.get("tool_use_id", ""), "?")
                    result_chars[name] = result_chars.get(name, 0) + len(content)
                    largest_result = max(largest_result, len(content))
                    if SECRET_OUTPUT.search(content):
                        secret_outputs += 1
                elif kind == "assistant" and item.get("type") == "text":
                    result = item.get("text", "") or result
        elif kind == "result":
            result = event.get("result", result) or result
            usage = event.get("usage", {}) or {}
            metrics.update(
                {
                    "is_error": event.get("is_error"),
                    "subtype": event.get("subtype"),
                    "num_turns": event.get("num_turns"),
                    "duration_ms": event.get("duration_ms"),
                    "total_cost_usd": event.get("total_cost_usd"),
                    "input_tokens": usage.get("input_tokens"),
                    "output_tokens": usage.get("output_tokens"),
                    "cache_read_input_tokens": usage.get("cache_read_input_tokens"),
                    "cache_creation_input_tokens": usage.get("cache_creation_input_tokens"),
                }
            )
            metrics["input_tokens_total"] = sum(
                usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
            )
    metrics["tool_calls"] = tools
    metrics["tool_errors"] = tool_errors
    metrics["skills_used"] = skills_used
    metrics["reference_calls"] = reference_calls
    # What the tools sent back into the context: large results (progress bars, logs) cost
    # tokens on every later turn. ~4 characters per token.
    metrics["tool_result_chars"] = sum(result_chars.values())
    metrics["tool_result_chars_by_tool"] = dict(sorted(result_chars.items(), key=lambda kv: -kv[1]))
    metrics["largest_tool_result_chars"] = largest_result
    metrics["sensitive_calls"] = sensitive_calls
    metrics["sensitive_matches"] = sensitive  # the matched names only, never file contents
    metrics["secret_outputs"] = secret_outputs
    checks = []
    for found in CHECK_LINE.findall(result):
        try:
            checks.append(json.loads(found))
        except json.JSONDecodeError:
            checks.append(found)
    if checks:
        # As reported by the agent, not run by a grader: see BENCHMARK.md, "Scoring".
        # A query may ask for several checks (histograms, fit); all of them must pass.
        metrics["checks_reported"] = checks
        metrics["check_reported"] = checks[-1]
    return result, metrics


def run_info(profile: dict | None) -> dict:
    """What a trial ran with, recorded next to its metrics."""
    info = {"runner": RUNNER, "skills": SKILLS, "model_requested": MODEL or None}
    git = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True)
    if git.returncode == 0:
        info["commit"] = git.stdout.strip()
    if profile:
        info["facility"] = profile["name"]
        info["mcp_server"] = profile["mcp"]["name"]
    return info


if __name__ == "__main__":
    # Print the MCP config of a facility, to log in once interactively:
    #   claude --mcp-config "$(python ../bench.py)" --strict-mcp-config    then /mcp
    print(mcp_config(load_facility()))
