[CmdletBinding()]
param(
    [string]$Sunbird = (Join-Path $env:LOCALAPPDATA 'DiscordPhoenix\sunbird'),
    [string]$App = (Join-Path $env:LOCALAPPDATA 'DiscordPhoenix\app'),
    [switch]$CheckOnly,
    [switch]$Rollback
)
$ErrorActionPreference = 'Stop'
$target = Join-Path $Sunbird 'plugins\volume-booster.js'
$backup = Join-Path $Sunbird 'volume-booster-backups'
$source = Join-Path $PSScriptRoot 'plugins\volume-booster.js'
function Get-VolumeHash([string]$Path) {
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
if (!(Test-Path -LiteralPath $Sunbird -PathType Container)) {throw 'Sunbird folder not found.'}
if ($Rollback) {
    $previous = Get-ChildItem -LiteralPath $backup -File -Filter '*.js.bak' |
        Sort-Object Name -Descending | Select-Object -First 1
    if (!$previous) {throw 'No previous version.'}
    if ((Get-VolumeHash $target) -ne (Get-VolumeHash $source)) {throw 'Plugin changed after installation. Review the backup manually.'}
    if (!$CheckOnly) {
        [IO.File]::Copy($previous.FullName,$target,$true)
        Write-Output 'Previous JS restored. Restart Discord through Sunbird.'
    }
    return
}
$appHash = Get-VolumeHash (Join-Path $App 'Discord.exe')
$mediaHash = Get-VolumeHash (Join-Path $App 'discord_media_core.dll')
$known = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'supported.json') | ConvertFrom-Json
$pair = $known | Where-Object { $_.app -eq $appHash -and $_.media -eq $mediaHash }
if (!$pair) {throw 'Unsupported Discord files. No changes were made.'}
$code = Get-Content -Raw -LiteralPath $source
if ($code -notmatch 'const HASH = "([0-9a-f]{64})"') {throw 'Missing DLL hash.'}
$sha = $Matches[1]
$dll = Join-Path $PSScriptRoot "native\$sha.dll"
$installed = Join-Path $Sunbird "native\$sha.dll"
if ((Get-VolumeHash $dll) -ne $sha) {throw 'Corrupt DLL.'}
if ((Test-Path -LiteralPath $installed) -and (Get-VolumeHash $installed) -ne $sha) {
    throw 'Existing native file differs. No changes were made.'
}
Write-Output "Compatible Discord $($pair.version), native SHA256 $sha"
if ($CheckOnly) {return}
foreach ($subdir in 'plugins','native') {
    [void][IO.Directory]::CreateDirectory((Join-Path $Sunbird $subdir))
}
if (!(Test-Path -LiteralPath $installed)) { [IO.File]::Copy($dll,$installed,$false) }
if ((Get-VolumeHash $installed) -ne $sha) {throw 'Native copy failed.'}
$tmp = Join-Path $Sunbird ("volume-booster-" + [guid]::NewGuid().ToString('N') + ".tmp")
try {
    [IO.File]::Copy($source,$tmp,$false)
    if (Test-Path -LiteralPath $target) {
        if ((Get-VolumeHash $target) -eq (Get-VolumeHash $source)) {Write-Output 'Already installed.'; return}
        [void][IO.Directory]::CreateDirectory($backup)
        $bak = Join-Path $backup ((Get-Date -Format 'yyyyMMdd-HHmmss-fff')+'.js.bak')
        [IO.File]::Replace($tmp,$target,$bak)
        Write-Output "Backup: $bak"
    } else { [IO.File]::Move($tmp,$target) }
} finally {
    if (Test-Path -LiteralPath $tmp) {Remove-Item -LiteralPath $tmp}
}
if ((Get-VolumeHash $target) -ne (Get-VolumeHash $source)) {throw 'JS verification failed.'}
Write-Output 'Installed. Restart Discord through Sunbird, enable volume-booster and review the native permission dialog.'
