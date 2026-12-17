# Changelog

## 1.1.0 (17 Dec 2026)

- Fix: a x10 or /10 typo on a line that is budgeted well above or below last year could fall outside the fixed 6x-15x band and be reported as "Unusual change vs last year" (Warning) instead of an Error. Found by running the demo over seeds 1-200: seeds 34, 115 and 168 each missed one x10 typo, at 15.4x, 15.2x and 16.5x last year.
- The band is now measured against the line's own usual budget-to-last-year ratio (median of its other months), and is 5x-20x by default. Both limits are in `Settings` (`zero_band_low`, `zero_band_high`).
- New `bench/robustness.py`: runs the demo over many seeds and extra noise levels. Results are in the README.
- New tests for the case above. CI runs tests on Python 3.10, 3.12 and 3.13 and checks that the demo output matches `docs/demo` byte for byte.
- Issue text for zero checks now shows both the ratio to the line's usual level and to last year.

## 1.0.0 (16 Dec 2026)

- First release. Tested on the synthetic sample in docs/demo, with 40 planted errors. Not yet run on live data.
