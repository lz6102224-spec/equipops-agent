param(
    [string]$RagRepoPath = "E:\rag-maintenance-qa",
    [string]$Transport = "streamable-http",
    [int]$Port = 8001,
    [string]$HostAddr = "127.0.0.1"
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$RagPython = Join-Path $RagRepoPath ".venv\Scripts\python.exe"

if (-not (Test-Path $RagPython)) {
    throw "Cannot find Python venv at $RagPython"
}

$env:RAG_REPO_PATH = $RagRepoPath
$env:RAG_BBOX_CACHE_DB = Join-Path $RepoRoot "data\cache\chunk_bboxes.db"
if (-not $env:HF_HUB_OFFLINE) {
    $env:HF_HUB_OFFLINE = "1"
}

Write-Host "[manual_rag] Starting Full RAG MCPServer via $RagPython"
Write-Host "[manual_rag] RAG_REPO_PATH=$env:RAG_REPO_PATH | HF_HUB_OFFLINE=$env:HF_HUB_OFFLINE"
Write-Host "[manual_rag] Transport=$Transport | http://${HostAddr}:${Port}/mcp"

Push-Location $RepoRoot
try {
    & $RagPython -m mcp_servers.manual_rag.server --transport $Transport --host $HostAddr --port $Port
}
finally {
    Pop-Location
}
