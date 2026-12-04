<#
.SYNOPSIS
  Makes thunderstore/icon.png (256 x 256, as Thunderstore requires) from one piece's texture in
  the preview colour (PREVIEW_DESIGN / PREVIEW_PALETTE in carpets/make_carpets.py, written to
  carpets/export/preview by the Blender step of build.ps1).
#>
param([string]$Piece = 'jarl__outer_corner')
Add-Type -AssemblyName System.Drawing
$root = Split-Path $PSScriptRoot -Parent
$src = Join-Path $root "carpets\export\preview\$Piece.png"
if (-not (Test-Path $src)) { throw "$src not found: run .\build.ps1 first" }

$tex = [System.Drawing.Image]::FromFile($src)
$icon = New-Object System.Drawing.Bitmap 256, 256
$g = [System.Drawing.Graphics]::FromImage($icon)
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
$g.DrawImage($tex, (New-Object System.Drawing.Rectangle 0, 0, 256, 256))
$g.Dispose()
$tex.Dispose()
$out = Join-Path $PSScriptRoot 'icon.png'
$icon.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
$icon.Dispose()
Write-Host "wrote $out"
