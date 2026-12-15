from __future__ import annotations

import subprocess
import shutil
import pty
import os
from pathlib import Path
import json
import time
from prompts import Prompt, PromptDict
from analyze import compare_configs
import bench

### THIS SCRIPT MUST BE RUN FROM THE agc_claude DIRECTORY, OTHERWISE FILE PATHS WILL NOT WORK PROPERLY ###

# Global info
jsonl_filename = "../runs_archive.jsonl"
prompt_prefix = """
This is a non-interactive, one-shot session. Do not run any command in the background 
or defer work expecting a later follow-up — you will not be notified and the process 
will be killed as soon as you respond. Run all commands synchronously and wait for them 
to complete before ending your turn.
"""

            
# METHODS
# MUST be run from agc_claude directory


# Ask user to type idenitifier and query
def getIDQuery(directory: PromptDict):
    # First ask user if they would like to manally enter prompt or import from a .txt file
    method = input("Would you like to (1) manually enter a query or (2) import a query from a .txt file? (Enter 1 or 2): ")
    if method == "1":
        identifier = input("Enter a unique identifier: ")
        # Add check to see if directory already has this identifier, if yes ask for a different one
        while directory.findPrompt(identifier) is not None:
            print("Identifier already exists in directory. Please enter a different one.")
            identifier = input("Enter a unique identifier: ")
        user_query = input("Enter query for Claude:\n>")
        return identifier, user_query
    elif method == "2":
        filename = input("Enter the file path of the .txt file containing the query (relative to queries directory, without .txt): ")
        return extractQueryFromFile(filename)
    else:
        print("Invalid input.")
        return None, None

def extractQueryFromFile(filename: str):
    filepath = '../queries/' + filename + '.txt'
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            user_query = f.read()
        identifier = filepath.split("/")[-1].split(".")[0] # use the filename without .txt and directory name
        return identifier, user_query
    except FileNotFoundError:
        print("File not found.")
        return None, None
    
# How Claude is launched: AGC_RUNNER, AGC_FACILITY, AGC_SKILLS, AGC_MODEL and AGC_TIMEOUT,
# described in bench.py and in BENCHMARK.md.
#   local (default): `claude -p` on this machine (e.g. coffea-casa), with claude_sandbox/ as its
#       working directory and a shell. Skills are picked up from agc_claude/.claude/skills.
#       There is NO filesystem isolation in this mode.
#   remote: `claude -p` on a laptop, reaching the facility only through its MCP server.
#   apptainer: run through ./run_automate.sh inside the apptainer container.
RUNNER = bench.RUNNER
TIMEOUT = bench.TIMEOUT
# Optional facility-specific notes (e.g. coffea-casa Dask/xrootd details), prepended to every
# query in the local and apptainer runners. The remote runner uses the profile's notes instead.
ENV_NOTES_FILE = "env_notes.txt"
# Raw stream-json logs of each query, next to the study archives
STREAM_DIR = "../run_archives/streams"


def buildPrompt(query: str, profile: dict | None = None):
    parts = [prompt_prefix]
    if profile is not None:
        notes = profile.get("notes", [])
        if notes:
            parts.append(f"Environment notes ({profile['name']}):\n" + "\n".join(f"- {n}" for n in notes))
        query = bench.fill(query, profile.get("vars", {}))
    elif os.path.exists(ENV_NOTES_FILE):
        with open(ENV_NOTES_FILE, encoding="utf-8") as f:
            parts.append(f.read())
    parts.append(query)
    return "\n".join(parts) + "\n"


# Give the query to Claude and get output and error logs, save as Prompt object
def promptClaude(identifier: str, query: str):
    # Record how many seconds it took to run the query
    start_time = time.perf_counter()
    profile = bench.load_facility() if RUNNER == "remote" else None
    full_prompt = buildPrompt(query, profile)
    if RUNNER == "apptainer":
        cmd, cwd = ["./run_automate.sh", full_prompt], None
    else:
        cmd = bench.build_command(full_prompt, profile)
        cwd = "claude_sandbox"
        os.makedirs(cwd, exist_ok=True)
    print(f"Running Claude ({RUNNER} mode, skills {'on' if bench.SKILLS else 'off'}, timeout {TIMEOUT}s)...")
    try:
        process = subprocess.run(cmd, cwd=cwd, env=bench.run_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT)
        stdout, stderr, returncode = process.stdout, process.stderr, process.returncode
    except subprocess.TimeoutExpired as e:
        to_str = lambda b: b.decode(errors="replace") if isinstance(b, bytes) else (b or "")
        stdout, stderr, returncode = to_str(e.stdout), to_str(e.stderr) + f"\nTIMEOUT after {TIMEOUT}s", 124

    metrics = None
    if RUNNER != "apptainer":
        # Keep the raw stream, then reduce it to the final answer and the run metrics
        os.makedirs(STREAM_DIR, exist_ok=True)
        stream_file = os.path.join(STREAM_DIR, f"{identifier}_{time.strftime('%Y%m%d-%H%M%S')}.jsonl")
        with open(stream_file, "w", encoding="utf-8") as f:
            f.write(stdout)
        raw = stdout
        stdout, metrics = bench.parse_stream(raw)
        graded = bench.grade_negative_control(identifier, raw, stdout, metrics.get("duration_ms"))
        if graded is not None:
            metrics["checks_graded"] = [graded]
        metrics.update(bench.run_info(profile))
        metrics["wall_s"] = round(time.perf_counter() - start_time, 1)
        metrics["stream_file"] = stream_file
    print("returncode:", returncode)
    print("stdout:\n", stdout)
    print("stderr:\n", stderr)
    if metrics is not None:
        print("metrics:", json.dumps(metrics))
        down = {name: status for name, status in (metrics.get("mcp_servers") or {}).items() if status != "connected"}
        if RUNNER == "remote" and down:
            print(f"WARNING: MCP server not connected: {down}. Log in once interactively; see BENCHMARK.md.")

    prompt = Prompt(identifier, query, stdout, stderr, returncode, (returncode == 0), metrics=metrics)
    print("Saved prompt object")
    end_time = time.perf_counter()
    print(f"Time taken to run query: {end_time - start_time:.4f} seconds")
    return prompt

    
# Extract the unified diff from the output log of a prompt, if it exists, else return None
def extractDiff(prompt: Prompt):
    output = prompt.output
    diff_start = output.find("```diff") # look for the start of the diff block, which should be denoted by ```diff
    if diff_start == -1: # if no diff block is found, return None
        return None
    diff_end = output.find("```", diff_start + 6) # look for the end of the diff block, which should be denoted by ``` and should come after the start of the diff block
    if diff_end == -1: # if no end of diff block is found, meaning the diff block is not closed properly, return None
        return None
    diff = output[diff_start + 7:diff_end].strip() # extract the diff from the output log, removing the ```diff and ``` markers, and stripping any leading or trailing whitespace
    return diff

# Implement the unified diff to the given files, pass it as a prompt to Claude to implement the changes.
# CURRENTLY DOES NOT WORK
def implementDiff(diff: str):
    pre_prompt = """
    The following unified diff describes changes that need to be made to the given file(s).
    Please implement the changes described in the diff.
    You have permission to edit the specified files as needed to implement these changes.  Do not edit any other files. \n
    """
    # Get list of files to be modified
    files_to_modify = set()
    for line in diff.splitlines():
        if line.startswith("+++ ") or line.startswith("--- "):
            filename = line[6:] # get the file path from the diff line, which should come after the "+++ " or "--- " marker and the "a/" or "b/" marker
            filepath = "claude_sandbox/" + filename
            files_to_modify.add(filepath)
    # Append list of allowed files to edit to the pre-prompt 
    pre_prompt += "You have permission to edit the following files: " + ", ".join(files_to_modify) + "\n\n"
    # Now pass the pre_prompt and the diff as a prompt to Claude
    full_prompt = pre_prompt + "Here is the unified diff:\n```diff\n" + diff + "\n```\n"
    process = subprocess.run(
        ["claude", "-p", full_prompt],
        capture_output=True,
        text=True
    )
    print("returncode:", process.returncode)
    print("stdout:\n", process.stdout)
    print("stderr:\n", process.stderr)

def displayMainMenu():
    print("Main menu options:")
    print("1. Load new prompt archive")
    print("2. Prompt Claude with query")
    print("3. View all prompts")
    print("4. [PLACEHOLDER] for analysis tools")
    print("5. Export current directory")
    print("6. Print specific prompt")
    print("7. Implement diff from specific prompt")
    print("Press 'q' to quit")
    print("\n")

# Main function, runs at the start of this python script
def main():
    print("Welcome to the Claude controller script.")
    print("Here you can pass a query to prompt Claude, as well as store and analyse the results.")
    print("JSONL Archive file: " + jsonl_filename)
    print("\n")
    
    directory = PromptDict()
    
    displayMainMenu()
    
    entry = input("Select a menu option: ")
    while entry != "q":
        selection = int(entry)
        while selection not in range(1, 10):
            selection = input("Invalid option.  Select again:")
        
        # Load new prompt archive from JSONL file into prompt directorys
        if selection == 1:
            print("WARNING !!  This will overwrite the current prompt directory; exporting it to a JSONL file first is recommended.")
            proceed = input("Are you sure you would like to proceed (y/n)? ")
            if proceed == "y":
                name = input("Which file would you like to import? (Enter filename without .jsonl) ")
                filepath = "../run_archives/" + name + ".jsonl"
                directory.loadFromJsonl(filepath)
                print("Successfully loaded prompts from " + filepath)
        
        # Query Claude and add prompt to directory
        if selection == 2:
            identifier, query = getIDQuery(directory)
            prompt = promptClaude(identifier, query)
            directory.addPrompt(prompt)
            print("Added prompt to directory")
            print("Directory now has " + str(directory.getSize()) + " prompt(s).")
        
        # Print full list of prompts
        if selection == 3:
            directory.printPrompts()

        # Analyze (right now only compare configs)
        if selection == 4:
            print("Analysis tools:")
            print("1. Compare generated config with original")

            analysis_choice = input("Select an analysis tool: ")

            # Compare generated config with original config
            if analysis_choice == "1":
                og_filepath = input("Enter the path to the original config file: ")
                promptid = input("Enter the prompt ID to analyze: ")
                prompt = directory.findPrompt(promptid)
                if prompt is not None:
                    print("Comparing ... ")
                    differences = compare_configs(og_filepath, prompt)
                    print("Comparison complete.", len(differences), " differences found:")
                    print("------------------")
                    for og_line, gen_line in differences:
                        print(f"Original: {og_line}")
                        print(f"Generated: {gen_line}")
                else:
                    print("Prompt with ID " + promptid + " not found in directory.")

        
        # Export prompt directory to JSONL file
        if selection == 5:
            name = input("Choose name for JSONL file (omit .jsonl in your entry):")
            filename = name + ".jsonl"
            filepath = "../run_archives/" + filename
            # Check if file already exists in run_archives, to avoid overwriting
            directory.exportToJsonl(filepath)
            print("Successfully exported current directory to " + filepath)
        
        # Prints a specific prompt the user specifies
        if selection == 6:
            promptid = input("Enter prompt ID to be printed: ")
            prompt = directory.findPrompt(promptid)
            if prompt is not None:
                prompt.printPrompt(q_size=1000, o_size=1000, e_size=1000)
            else:
                print("Prompt with ID " + promptid + " not found in directory.")

        # Implement diff from a specific prompt, if it exists
        if selection == 7:
            promptid = input("Enter prompt ID to extract diff from and implement: ")
            prompt = directory.findPrompt(promptid)
            if prompt is not None:
                diff = extractDiff(prompt)
                if diff is not None:
                    implementDiff(diff)
                else:
                    print("No unified diff found in output log of prompt with ID " + promptid)
            else:
                print("Prompt with ID " + promptid + " not found in directory.")
        
        # Show main menu again
        displayMainMenu()
        
        entry = input("Select a menu option: ")
    
if __name__ == "__main__":
    main()