param(
    [string]$RepoPath = "d:\workspace\Antigravity",
    [string]$Remote = "gitee"
)

$ErrorActionPreference = "Stop"
Set-Location $RepoPath

if (-not (Test-Path ".git")) {
    Write-Error "$RepoPath is not a git repository."
    exit 1
}

$remoteUrl = git remote get-url $Remote 2>$null
if (-not $remoteUrl) {
    Write-Error "Git remote '$Remote' is not configured. Add it with: git remote add gitee <url>"
    exit 1
}

$branch = git rev-parse --abbrev-ref HEAD
git push $Remote $branch --tags
Write-Output "OK: Major-change backup pushed branch '$branch' and tags to $Remote ($remoteUrl)."
