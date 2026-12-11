# Grumpy Vet EXIF Inspector - Windows uninstaller
# Removes the app, its shortcuts, the Python environment and the downloaded
# AI models (about 6 GB). Never touches your photos or the project folder.
#
# Easiest: double-click uninstall_windows.cmd (it runs this script).
# Or:  powershell -ExecutionPolicy Bypass -File uninstall_grader.ps1 [-DryRun] [-Yes]
#
# NOTE: written carefully but not yet tested on a real Windows machine.

param([switch]$DryRun, [switch]$Yes)

$HfHub    = if ($env:HF_HOME)    { Join-Path $env:HF_HOME "hub" }    else { Join-Path $HOME ".cache\huggingface\hub" }
$TorchHub = if ($env:TORCH_HOME) { Join-Path $env:TORCH_HOME "hub" } else { Join-Path $HOME ".cache\torch\hub" }

$candidates = @(
    (Join-Path $HOME "GrumpyVetEXIF"),
    (Join-Path ([Environment]::GetFolderPath("Programs")) "Grumpy Vet EXIF Inspector.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "Grumpy Vet EXIF Inspector.lnk"),
    (Join-Path $env:APPDATA "Ultralytics"),
    (Join-Path $HOME "venvs\exif-grader"),
    (Join-Path $HOME ".exif-grader"),
    (Join-Path $TorchHub "pyiqa"),
    (Join-Path $TorchHub "clip\ViT-L-14.pt"),
    (Join-Path $HOME ".cache\clip\ViT-L-14.pt")
)
if (Test-Path $HfHub) {
    $candidates += Get-ChildItem $HfHub -Directory |
        Where-Object { $_.Name -like "models--imageomics--*" -or $_.Name -like "models--timm--resnet50*" } |
        ForEach-Object { $_.FullName }
}
$targets = $candidates | Where-Object { Test-Path $_ }

function Size-Of($p) {
    $b = (Get-ChildItem $p -Recurse -File -Force -ErrorAction SilentlyContinue |
          Measure-Object Length -Sum).Sum
    if (-not $b) { $b = (Get-Item $p -Force).Length }
    if ($b -ge 1GB) { "{0:N1} GB" -f ($b / 1GB) } elseif ($b -ge 1MB) { "{0:N0} MB" -f ($b / 1MB) } else { "{0:N0} KB" -f ($b / 1KB) }
}

if (-not $targets) {
    Write-Host "Nothing from Grumpy Vet EXIF Inspector was found. Already clean."
} else {
    Write-Host "== These will be removed =="
    foreach ($t in $targets) { Write-Host ("  {0,9}  {1}" -f (Size-Of $t), $t) }
    if ($DryRun) { Write-Host ""; Write-Host "(Dry run: nothing was removed.)"; exit 0 }
    if (-not $Yes) {
        $ans = Read-Host "Remove all of the above? [y/N]"
        if ($ans -notmatch "^[Yy]") { Write-Host "Cancelled. Nothing was removed."; Read-Host "Press Enter to close"; exit 0 }
    }
    foreach ($t in $targets) { Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $t }
    $venvs = Join-Path $HOME "venvs"
    if ((Test-Path $venvs) -and -not (Get-ChildItem $venvs -Force)) { Remove-Item $venvs }
    Write-Host "Removed."
}

Write-Host ""
Write-Host "Python itself was left in place, since other programs may use it."
Write-Host "To remove it too: Settings > Apps > Installed apps > Python 3.12 > Uninstall."
Write-Host "ExifTool was also left in place. To remove it: winget uninstall OliverBetz.ExifTool"
Write-Host "Done. Your photos and exif_inspector files were not touched."
if (-not $Yes) { Read-Host "Press Enter to close" }
