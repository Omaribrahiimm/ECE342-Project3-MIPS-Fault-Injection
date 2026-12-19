# Running the MARS experiments

Start in this directory. Use a separate copy of the full project when regenerating data. The campaign, analysis and workbook scripts can overwrite their outputs.

## Inspect the recorded campaign

Open [experiment_results.xlsx](experiment_results.xlsx) for the dashboard or [raw_results.csv](raw_results.csv) for the 2,363 runs. The 205 clean runs and 2,158 injections include the D00 pilot. Do not append the pilot file to the full data.

## Reproduce the results

Use Python 3.11, Java 21 and the included MARS 4.5 JAR. Run the following commands from a terminal in this directory.

~~~cmd
python -m pip install numpy matplotlib scipy pandas openpyxl
python run_experiments.py --self-test
python run_campaign_b_2100.py --dry-run
python run_campaign_b_2100.py --seed 42 --min-per-pair 100 --workers 6 --timeout 12 --max-steps 100000
~~~

The dry run checks assembly generation. The next command executes the full campaign. Check the run log for errors before continuing. The recorded campaign has 21 program and target pairs, 100–104 injections per pair and 1,079 injections per bit.

## Regenerate the analysis

These commands can also use the supplied CSV directly. Close Excel before updating the workbook.

~~~cmd
python analyze_and_plot.py --out-dir .
python generate_missing_figs.py --out-dir .
python pareto_overhead.py --stats summary_stats.json --oh-mode macro --out-dir .
python target_sensitivity.py --csv raw_results.csv --out-dir .
python update_excel_from_csv.py
~~~

The commands write analysis outputs here. The [paper figures](../06_IEEE_Paper/figures/) are the separate publication copies. Review new tables and figures before replacing those copies.
