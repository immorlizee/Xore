param(
    [string]$RepoPath = "d:\workspace\Antigravity",
    [string]$Remote = "origin",
    [string]$CommitMessage = "chore: automated periodic sync to GitHub"
)

$ErrorActionPreference = "Stop"
$Env:GIT_TERMINAL_PROMPT = "0"
$Env:GCM_INTERACTIVE = "never"
Set-Location $RepoPath

if (-not (Test-Path ".git")) {
    Write-Output "SKIP: $RepoPath is not a git repository yet."
    exit 0
}

$remotes = git remote
if (-not ($remotes -contains $Remote)) {
    Write-Output "SKIP: Git remote '$Remote' is not configured."
    exit 0
}
$remoteUrl = git remote get-url $Remote

$status = git status --porcelain
if ($status) {
    git add -A
    git commit -m "$CommitMessage ($(Get-Date -Format 'yyyy-MM-dd HH:mm'))"
}

$branch = git rev-parse --abbrev-ref HEAD
git push $Remote $branch
Write-Output "OK: Synced branch '$branch' to $Remote ($remoteUrl)."
