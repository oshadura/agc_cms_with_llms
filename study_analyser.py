import json
import matplotlib.pyplot as plt
import os
import sys

# Welcome to the Study Analyser
# This script contains methods to analyze the studies conducted by the study manager.
# It looks at the data outputted to the .json file for each trial and compares the outputs of different trials

# study to analyse, e.g. "cms_agc_iter0001"; pass it as the first command-line argument
study_name = sys.argv[1] if len(sys.argv) > 1 else "cms_agc_iter0001"

# This method will read the .json files across all trials in a given study
# returns a dict with the keys being the trial name and the values being the parameters of the chosen name
def extract_pars(study_name, par_name):
    pars = {}
    # Enter directory for this study
    study_dir = f"../generated_files/{study_name}"
    # Check if the study directory exists
    if not os.path.exists(study_dir):
        print(f"Study directory '{study_dir}' does not exist.")
        return pars
    # List all subdirectories in the study directory
    trial_dirs = [d for d in os.listdir(study_dir) if os.path.isdir(os.path.join(study_dir, d))]
    # Iterate through each trial directory
    for trial_dir in trial_dirs:
        trial_path = os.path.join(study_dir, trial_dir)
        json_file_path = os.path.join(trial_path, "results.json")
        # Check if the JSON file exists
        if os.path.exists(json_file_path):
            with open(json_file_path, 'r') as f:
                data = json.load(f)
                # Check if the parameter exists in the JSON data
                if par_name in data:
                    pars[trial_dir] = data[par_name]
                else:
                    print(f"Parameter '{par_name}' not found in {json_file_path}.")
        else:
            print(f"JSON file '{json_file_path}' does not exist.")
    return pars

# Plot the value of a parameter WITH error bars, across all trials in a given study
def plot_par_err(pars, errs, par_name):
    trials = list(pars.keys())
    values = [pars[trial] for trial in trials]
    errors = [errs[trial] for trial in trials]
    print(f"Plotting {par_name} ....")

    plt.errorbar(trials, values, yerr=errors, fmt='o', ecolor='r', capthick=2)
    plt.title(f"{par_name} across trials")
    plt.xlabel("Trials")
    plt.ylabel(par_name)
    plt.xticks(rotation=45)
    plt.tight_layout()
    plt.show()

    # export plot to file in the analyser_plots directory (don't worry it already exists)
    plot_dir = f"../analyser_plots"
    if not os.path.exists(plot_dir):
        os.makedirs(plot_dir)
    plot_file_path = os.path.join(plot_dir, f"{study_name}_{par_name}.pdf")
    plt.savefig(plot_file_path)
    print(f"Saved plot of {par_name} as {plot_file_path}.")


def main():
    poi_vals = extract_pars(study_name, "poi_val")
    poi_errs = extract_pars(study_name, "poi_err")
    plot_par_err(poi_vals, poi_errs, "ttbar_norm")

if __name__ == "__main__":
    main()
