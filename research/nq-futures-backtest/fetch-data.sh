#!/usr/bin/env bash
# Download the raw 1-minute NAS100 data (2005-2020, ~208MB) used by this
# research. Only needed to re-run prep_data.py / the intraday (ORB) tests;
# the daily bars are already committed at data/daily.csv.
set -euo pipefail
DEST="${1:-/tmp/nq-raw}"
git clone --depth 1 --filter=blob:none --sparse \
    https://github.com/FutureSharks/financial-data.git "$DEST"
cd "$DEST"
git sparse-checkout set pyfinancialdata/data/currencies/oanda/NAS100_USD
echo "raw minute csvs: $DEST/pyfinancialdata/data/currencies/oanda/NAS100_USD"
echo "next: python3 prep_data.py --raw <that dir> --out <workdir>"
