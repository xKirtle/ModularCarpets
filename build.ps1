<#
.SYNOPSIS
  Full build: Blender meshes -> Unity AssetBundle -> BepInEx/Jotunn plugin DLL.

.EXAMPLE
  .\build.ps1                  # everything
  .\build.ps1 -SkipBlender     # textures/prefab changes only
  .\build.ps1 -Deploy          # also copy the DLL into the "Carpets Test" r2modman profile
  .\build.ps1 -Package         # also write the Thunderstore zip to dist/
  .\build.ps1 -Release         # build, package, and attach the zip to a draft GitHub release;
                               # publishing the release uploads it to Thunderstore (GitHub Actions)
#>
param(
    [switch]$SkipBlender,
    [switch]$SkipUnity,
    [switch]$Deploy,
    [switch]$Package,
    [switch]$Release,
    # GitHub repository (default: the origin remote): the package's website, and where the store
    # page's images are served from (raw files of branch $Branch, so they must be pushed there).
    [string]$RepoUrl,
    [string]$Branch   = 'main',
    [string]$Git      = "C:\Program Files\Git\cmd\git.exe",
    [string]$GH       = "C:\Program Files\GitHub CLI\gh.exe",
    [string]$Blender  = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
    [string]$Unity    = "C:\Program Files\Unity\Hub\Editor\6000.0.85f2\Editor\Unity.exe",
    [string]$MSBuild  = "C:\Program Files\Microsoft Visual Studio\2022\Community\MSBuild\Current\Bin\MSBuild.exe",
    # Where BepInEx.dll and Jotunn.dll are referenced from at compile time (read-only).
    [string]$BepInEx  = "$env:APPDATA\r2modmanPlus-local\Valheim\profiles\Kirtle Server\BepInEx",
    # Where -Deploy copies the plugin: a dedicated r2modman test profile (BepInEx + Jotunn only).
    [string]$DeployBepInEx = "$env:APPDATA\r2modmanPlus-local\Valheim\profiles\Carpets Test\BepInEx"
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if ($Release) { $Package = $true }
if ($Package) {
    if (-not $RepoUrl) { $RepoUrl = (& $Git -C $root remote get-url origin) -replace '\.git$', '' }
    if ($RepoUrl -notmatch '^https://github\.com/[^/]+/[^/]+$') {
        throw "-Package needs -RepoUrl https://github.com/<owner>/<repo> (got '$RepoUrl')"
    }
}

# Version of the plugin, which is the package's and the release's version.
$pluginSource = Get-Content (Join-Path $root 'CarpetsMod\CarpetsPlugin.cs') -Raw
if ($pluginSource -notmatch 'PluginVersion\s*=\s*"(\d+\.\d+\.\d+)"') { throw 'PluginVersion not found in CarpetsPlugin.cs' }
$version = $Matches[1]

if ($Release) {
    # Release only what is committed and pushed, under a version not released before.
    if (& $Git -C $root status --porcelain) { throw 'Commit or stash your changes before releasing' }
    if ((& $Git -C $root branch --show-current) -ne $Branch) { throw "Release from the $Branch branch" }
    & $Git -C $root fetch -q origin $Branch
    if ((& $Git -C $root rev-parse HEAD) -ne (& $Git -C $root rev-parse "origin/$Branch")) {
        throw "Push $Branch first: the release is made from the pushed commit"
    }
    & $GH release view "v$version" --repo $RepoUrl *> $null
    if ($LASTEXITCODE -eq 0) { throw "Release v$version already exists: bump PluginVersion in CarpetsPlugin.cs" }
    $global:LASTEXITCODE = 0
}
$unityProject = Join-Path $root 'CarpetsUnity'
$logDir = Join-Path $root 'CarpetsUnity\Logs'

function Invoke-Step([string]$name, [scriptblock]$body) {
    Write-Host "==> $name" -ForegroundColor Cyan
    & $body
    if ($LASTEXITCODE) { throw "$name failed (exit code $LASTEXITCODE)" }
}

if (-not $SkipBlender) {
    Invoke-Step 'Blender: generate meshes and textures' {
        & $Blender --background --factory-startup --python-exit-code 1 --python (Join-Path $root 'carpets\make_carpets.py') 2>&1 |
            Where-Object { $_ -match '\[carpets\]|Error|Traceback' }
    }
    & (Join-Path $root 'carpets\label_sheets.ps1')   # README gallery: colour names on the pattern sheets

    # Mirror the generated models: drop shapes that are no longer generated.
    $srcFbx = Join-Path $root 'carpets\export'
    $dstFbx = Join-Path $unityProject 'Assets\Carpets\Models'
    $freshFbx = Get-ChildItem $srcFbx -Filter *.fbx | ForEach-Object Name
    Get-ChildItem $dstFbx -Filter *.fbx | Where-Object { $_.Name -notin $freshFbx } | ForEach-Object {
        Remove-Item $_.FullName, "$($_.FullName).meta" -Force -ErrorAction SilentlyContinue
    }
    Copy-Item (Join-Path $srcFbx '*.fbx') $dstFbx -Force

    # Mirror the generated textures: drop ones whose design/kind no longer exists.
    $srcTex = Join-Path $root 'carpets\export\textures'
    $dstTex = Join-Path $unityProject 'Assets\Carpets\Textures'
    New-Item -ItemType Directory -Force $dstTex | Out-Null
    $fresh = Get-ChildItem $srcTex -Filter *.png | ForEach-Object Name
    Get-ChildItem $dstTex -Filter *.png | Where-Object { $_.Name -notin $fresh } | ForEach-Object {
        Remove-Item $_.FullName, "$($_.FullName).meta" -Force -ErrorAction SilentlyContinue
    }
    Copy-Item (Join-Path $srcTex '*.png') $dstTex -Force
}

if (-not $SkipUnity) {
    Invoke-Step 'Unity: prefabs + AssetBundle' {
        New-Item -ItemType Directory -Force $logDir | Out-Null
        $log = Join-Path $logDir 'carpet_build.log'
        $p = Start-Process $Unity -PassThru -Wait -ArgumentList @(
            '-batchmode', '-nographics', '-quit', '-projectPath', "`"$unityProject`"",
            '-executeMethod', 'Carpets.Editor.CarpetBuilder.Build', '-logFile', "`"$log`"")
        Select-String -Path $log -Pattern '\[Carpets\]|error CS|Exception' | ForEach-Object { $_.Line }
        $global:LASTEXITCODE = $p.ExitCode
    }
}

Invoke-Step 'MSBuild: plugin' {
    & $MSBuild (Join-Path $root 'CarpetsMod\CarpetsMod.csproj') /nologo /v:minimal /p:Configuration=Release "/p:BepInExDir=$BepInEx"
}
$dll = Join-Path $root 'CarpetsMod\bin\Release\ModularCarpets.dll'
Write-Host "Built $dll ($([math]::Round((Get-Item $dll).Length / 1KB)) KiB)" -ForegroundColor Green

if ($Deploy) {
    $target = Join-Path $DeployBepInEx 'plugins\ModularCarpets'
    New-Item -ItemType Directory -Force $target | Out-Null
    Copy-Item $dll $target -Force
    Write-Host "Deployed to $target" -ForegroundColor Green
}

if ($Package) {
    # Thunderstore package: manifest.json, icon.png, README.md (the repository's) at the root, the DLL under plugins/.
    # The version comes from the plugin, so the two can't drift apart. CHANGELOG.md is added by
    # the publish workflow, from the GitHub release notes.
    $store = Join-Path $root 'thunderstore'
    $raw = $RepoUrl -replace '^https://github\.com/', 'https://raw.githubusercontent.com/'
    $raw = "$raw/$Branch"
    $fill = { param($text) $text.Replace('{{VERSION}}', $version).Replace('{{REPO}}', $RepoUrl).Replace('{{RAW}}', $raw) }

    $stage = Join-Path $root 'dist\stage'
    Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force (Join-Path $stage 'plugins') | Out-Null
    $utf8 = New-Object System.Text.UTF8Encoding $false
    $text = & $fill ([IO.File]::ReadAllText((Join-Path $store 'manifest.json')))
    [IO.File]::WriteAllText((Join-Path $stage 'manifest.json'), $text, $utf8)
    # The store page is the repository's README, with relative links made absolute: images from
    # the raw files of $Branch, other files (DEVELOPMENT.md, ...) on GitHub.
    $text = [IO.File]::ReadAllText((Join-Path $root 'README.md'))
    $text = [regex]::Replace($text, '(!\[[^\]]*\])\((?!https?://)([^)]+)\)', "`$1($raw/`$2)")
    $text = [regex]::Replace($text, '(\[[^\]]*\])\((?!https?://|#)([^)]+)\)', "`$1($RepoUrl/blob/$Branch/`$2)")
    [IO.File]::WriteAllText((Join-Path $stage 'README.md'), $text, $utf8)
    $manifest = Get-Content (Join-Path $stage 'manifest.json') -Raw | ConvertFrom-Json
    if ($manifest.description.Length -gt 250) { throw "manifest description is $($manifest.description.Length) characters (max 250)" }
    Add-Type -AssemblyName System.Drawing
    $img = [System.Drawing.Image]::FromFile((Join-Path $store 'icon.png'))
    $size = "$($img.Width)x$($img.Height)"
    $img.Dispose()
    if ($size -ne '256x256') { throw "thunderstore/icon.png is $size (must be 256x256)" }
    Copy-Item (Join-Path $store 'icon.png') $stage
    Copy-Item $dll (Join-Path $stage 'plugins')

    $zip = Join-Path $root "dist\ModularCarpets-$version.zip"
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    # .NET's zip writer uses '/' in entry paths (older Compress-Archive wrote '\', which breaks mod managers)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [IO.Compression.CompressionLevel]::Optimal, $false)
    Remove-Item $stage -Recurse -Force
    Write-Host "Packaged $zip ($([math]::Round((Get-Item $zip).Length / 1KB)) KiB)" -ForegroundColor Green
}

if ($Release) {
    # A draft: write the release notes on GitHub (they become the Thunderstore changelog), then
    # publish it there; the "Publish to Thunderstore" workflow does the rest.
    $url = & $GH release create "v$version" $zip --repo $RepoUrl --draft --target $Branch `
        --title "v$version" --notes ''
    if ($LASTEXITCODE) { throw 'gh release create failed' }
    Write-Host "Draft release: $url" -ForegroundColor Green
    Write-Host 'Write the release notes there and publish it to upload to Thunderstore.' -ForegroundColor Green
}
