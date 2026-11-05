#!/usr/bin/env bash
# Delete the lab cluster. Only touches the cluster named by $CLUSTER.
set -euo pipefail
kind delete cluster --name "${CLUSTER:-open-ops-lab}"
