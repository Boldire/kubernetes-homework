#!/bin/bash
set -e

NAMESPACE="lfrfpq"
RELEASE_NAME="webapp"
CHART_PATH="./helm/webapp"

if ! command -v helm &> /dev/null; then
	echo "Error: helm is not installed"
	exit 1
fi

echo "Deploying '$RELEASE_NAME' with Helm in namespace '$NAMESPACE'..."
helm upgrade --install "$RELEASE_NAME" "$CHART_PATH" \
  --namespace "$NAMESPACE" \
  --create-namespace

echo ""
echo "Helm release status:"
helm status "$RELEASE_NAME" -n "$NAMESPACE"
