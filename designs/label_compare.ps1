<#
.SYNOPSIS
  Labels carpets/preview_compare.png (written by designs/compare_patterns.py): pattern names
  down the left, colour names along the top. Layout comes from carpets/preview_compare.txt.
#>
Add-Type -AssemblyName System.Drawing
$dir = Join-Path (Split-Path $PSScriptRoot -Parent) 'carpets'
$meta = Get-Content (Join-Path $dir 'preview_compare.txt') -Encoding UTF8
$left, $top, $gap, $cw, $ch = $meta[0] -split ' ' | ForEach-Object { [int]$_ }
$rows, $cols = ($meta[1] -split '\|'), ($meta[2] -split '\|')

$path = Join-Path $dir 'preview_compare.png'
$src = [System.Drawing.Image]::FromFile($path)
$bmp = New-Object System.Drawing.Bitmap $src
$src.Dispose()
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$font = New-Object System.Drawing.Font 'Segoe UI', 15, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
for ($j = 0; $j -lt $cols.Count; $j++) { $g.DrawString($cols[$j], $font, [System.Drawing.Brushes]::White, $left + $j * ($cw + $gap), 8) }
for ($i = 0; $i -lt $rows.Count; $i++) { $g.DrawString($rows[$i], $font, [System.Drawing.Brushes]::White, 12, $top + $gap + $i * ($ch + $gap) + $ch / 2 - 10) }
$g.Dispose()
$bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Host "labelled $path"
