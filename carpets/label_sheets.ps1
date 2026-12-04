<#
.SYNOPSIS
  Writes the colour names (and the item each colour comes from) above every rug on the
  docs/patterns/*.png sheets that make_carpets.py renders for the README. Layout constants must
  match pattern_sheet() there (64 px/m, 5 colours per row, 40 px label band). Run by build.ps1.
#>
Add-Type -AssemblyName System.Drawing
$root = Split-Path $PSScriptRoot -Parent
$palettes = Get-Content (Join-Path $root 'designs\palettes.txt') -Encoding UTF8 |
    ForEach-Object { ($_ -split '#')[0].Trim() } | Where-Object { $_ } |
    ForEach-Object { $t = $_ -split '\s+'; [pscustomobject]@{ Item = $t[1]; Label = ($t[2..($t.Count - 5)] -join ' ') } }

$cell, $gap, $band, $cols = 384, 32, 40, 5
foreach ($file in Get-ChildItem (Join-Path $root 'docs\patterns\*.png')) {
    $src = [System.Drawing.Image]::FromFile($file.FullName)
    $bmp = New-Object System.Drawing.Bitmap $src
    $src.Dispose()
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $bold = New-Object System.Drawing.Font 'Segoe UI', 15, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
    $small = New-Object System.Drawing.Font 'Segoe UI', 12, ([System.Drawing.FontStyle]::Regular), ([System.Drawing.GraphicsUnit]::Pixel)
    for ($i = 0; $i -lt $palettes.Count; $i++) {
        $x = $gap + ($i % $cols) * ($cell + $gap)
        $y = $gap + [math]::Floor($i / $cols) * ($cell + $band + $gap)
        $g.DrawString($palettes[$i].Label, $bold, [System.Drawing.Brushes]::White, $x, $y + 2)
        $g.DrawString($palettes[$i].Item, $small, [System.Drawing.Brushes]::Silver, $x, $y + 21)
    }
    $g.Dispose()
    $bmp.Save($file.FullName, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    Write-Host "labelled $($file.Name)"
}
