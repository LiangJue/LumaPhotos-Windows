$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Create the local Python 3.12 environment first. See CONTRIBUTING.md.'
}
function Invoke-LumaBuildStep {
    param([string]$FilePath,[string[]]$StepArguments)
    & $FilePath @StepArguments
    if ($LASTEXITCODE -ne 0) {throw "Build step failed ($LASTEXITCODE) $FilePath $StepArguments"}
}
Invoke-LumaBuildStep -FilePath 'npm.cmd' -StepArguments @('run','build')
Invoke-LumaBuildStep -FilePath $python -StepArguments @('-m','scripts.make_docs')
Invoke-LumaBuildStep -FilePath $python -StepArguments @('-m','pytest','-q','-p','no:cacheprovider','tests')
Invoke-LumaBuildStep -FilePath $python -StepArguments @('-m','scripts.release','--build')

