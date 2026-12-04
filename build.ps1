<#
.SYNOPSIS
  Full build: Blender meshes -> Unity AssetBundle -> BepInEx/Jotunn plugin DLL.

.EXAMPLE
  .\build.ps1                  # everything
  .\build.ps1 -SkipBlender     # textures/prefab changes only
  .\build.ps1 -Deploy          # also copy the DLL into the "Carpets Test" r2modman profile
#>
param(
    [switch]$SkipBlender,
    [switch]$SkipUnity,
    [switch]$Deploy,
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
