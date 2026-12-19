<#
Publishes a new version to GitHub Releases. Everyone's app sees it on next launch.

  .\release.ps1 -Version 1.1.0 -Notes "Added a hotkey for switching"

Steps: sets APP_VERSION in riot_switcher.py, builds the exe, self-tests it,
commits and pushes the source, then uploads the exe as release v<Version>
to the repo named in GITHUB_REPO.
Needs git and the GitHub CLI (gh), signed in with `gh auth login`.
#>
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$Notes = "",
    [string]$CommitTrailer = ""   # optional extra last paragraph for the release commit
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Version must look like 1.2.3" }
if (-not $Notes) { $Notes = "Version $Version" }

$gh = (Get-Command gh -ErrorAction SilentlyContinue).Source
if (-not $gh) { $gh = "$env:ProgramFiles\GitHub CLI\gh.exe" }
if (-not (Test-Path $gh)) { throw "GitHub CLI not found. Install it: winget install -e --id GitHub.cli" }

$src = Get-Content riot_switcher.py -Raw -Encoding UTF8
if ($src -notmatch 'GITHUB_REPO = "([^"]+)"') { throw "GITHUB_REPO is not set in riot_switcher.py" }
$repo = $Matches[1]

# 1. bump the version in the code
$src = $src -replace 'APP_VERSION = "[^"]*"', "APP_VERSION = `"$Version`""
[IO.File]::WriteAllText("$PSScriptRoot\riot_switcher.py", $src, (New-Object Text.UTF8Encoding $false))

# 2. build
cmd /c "`"$PSScriptRoot\build.bat`""
if ($LASTEXITCODE -ne 0) { throw "Build failed" }

# 3. self-test the exe
$out = Join-Path $env:TEMP "ras_selftest.txt"
Remove-Item $out -ErrorAction SilentlyContinue
Start-Process .\RiotAccountSwitcher.exe -ArgumentList "--selftest", "`"$out`"" -Wait
$result = Get-Content $out -Raw
Write-Host $result
if ($result -notmatch "(?m)^OK") { throw "Self-test failed - not releasing" }

# 4. commit + push the source so the release tag points at the code it was built from
$git = (Get-Command git -ErrorAction SilentlyContinue).Source
if (-not $git) { $git = "$env:ProgramFiles\Git\cmd\git.exe" }
if (-not (Test-Path $git)) { throw "Git not found. Install it: winget install -e --id Git.Git" }
& $git add -A
& $git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    $msg = @("-m", "Release v$Version", "-m", $Notes)
    if ($CommitTrailer) { $msg += @("-m", $CommitTrailer) }
    & $git commit @msg
    if ($LASTEXITCODE -ne 0) { throw "git commit failed" }
}
& $git push origin HEAD
if ($LASTEXITCODE -ne 0) { throw "git push failed" }
$commit = (& $git rev-parse HEAD).Trim()

# 5. publish
& $gh release create "v$Version" RiotAccountSwitcher.exe --repo $repo --title "v$Version" --notes $Notes --target $commit
if ($LASTEXITCODE -ne 0) { throw "Upload to GitHub failed" }
Write-Host "Released v$Version - https://github.com/$repo/releases/latest"
