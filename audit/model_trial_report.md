# Isolated Blind Model Trial Report

## Protocol

This trial ran an independent external AI model (`gpt-6.3-astra` via OpenAI Codex CLI `--json`) inside a physically isolated clean-room workspace containing only the starter source tree and task environment. Hidden tests, solutions, checkpoints, and audit files were absent during every model turn and were never shown or applied to the trial workspace.

## Measured Results

| Step | Stage | Model | Input / Output Tokens (API Metered) | Wall Time | Outcome |
| ---: | :--- | :--- | :--- | ---: | :--- |
| 1 | blind_model_attempt_m1 | gpt-6.3-astra | 20030 / 897 | 21.657 s | edited 1 file(s) |
| 2 | blind_model_attempt_m2 | gpt-6.3-astra | 17851 / 1346 | 30.944 s | edited 1 file(s) |
| 3 | blind_model_attempt_m3 | gpt-6.3-astra | 17160 / 46 | 5.223 s | edited 0 file(s) |
| 4 | blind_model_attempt_m4 | gpt-6.3-astra | 18292 / 1396 | 32.743 s | edited 1 file(s) |
| 5 | blind_model_live_grading | gpt-6.3-astra (cumulative clean-room diff) | 0 / 0 | 27.014 s | exit 1; Ran 60 tests in 1.347s | FAILED (failures=6) |

## Calibration Summary

- Total API-metered tokens consumed: `73333` input tokens, `3685` output tokens.
- Distinct files modified autonomously by the blind model: `3` (`environment/app/dispatch_api.py, environment/app/fare_reconciler.py, environment/app/gps_ingestor.py`).
- Complete unified diff preserved in `audit/model_trial_diff.patch` (`14395` bytes), verified clean with `git apply --check`.
- Final blind model live grading outcome: `exit 1` (`exit 1; Ran 60 tests in 1.347s | FAILED (failures=6)`).
