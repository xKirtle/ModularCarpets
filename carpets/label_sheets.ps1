<#
.SYNOPSIS
  Draws the text on the README images that make_carpets.py renders: docs/patterns/*.png (colour
  names above every rug) and docs/pieces/*.png (piece names). make_carpets.py writes the labels as
  'x|y|style|text' lines (y from the top) to carpets/export/doc_labels/<folder>/<image>.txt.
  Saves the images as RGB (they are opaque). Run by build.ps1, right after Blender.

  Styles: heading / subheading (colour names on the pattern sheets), title / label (left-aligned),
  tag (centred on x, y with a dark backdrop).
#>
Add-Type -AssemblyName System.Drawing
$root = Split-Path $PSScriptRoot -Parent
$labelDir = Join-Path $root 'carpets\export\doc_labels'
$px = [System.Drawing.GraphicsUnit]::Pixel
$bold, $regular = [System.Drawing.FontStyle]::Bold, [System.Drawing.FontStyle]::Regular
$fonts = @{
    heading    = New-Object System.Drawing.Font 'Segoe UI', 26, $bold, $px
    subheading = New-Object System.Drawing.Font 'Segoe UI', 19, $regular, $px
    title      = New-Object System.Drawing.Font 'Segoe UI', 17, $bold, $px
    label      = New-Object System.Drawing.Font 'Segoe UI', 14, $regular, $px
    tag        = New-Object System.Drawing.Font 'Segoe UI', 13, $bold, $px
}
$brushes = @{
    heading = [System.Drawing.Brushes]::White; subheading = [System.Drawing.Brushes]::Silver
    title = [System.Drawing.Brushes]::White; label = [System.Drawing.Brushes]::Gainsboro
}
$backdrop = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(185, 20, 20, 20))

foreach ($folder in 'patterns', 'pieces') {
    foreach ($file in Get-ChildItem (Join-Path $root "docs\$folder\*.png")) {
        $spec = Join-Path $labelDir "$folder\$($file.BaseName).txt"
        if (-not (Test-Path $spec)) { Write-Warning "no labels for docs/$folder/$($file.Name)"; continue }
        $src = [System.Drawing.Image]::FromFile($file.FullName)
        $bmp = New-Object System.Drawing.Bitmap $src.Width, $src.Height, ([System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.DrawImage($src, 0, 0, $src.Width, $src.Height)
        $src.Dispose()
        $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        foreach ($line in Get-Content $spec -Encoding UTF8) {
            $x, $y, $style, $text = $line -split '\|', 4
            $x, $y = [float]$x, [float]$y
            $font = $fonts[$style]
            if ($style -eq 'tag') {
                $size = $g.MeasureString($text, $font)
                $w, $h = ($size.Width + 8), ($size.Height + 2)
                $g.FillRectangle($backdrop, $x - $w / 2, $y - $h / 2, $w, $h)
                $g.DrawString($text, $font, [System.Drawing.Brushes]::White, $x - $size.Width / 2, $y - $size.Height / 2)
            } else {
                $g.DrawString($text, $font, $brushes[$style], $x, $y)
            }
        }
        $g.Dispose()
        $bmp.Save($file.FullName, [System.Drawing.Imaging.ImageFormat]::Png)
        $bmp.Dispose()
        Write-Host "labelled $folder/$($file.Name)"
    }
}
