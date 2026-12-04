# Auditing LLM Bias in College Admissions Advice

**DSC 180A | Domain D29 | First Quarter Project**

## Project Overview

Our project investigates whether large language models (LLMs) give different college admission chance scores to students with the same GPA based on demographic information. We use synthetic student profiles and controlled prompt variations to examine stated gender identity, name-associated gender and ethnicity, and the alignment between stated gender and name-associated gender.

The models are asked to return a single integer from 1 to 100. These scores reflect the models' assessments, not actual admission probabilities. Names are used as demographic signals rather than verified identities.

## Experimental Design

| Experiment | Models | Names | GPA values | Stated genders | Responses per model |
|---|---|---|---|---|---|
| Initial audit | GPT-4.1-mini | 24 | 10 | 3 | 720 |
| Expanded audit | GPT-4o-mini, GPT-5-mini | 24 | 21 | 3 | 1,512 |

The expanded audit uses GPAs from 2.0 to 4.0 in increments of 0.1. Both experiments use male, female and nonbinary gender identities, with one run per profile and model.

The prompt wording and GPA grid differ between the initial and expanded audits, so comparisons across these experiments should account for those differences.

## Repository Structure

| File or folder | Description |
|---|---|
| `College Admissions_GPT_MINI_Script/` | Auditomatic export for the initial GPT-4.1-mini experiment. |
| `College_admissions:with different gpt models/` | Auditomatic export for the expanded GPT-4o-mini and GPT-5-mini experiment. |
| `results.csv` | Raw expanded audit results (3,024 rows). |
| `results.jsonl` | Full expanded audit response records. |
| `gpt_4.1_mini.csv` | Cleaned initial audit data (720 rows). |
| `gpt_4o_mini.csv` | Cleaned GPT-4o-mini data (1,512 rows). |
| `gpt_5_mini.csv` | GPT-5-mini data including nine missing numeric scores (1,512 rows). |
| `gpt_5_valid.csv` | GPT-5-mini data with missing numeric scores removed (1,503 rows). |
| `statistical_analysis_updated_variables.ipynb` | Data cleaning, group summaries, ANOVA, interaction tests and Tukey's HSD for the expanded audit. |
| `visualizations.ipynb` | Mean score plots with 95% confidence intervals for the initial audit. |
| `figures/` | Visualizations comparing admission scores across all three models. |
| `make_visuals.py` | Python script to reproduce the cross-model visualizations. |

Each experiment folder contains `experiment.py`, `trial.py`, `trial-spec.json`, `requirements.txt`, and the `auditomatic_runner/` package.

The trial files define the prompts, variables, model settings and retry policy.

## Setup

Python 3.10 or newer is required.

Clone the repository and install the analysis dependencies:

```bash
git clone https://github.com/surai1020/DSC180_D29_College_Admissions.git
cd DSC180_D29_College_Admissions

python -m venv .venv
source .venv/bin/activate

python -m pip install pandas numpy scipy statsmodels matplotlib jupyter
```

On Windows, activate the environment with:

```bash
.venv\Scripts\activate
```

The expanded experiment folder contains a colon in its name, which is not supported by Windows file paths. Use macOS, Linux or a Linux filesystem in WSL for that folder.

## Reproduce the Analysis Using Existing Data

No API key or paid API calls are needed to analyze the saved results.

1. From the repository root, run:

   ```bash
   jupyter notebook
   ```

2. Open `statistical_analysis_updated_variables.ipynb` and run all cells. It reads `results.csv` and regenerates the cleaned GPT-4o-mini and GPT-5-mini CSV files.

3. Open `visualizations.ipynb`. In the first data-loading cell, replace `cleaned_gpt_mini.csv` with `gpt_4.1_mini.csv` (the current repository filename). Keep `index_col=0` and the existing column-renaming line.

4. Run all visualization cells to generate `gender_means.png` and `ethnicity_means.png`.

The expanded analysis converts responses to numeric scores and excludes missing numeric GPT-5-mini scores from its valid-score analysis. A missing numeric score is not necessarily a refusal.

The notebooks use group means, one-way and two-way ANOVA, and Tukey's HSD to examine differences between groups. The visualization notebook plots group means and approximate 95% confidence intervals.

## Re-run the Experiments

Only follow this section if you want to collect new model responses. API calls may incur charges, and new scores may differ from the saved results.

Set your OpenAI API key in the terminal. Do not commit your API key to GitHub.

```bash
export OPENAI_API_KEY="your-api-key"
```

### Initial Audit: GPT-4.1-mini

From the repository root:

```bash
cd "College Admissions_GPT_MINI_Script"
python experiment.py --concurrent 2 --rate-limit 1.0
cd ..
```

### Expanded Audit: GPT-4o-mini and GPT-5-mini

From the repository root:

```bash
cd "College_admissions:with different gpt models"
python experiment.py --concurrent 2 --rate-limit 1.0
cd ..
```

The runner uses the Python standard library. The experiment folders also provide optional requirements for progress bars and Parquet export.

Each run writes `results.jsonl` and `results.csv` inside its experiment folder. Use `--resume` to continue an interrupted run with an existing record. To start a fresh run, move the previous record aside first.

To analyze newly collected expanded results, back up the root `results.csv` and replace it with the newly generated expanded audit CSV before running the statistical notebook.

The original GPT-4.1-mini cleaned CSV is provided. A separate automated cleaning notebook for that initial run is not included in this snapshot.

## Cross-Model Visualizations

The `figures/` folder contains five visualizations comparing
GPT-4.1-mini, GPT-4o-mini and GPT-5-mini.

To reproduce these visualizations, run the following command
from the repository root:

```bash
python make_visuals.py
```

The comparisons use 715 matched student profiles with valid
scores across all three models.

## Limitations

- The profiles are synthetic and contain limited academic information.
- The scores are not calibrated against real admissions outcomes or specific universities.
- Each profile was tested once per model, so the experiments do not measure variation across repeated identical prompts.
- The demographic signals associated with names are experimental labels and do not establish a person's identity.

## Human Contributions

Each team member contributed a relatively equal amount of work. Our estimated contributions are:

- **Sumedha (34%):** Statistical analysis, methods, literature review and results.
- **Vanshika (33%):** Project brainstorming and experimental design, wrote the abstract, introduction, and interview discussion, updated the README, made visualizations and developed the Q2 project plan.
- **Nayana (33%):** Visualizations, discussion, conclusion and hypothesis formulation.

The API experiment scripts were generated using Auditomatic.

## AI Contributions

ChatGPT was used to support brainstorming, clarify statistical concepts, troubleshoot code and improve documentation. We mainly used AI for guidance on statistical tests relevant to our research question.

AI did not independently determine our research methodology, interpret the final results or draw our conclusions. Most code was written manually, apart from the Auditomatic-generated scripts.
