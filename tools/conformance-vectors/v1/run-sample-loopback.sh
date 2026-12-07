#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
task_dir="$(mktemp -d)"
pack_abstractions_pid=''
pack_sample_pid=''
cleanup() {
    local pid
    trap '' INT TERM
    for pid in "$pack_abstractions_pid" "$pack_sample_pid"; do
        if [[ -n "$pid" ]]; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
    for pid in "$pack_abstractions_pid" "$pack_sample_pid"; do
        if [[ -n "$pid" ]]; then
            wait "$pid" 2>/dev/null || true
        fi
    done
    rm -rf "$task_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
cd "$repo_root"

artifact_dir="$task_dir/feed"
mkdir -p "$artifact_dir"
dotnet pack src/Hexalith.McpCli.Abstractions/Hexalith.McpCli.Abstractions.csproj \
    --configuration Release --no-build --no-restore -p:Version=1.0.0 \
    -p:NuspecOutputPath="$task_dir/nuspec/abstractions" --output "$artifact_dir" &
pack_abstractions_pid=$!
dotnet pack tests/Hexalith.McpCli.Sample.Contracts/Hexalith.McpCli.Sample.Contracts.csproj \
    --configuration Release --no-build --no-restore -p:IsPackable=true -p:Version=1.0.0 \
    -p:NuspecOutputPath="$task_dir/nuspec/sample" --output "$artifact_dir" &
pack_sample_pid=$!
pack_abstractions_status=0
pack_sample_status=0
wait "$pack_abstractions_pid" || pack_abstractions_status=$?
pack_abstractions_pid=''
wait "$pack_sample_pid" || pack_sample_status=$?
pack_sample_pid=''
((pack_abstractions_status == 0)) || exit "$pack_abstractions_status"
((pack_sample_status == 0)) || exit "$pack_sample_status"

# Compile only this distinct sample-mode fixture. Its copied sources, outputs
# and package cache cannot change the shared production host or its assets.
fixture_root="$task_dir/sample"
python3 tools/conformance-vectors/v1/prepare_sample_fixture.py "$repo_root" "$fixture_root"
host_project="$fixture_root/tests/Hexalith.McpCli.ConformanceHost/Hexalith.McpCli.ConformanceHost.csproj"
python3 tools/conformance-vectors/v1/verify_artifact.py \
    --nuget-fallback-overlay "$task_dir/packages-fallback" "$artifact_dir" > "$task_dir/fallback"
IFS= read -r -d '' fallback < "$task_dir/fallback" || test -n "$fallback"
fallback=${fallback%$'\n'}

NUGET_PACKAGES="$task_dir/packages" RestorePackagesPath="$task_dir/packages" \
    NUGET_FALLBACK_PACKAGES="$fallback" RestoreFallbackFolders="$fallback" \
    RestoreAdditionalProjectFallbackFolders="" \
    dotnet restore "$host_project" -p:ConformanceProduction=false -p:RestoreAdditionalProjectSources="$artifact_dir"
NUGET_PACKAGES="$task_dir/packages" RestorePackagesPath="$task_dir/packages" \
    NUGET_FALLBACK_PACKAGES="$fallback" RestoreFallbackFolders="$fallback" \
    RestoreAdditionalProjectFallbackFolders="" \
    dotnet build "$host_project" --configuration Release --no-restore -warnaserror -p:ConformanceProduction=false

artifact="$artifact_dir/Hexalith.McpCli.Sample.Contracts.1.0.0.nupkg"
vectors=(tools/conformance-vectors/v1/sample-command.json
         tools/conformance-vectors/v1/sample-query.json
         tools/conformance-vectors/v1/sample-rename.json)
python3 tools/conformance-vectors/v1/validate.py \
    --artifact "$artifact" \
    --expected-package-id Hexalith.McpCli.Sample.Contracts \
    --expected-package-version 1.0.0 "${vectors[@]}"
python3 tools/conformance-vectors/v1/run_loopback.py \
    --host "$fixture_root/tests/Hexalith.McpCli.ConformanceHost/bin/Release/net11.0/Hexalith.McpCli.ConformanceHost.dll" \
    --artifact "$artifact" \
    --expected-package-id Hexalith.McpCli.Sample.Contracts \
    --expected-package-version 1.0.0 "${vectors[@]}"
python3 tools/conformance-vectors/v1/run_packaged_process_fixture.py --artifact "$artifact"
