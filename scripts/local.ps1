$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $project
try {
    foreach ($folder in '.cache/tmp', '.cache/pip', '.cache/matplotlib') {
        New-Item -ItemType Directory -Force -Path $folder | Out-Null
    }
    $env:TEMP = (Resolve-Path '.cache/tmp').Path
    $env:TMP = $env:TEMP
    $env:TMPDIR = $env:TEMP
    $env:PIP_CACHE_DIR = (Resolve-Path '.cache/pip').Path
    $env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
    $env:MPLCONFIGDIR = (Resolve-Path '.cache/matplotlib').Path
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:PYTHONNOUSERSITE = '1'
    $env:OPENBLAS_NUM_THREADS = '1'
    $env:OMP_NUM_THREADS = '1'
    $env:RAYON_NUM_THREADS = '1'
    $env:QISKIT_PARALLEL = 'FALSE'
    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
    $python = Join-Path $project '.venv-sabo-coa/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        python -B -m venv .venv-sabo-coa
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & $python -B @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
