# ECE342 — Project 3, Option 2

## Bit 0 vs. Bit 31 Fault Propagation and Software Fault Tolerance in MIPS

- **University** — Nile University, Giza, Egypt
- **Department** — Computer Engineering
- **Course** — ECE342 Computer Organization
- **Semester** — Fall 2026
- **Instructor / TA** — Eng. Salma Moustafa
- **Submission deadline** — Saturday, December 19, 2026
- **GitHub repository** — [ECE342 Project 3 on GitHub](https://github.com/Omaribrahiimm/ECE342-Project3-MIPS-Fault-Injection)

## 1. Project Overview

This project evaluates how single-bit faults at Bit 0 (LSB) and Bit 31 (MSB) affect four MIPS32 benchmarks in MARS 4.5. The study compares three software-implemented hardware fault-tolerance (SIHFT) techniques and reports fault outcomes, detection rates, and dynamic instruction overhead.

- **Redundancy (EDDI)** — Redundant computation with result comparison.
- **ABFT Checksum** — Algorithm-based fault tolerance using arithmetic invariants.
- **Pointer Validation** — Software checks for valid memory addresses.

### Benchmarks

| Program | D00 Dynamic Instructions | Applicable Protections |
|---|---:|---|
| `bubble_sort.asm` | 206 | Redundancy, Pointer Validation |
| `fibonacci.asm` | 148 | Redundancy |
| `matrix_multiplication.asm` | 1,469 | Redundancy, ABFT Checksum, Pointer Validation |
| `array_checksum.asm` | 65 | Redundancy, ABFT Checksum, Pointer Validation |
| **Total** | **1,888** | |

The D00 baseline instruction mix is 984 R-type, 767 I-type, and 137 J-type instructions.

## 2. Team Members and Responsibilities

| Member | Full Name | Student ID | Share | Responsibilities |
|---|---|---|---:|---|
| M1 | Jana Ezzat | 241002296 | 20% | Bubble Sort, Fibonacci, and baseline testing |
| M2 | Omar Mohamed Ibrahim Mohamed | 241001128 | 20% | Matrix Multiplication, Array Checksum, baseline testing, coordination, analytical expectations, and IEEE paper |
| M3 | Mohamed Mostafa | 241001272 | 20% | Python automation, Excel, statistical analysis, figures, and QA |
| M4 | Ali Ahmed | 241000974 | 20% | Fault-injection framework and fault-model documentation |
| M5 | Khaled Salem | 241000608 | 20% | Software fault protection and overhead evaluation |

[Team Responsibilities](05_Documentation/Team_Responsibilities.docx) records the contributions and sign-off information for all five members.

## 3. Experimental Summary

| Measurement | Value |
|---|---:|
| Total executions | 2,363 |
| Fault-injected executions | 2,158 |
| Clean baseline executions | 68 |
| Clean protected executions | 137 |
| Total clean executions | 205 |
| Bit 0 fault-injected executions | 1,079 |
| Bit 31 fault-injected executions | 1,079 |
| Program–target pairs | 21 |
| Fault-injected executions per program–target pair | 100–104 |
| Clean false-positive alerts | 0 |
| Non-OK records | 0 |
| Random seed | 42 |

Each injected run flips one bit using XOR at the first execution of the selected site (`occurrence_k = 1`). The masks are `0x00000001` for Bit 0 and `0x80000000` for Bit 31. The campaign varies input datasets while keeping injection timing fixed.

The 142 D00 pilot injections are already included in the 2,158 injections. Do not append the pilot CSV to the full results.

### Outcome Categories

- **Masked** — The run finished with the expected output and no fault alert.
- **Detected** — A protection reported a fault.
- **SDC** — Silent data corruption. The run finished without a fault alert and produced an incorrect or missing result.
- **Crash** — The run ended with a runtime exception or simulator error.
- **Hang** — The run reached the configured execution limit or timeout.

### Bit-Position Comparison

| Outcome | Bit 0 | Bit 31 |
|---|---:|---:|
| Masked | 15.8% | 3.1% |
| Detected | 35.1% | 40.2% |
| SDC | 23.7% | 16.4% |
| Crash | 25.4% | 29.1% |
| Hang | 0.0% | 11.2% |

Each column summarizes 1,079 fault-injected runs. Percentages are rounded to one decimal place.

### Protection Summary

| Protection | Detection | SDC | Macro Instruction Overhead |
|---|---:|---:|---:|
| Unprotected | 0.00% | 36.36% | 0.00% |
| Redundancy | 72.43% | 7.48% | 93.65% |
| ABFT Checksum | 48.40% | 0.00% | 62.63% |
| Pointer Validation | 34.85% | 27.80% | 47.07% |

Macro instruction overhead gives equal weight to each program covered by the protection. The protection schemes cover different sets of benchmarks.

## 4. Repository Structure

The tree shows the main files after extraction. On GitHub, the pilot files are distributed as `02_Fault_Injection.zip`. If the folder is missing, extract the archive at the project root so the 142 assembly files sit directly inside `02_Fault_Injection/`.

```text
ECE342_Project3_Option2/
├── README.md
├── 01_Baseline/
│   ├── bubble_sort.asm
│   ├── fibonacci.asm
│   ├── matrix_multiplication.asm
│   ├── array_checksum.asm
│   ├── JANA/
│   │   ├── bubble_sort_MARS.png
│   │   └── fibonacci_MARS.png
│   └── OMAR/
│       ├── matrix_multiplication_MARS.png
│       └── array_checksum_MARS.png
├── 02_Fault_Injection/                  # 142 D00 pilot ASM variants
├── 03_Protections/                      # 9 protected ASM variants
├── 04_Automation_and_Data/
│   ├── README.md
│   ├── generate_fi.py
│   ├── run_experiments.py
│   ├── run_campaign_b_2100.py
│   ├── analyze_and_plot.py
│   ├── generate_missing_figs.py
│   ├── pareto_overhead.py
│   ├── target_sensitivity.py
│   ├── update_excel_from_csv.py
│   ├── Mars4_5.jar
│   ├── golden_outputs.json
│   ├── raw_results.csv
│   ├── raw_results_pilot142.csv
│   ├── campaign_manifest.csv
│   ├── experiment_results.xlsx
│   ├── summary_stats.json
│   ├── latex_tables.tex
│   ├── pareto_summary.csv
│   ├── pareto_table.tex
│   ├── target_sensitivity.json
│   └── target_sensitivity_table.tex
├── 05_Documentation/
│   ├── README.md
│   ├── Team_Responsibilities.docx
│   └── Team_Detailed_Contributions.txt
├── 06_IEEE_Paper/
│   ├── main.tex
│   ├── references.bib
│   ├── latex_tables.tex
│   ├── figures/
│   └── ECE342_Project3_Option2_Paper.pdf
├── 07_Video_Demonstration/
│   └── ECE342_MARS_Screen_Recording.mp4
└── Presentation/
```

### Reproducing the Experiments

Use a separate copy of the project because the scripts can overwrite recorded results. With Python 3.11 and Java 21 installed, run these commands from the project root in Windows Command Prompt.

```cmd
cd 04_Automation_and_Data
python -m pip install numpy matplotlib scipy pandas openpyxl
python run_experiments.py --self-test
python run_campaign_b_2100.py --dry-run
```

The dry run checks assembly generation. To execute the full campaign, continue in the same terminal.

```cmd
python run_campaign_b_2100.py --seed 42 --min-per-pair 100 --workers 6 --timeout 12 --max-steps 100000
```

The [automation guide](04_Automation_and_Data/README.md) explains how to regenerate the figures, tables, and workbook from the supplied CSV.

## 5. Data and Supporting Documentation

[Watch the experiment](07_Video_Demonstration/ECE342_MARS_Screen_Recording.mp4). Omar recorded the MARS runs and Excel results. English captions explain each outcome.

- [Full campaign results](04_Automation_and_Data/raw_results.csv) — All 2,363 recorded executions.
- [Campaign manifest](04_Automation_and_Data/campaign_manifest.csv) — Experimental conditions for the recorded runs.
- [Experimental workbook](04_Automation_and_Data/experiment_results.xlsx) — Raw results, baseline reference outputs, outcome summaries, analytical comparisons, and QA checklist.
- [Statistical summary](04_Automation_and_Data/summary_stats.json) — Derived statistics for the campaign.
- [Detailed team contributions](05_Documentation/Team_Detailed_Contributions.txt) — Individual tasks and deliverables.

### Baseline Test Screenshots from MARS 4.5

| Team Member | Benchmark | Screenshot |
|---|---|---|
| Jana Ezzat | Bubble Sort | [Bubble Sort test](01_Baseline/JANA/bubble_sort_MARS.png) |
| Jana Ezzat | Fibonacci | [Fibonacci test](01_Baseline/JANA/fibonacci_MARS.png) |
| Omar Mohamed Ibrahim Mohamed | Matrix Multiplication | [Matrix Multiplication test](01_Baseline/OMAR/matrix_multiplication_MARS.png) |
| Omar Mohamed Ibrahim Mohamed | Array Checksum | [Array Checksum test](01_Baseline/OMAR/array_checksum_MARS.png) |

## 6. IEEE Paper

The [IEEE paper](06_IEEE_Paper/ECE342_Project3_Option2_Paper.pdf) is six pages in IEEE double-column conference format and contains 16 references. The LaTeX source, bibliography, tables, and figures are in `06_IEEE_Paper/`.

## 7. Academic Integrity and AI-Assistance Disclosure

The student team developed and tested the MIPS benchmarks, ran the MARS 4.5 experiments, and reviewed the recorded results. AI assistance supported debugging Python scripts, checking spreadsheet formulas and statistical rounding, formatting LaTeX and project documents, and editing prose. AI assistance also supported editing the team’s screen recording and preparing English captions. The team reviewed the AI suggestions and takes responsibility for the final analysis, conclusions, and submitted materials.

## 8. Individual Submission

Each member must upload the complete project to LMS by 11:59 PM on Saturday, December 19, 2026, and save the submission confirmation.
