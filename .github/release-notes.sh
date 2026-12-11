set -euo pipefail

echo "Image: \`$IMAGE:$TAG\` (linux/amd64, linux/arm64)"
echo
echo "Install or upgrade:"
echo
echo '```bash'
echo "git fetch --tags && git checkout $TAG"
echo "FOUNDING_VERSION=$TAG docker compose pull migrate api worker"
echo "FOUNDING_VERSION=$TAG docker compose up -d --no-build --wait"
echo '```'
echo
echo "Live evaluation of the seeded Versions: $EVALS"
echo
for output in reports/*-eval-report/eval-output.txt; do
  [ -f "$output" ] || continue
  echo "### $(basename "$(dirname "$output")")"
  echo
  echo '```'
  cat "$output"
  echo '```'
  echo
done
