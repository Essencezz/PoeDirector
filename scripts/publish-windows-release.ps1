param(
    [Parameter(Mandatory)]
    [ValidatePattern('^app-v[0-9]+\.[0-9]+\.[0-9]+$')]
    [string]$Tag
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$config = Get-Content (Join-Path $root 'src-tauri/tauri.conf.json') -Raw | ConvertFrom-Json
if ($Tag -ne "app-v$($config.version)") { throw 'Tag version must match tauri.conf.json' }
if (-not $env:GH_TOKEN) { throw 'Set GH_TOKEN to a token with Contents write access to the repository.' }

$endpoint = [uri]$config.plugins.updater.endpoints[0]
if ($endpoint.Scheme -ne 'https' -or $endpoint.Host -ne 'github.com' -or
    $endpoint.AbsolutePath -notmatch '^/([^/]+/[^/]+)/releases/latest/download/latest\.json$') {
    throw 'This publishing script requires a GitHub Releases update endpoint.'
}
$repository = $Matches[1]
$targetDir = if ($env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR } else { Join-Path $root 'src-tauri/target' }
$bundle = Join-Path $targetDir 'release/bundle/nsis'
$installers = @(Get-ChildItem $bundle -Filter "*_$($config.version)_x64-setup.exe")
if ($installers.Count -ne 1) { throw 'Expected exactly one x64 installer for the tagged version.' }
$installer = $installers[0]
$signature = "$($installer.FullName).sig"
$feed = Join-Path $bundle 'latest.json'
$archiveName = [uri]::EscapeDataString($installer.Name)
$manifest = @{
    version = $config.version
    pub_date = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    platforms = @{
        'windows-x86_64' = @{
            signature = (Get-Content $signature -Raw).Trim()
            url = "https://github.com/$repository/releases/download/$Tag/$archiveName"
        }
    }
}
if (-not $manifest.platforms.'windows-x86_64'.signature) { throw 'Installer signature is empty.' }
$manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $feed -Encoding utf8NoBOM

$prevErrorAction = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$draft = gh release view $Tag --repo $repository --json isDraft --jq '.isDraft' 2>$null
$viewExit = $LASTEXITCODE
$ErrorActionPreference = $prevErrorAction
if ($viewExit -ne 0) {
    gh release create $Tag --repo $repository --draft --title "PoeDirector $($config.version)" --notes "Windows x64 installer"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} elseif ($draft -ne 'true') {
    throw "Release $Tag is already published. Increment the application version for a new release."
}
gh release upload $Tag $installer.FullName $signature $feed --repo $repository --clobber
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
gh release edit $Tag --repo $repository --draft=false --latest
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
