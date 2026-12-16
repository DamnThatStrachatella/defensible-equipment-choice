# Farm Equipment Advisor

An explainable decision-support prototype for choosing agricultural equipment under budget, workload and regional constraints.

![Defensible equipment choice — animated project overview](docs/assets/defensible-equipment-choice.gif)

[Open the animation](docs/assets/defensible-equipment-choice.gif). This is an illustrative overview, not a screen recording or a benchmark. The executable prototype is the local CLI below; it uses deterministic rules and bundled demonstration assumptions, not an LLM or live market quotes. The original GIF is approximately 27 MB and may take time to load.

## Why it exists

The cheapest machine is not necessarily the cheapest way to finish a season. This project translates a farm's area, tasks and budget into fleet requirements, compares financing and ownership costs, and explains why an option is included or rejected.

## Run locally

Python 3.10+; standard library only. From this directory:

~~~sh
python -B -X utf8 advise.py --budget 8000000 --area 120 --goals "пахота,перевозки" --region "Краснодарский край" --city "Краснодар" --json
python -B -X utf8 advise.py --text "бюджет 8 млн, 120 га, пашу и вожу, Краснодарский край" --json
~~~

The existing parser and domain output are Russian. This English packaging does not claim an English-language parser. The first command supplies explicit fields; the second demonstrates free-text extraction.

## Inspect the implementation

- tractor_advisor.py: request validation, workload/power requirements, fleet sizing, financing, ownership costs, ranking and explanations.
- advise.py: CLI with structured inputs or rule-based text parsing.
- data/dataset.json: bundled assumptions and examples used by the engine.
- tests/: behavioral and HTTP-fetch security regressions.
- eval_cases.py: bundled scenario expectations; not an independent evaluation dataset.

The implementation is a deterministic expert system, not an LLM or trained recommendation model. Missing regional evidence lowers confidence rather than becoming a fabricated estimate. Fleet cost is counted in the budget and ownership calculation.

## Verify

~~~sh
python -B -X utf8 -m unittest discover -s tests -t . -v
python -B -X utf8 eval_cases.py
~~~

The checks establish implementation contracts, not independent agricultural validity. CI runs the unit tests and bundled scenarios on Python 3.10/3.12, on Linux and Windows. It also checks critical Python errors with Ruff and medium/high-severity findings with Bandit; this is not a full style audit or an exhaustive security proof.

## Data and boundaries

Treat bundled prices, financing rates, reliability and regional service scores as demonstration assumptions, not current market quotes or validated agricultural advice. No claim of independent agronomic calibration or investment returns is made. Inspect the inputs and vary assumptions before drawing conclusions.

The optional collect.py / ingest/ code is separate from the decision path. It can access configured public sources only when explicitly run; normal advice does not fetch the web. Collected results do not automatically update the engine dataset. Download caches, collected catalog outputs and local provenance logs are deliberately not packaged. Do not enable collection without checking source permissions and configuration.

This is a local CLI prototype, not a hosted service. [Security and publication boundaries](SECURITY.md).
