#!/bin/sh
# This file is taken from trusted main and run with networking disabled.
set -eu
umask 077
# Candidate code receives no host credentials or state-authorization variables.
unset GH_TOKEN GITHUB_TOKEN E1_STATE_AUTHORIZATION E1_STATE_AUTHORIZATION_SHA256
# The host prepared this receipt from exact Git objects before mounting inputs.
test -s /project/infra/trusted_binding.json
test -d /results && test -w /results
p=/project/infra/pipeline.py
python -B "$p" restore --assets /archives --prepared /tmp/prepared --output /results
python -B "$p" semantics --prepared /tmp/prepared --output /results
python -B "$p" regression --prepared /tmp/prepared --output /results
python -B "$p" integration --output /results
