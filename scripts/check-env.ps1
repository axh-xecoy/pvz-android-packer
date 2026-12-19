# Check the same toolchain used by pack-game.py, without building.
param([switch]$CustomId)
$ErrorActionPreference = 'Stop'
$options = @()
if ($CustomId) { $options += '--custom-id' }
& python -B (Join-Path $PSScriptRoot 'pack_android.py') @options
exit $LASTEXITCODE
