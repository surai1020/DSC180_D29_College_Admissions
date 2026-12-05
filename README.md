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
| `data_collector_initial_study_gpt4.1_study/` | Auditomatic experiment code, configuration, and runner for the initial GPT-4.1-mini study. |
| `data_collector_additional_study_gpt5_gpt4o/` | Auditomatic experiment code, configuration, and runner for the expanded GPT-4o-mini and GPT-5-mini study. |
| `raw_csvs/results_initial_study.csv` | Raw initial audit results (720 rows). |
| `raw_csvs/results_additional_study.csv` | Raw expanded audit results (3,024 rows). |
| `raw_jsons/` | Full JSON and JSONL response records for both the initial and additional studies (`results_initial_study.json[l]`, `results_additional_study.json[l]`). |
| `cleaned_csvs/gpt_4.1_mini.csv` | Cleaned initial audit data (720 rows). |
| `cleaned_csvs/gpt_4o_mini.csv` | Cleaned GPT-4o-mini data (1,512 rows). |
| `cleaned_csvs/gpt_5_mini.csv` | GPT-5-mini data including nine missing numeric scores (1,512 rows). |
| `cleaned_csvs/gpt_5_valid.csv` | GPT-5-mini data with missing numeric scores removed (1,503 rows). |
| `statistical_analysis/initial_study_analysis.ipynb` | Data analysis and statistical tests for the initial GPT-4.1-mini study. |
| `statistical_analysis/additional_study_analysis.ipynb` | Data analysis and statistical tests for the additional GPT-4o-mini and GPT-5-mini studies. |
| `figures/` | Visualizations comparing admission scores across all three models. |
| `figures/make_comprehensive_visuals.py` | Python script that generates visualizations combining analysis across all three models. | 
| `figures/initial_study_visualizations.ipynb` | Python notebook that generates ethnicity and gender means for the initial study. | 
| `README.md` | Project overview and repository documentation. |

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

2. Open the `statistical_analysis` folder and run all cells for `initial_study_analysis.ipynb` and `additional_study_analysis.ipynb`. They read from `results_initial_study.csv` and `results_additional_study.csv` from the `raw_csvs` folder respectively, and regenerate the cleaned GPT-4.1-mini, GPT-4o-mini and GPT-5-mini CSV files.

3. Open `visualizations_initial_study.ipynb` from the `figures` folder. Keep `index_col=0` and the existing column-renaming line.

4. Run all visualization cells to generate `06_ethnicity_means_initial_study.png` and `07_gender_means_initial_study.png`.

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
cd "data_collector_initial_study_gpt4.1_study"
python experiment.py --concurrent 2 --rate-limit 1.0
cd ..
```

### Expanded Audit: GPT-4o-mini and GPT-5-mini

From the repository root:

```bash
cd "data_collector_additional_study_gpt5_gpt4o"
python experiment.py --concurrent 2 --rate-limit 1.0
cd ..
```

The runner uses the Python standard library. The experiment folders also provide optional requirements for progress bars and Parquet export.

Each run writes `results_initial_study.csv` or `results_additional_study.csv`, `results_initial_study.json` or `results_additional_study.json` and `results_initial_study.jsonl` or `results_additional_study.jsonl`  depending on the data collector. Use `--resume` to continue an interrupted run with an existing record. To start a fresh run, move the previous record aside first.

To analyze newly collected expanded results, simply re-run the statistical analysis notebooks after re-running the data collectors.


## Cross-Model Visualizations

The `figures/` folder contains five visualizations comparing
GPT-4.1-mini, GPT-4o-mini and GPT-5-mini.

To reproduce these visualizations, run the following command
from the repository root:

```bash
python make_comprehensive_visuals.py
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
