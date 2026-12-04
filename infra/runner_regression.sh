#!/bin/sh
# This file is taken from trusted main and run with networking disabled.
set -eu
umask 077
p=/project/infra/pipeline.py
python -B "$p" restore --assets /archives --prepared /tmp/prepared --output /tmp/results
python -B "$p" semantics --prepared /tmp/prepared --output /tmp/results
python -B "$p" regression --prepared /tmp/prepared --output /tmp/results
python -B "$p" integration --output /tmp/results
