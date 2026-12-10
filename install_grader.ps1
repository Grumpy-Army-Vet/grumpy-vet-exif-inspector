# Grumpy Vet EXIF Inspector - Windows installer
# Creates a private Python environment, installs the grading packages, and
# adds Start-menu and desktop shortcuts.
#
# Easiest: double-click install_windows.cmd (it runs this script).
# Or, in PowerShell:  powershell -ExecutionPolicy Bypass -File install_grader.ps1
#
# NOTE: written carefully but not yet tested on a real Windows machine.

$ErrorActionPreference = "Continue"
$Here   = Split-Path -Parent $MyInvocation.MyCommand.Path
$Venv   = Join-Path $HOME "venvs\exif-grader"
$AppDir = Join-Path $HOME "GrumpyVetEXIF"
$Failed = @()

Write-Host "== Grumpy Vet EXIF Inspector: Windows setup =="

# --- 1. Find a Python the AI packages support (3.12 or 3.13) ---
function Update-SessionPath {
    # A fresh winget install only changes PATH for windows opened later,
    # so pull the current PATH from the registry into this session.
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User")
}

function Find-Python {
    foreach ($v in "3.12", "3.13") {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            $exe = & py "-$v" -c "import sys;print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
        }
    }
    # Look where the python.org / winget installers put it, PATH or not.
    foreach ($d in "Python312", "Python313") {
        foreach ($base in "$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles") {
            $exe = Join-Path (Join-Path $base $d) "python.exe"
            if (Test-Path $exe) { return $exe }
        }
    }
    return $null
}

$Python = Find-Python
if (-not $Python) {
    Write-Host ""
    Write-Host "Python 3.12 was not found."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $ans = Read-Host "Install Python 3.12 now with winget? [Y/n]"
        if ($ans -eq "" -or $ans -match "^[Yy]") {
            winget install --id Python.Python.3.12 -e --scope user `
                --accept-package-agreements --accept-source-agreements
            Update-SessionPath
            $Python = Find-Python
        }
    }
    if (-not $Python) {
        Write-Host "Please install Python 3.12 from https://www.python.org/downloads/windows/"
        Write-Host "(keep 'tcl/tk' and the 'py launcher' checked), then run this installer again."
        Read-Host "Press Enter to close"
        exit 1
    }
}
Write-Host "Using: $Python ($(& $Python --version 2>&1))"

& $Python -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: this Python has no Tkinter. Reinstall Python from python.org"
    Write-Host "and make sure 'tcl/tk and IDLE' is checked."
    Read-Host "Press Enter to close"
    exit 1
}

# --- 1a. Microsoft Visual C++ runtime (PyTorch won't load without it) ---
$sys32 = Join-Path $env:WINDIR "System32"
$vcOk = (Test-Path (Join-Path $sys32 "vcruntime140.dll")) -and
        (Test-Path (Join-Path $sys32 "vcruntime140_1.dll")) -and
        (Test-Path (Join-Path $sys32 "msvcp140.dll"))
if ($vcOk) {
    Write-Host "Microsoft Visual C++ runtime found."
} elseif (Get-Command winget -ErrorAction SilentlyContinue) {
    Write-Host "Installing the Microsoft Visual C++ runtime (PyTorch needs it)."
    Write-Host "Windows may ask for permission; click Yes."
    winget install --id Microsoft.VCRedist.2015+.x64 -e `
        --accept-package-agreements --accept-source-agreements
} else {
    Write-Host "NOTE: please install the Microsoft Visual C++ runtime first:"
    Write-Host "  https://aka.ms/vs/17/release/vc_redist.x64.exe"
}

# --- 1b. ExifTool (Save to Photo uses it to write into the JPEG) ---
function Test-ExifTool {
    if (Get-Command exiftool -ErrorAction SilentlyContinue) { return $true }
    foreach ($d in "$env:LOCALAPPDATA\Programs\ExifTool", "$env:ProgramFiles\ExifTool") {
        if (Test-Path (Join-Path $d "exiftool.exe")) { return $true }
    }
    return $false
}
if (Test-ExifTool) {
    Write-Host "ExifTool found."
} elseif (Get-Command winget -ErrorAction SilentlyContinue) {
    Write-Host "Installing ExifTool (needed for Save to Photo)..."
    winget install --id OliverBetz.ExifTool -e --scope user `
        --accept-package-agreements --accept-source-agreements
    Update-SessionPath
    if (-not (Test-ExifTool)) {
        Write-Host "NOTE: ExifTool didn't install. Everything else works; for Save to Photo,"
        Write-Host "get it from https://oliverbetz.de/pages/Artikel/ExifTool-for-Windows"
    }
} else {
    Write-Host "NOTE: ExifTool isn't installed and winget isn't available."
    Write-Host "Everything else works; for Save to Photo, get ExifTool from"
    Write-Host "https://oliverbetz.de/pages/Artikel/ExifTool-for-Windows"
}

# --- 2. Create the virtual environment (remove a half-built one first) ---
$Py  = Join-Path $Venv "Scripts\python.exe"
$Pyw = Join-Path $Venv "Scripts\pythonw.exe"
if ((Test-Path $Venv) -and -not (Test-Path (Join-Path $Venv "Scripts\pip.exe"))) {
    Write-Host "Removing a half-built environment from an earlier failed run..."
    Remove-Item -Recurse -Force $Venv
}
if (Test-Path $Venv) {
    Write-Host "Environment already exists at $Venv - reusing it."
} else {
    Write-Host "Creating environment at $Venv ..."
    New-Item -ItemType Directory -Force -Path (Split-Path $Venv) | Out-Null
    & $Python -m venv $Venv
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: could not create the environment."
        Read-Host "Press Enter to close"
        exit 1
    }
}
& $Py -m pip install --upgrade pip --quiet

# --- 3. Install packages one group at a time, keep going on failure ---
function Install-Group($label, [string[]]$pkgs) {
    Write-Host ""
    Write-Host "-- Installing ${label}: $($pkgs -join ' ') --"
    & $Py -m pip install --upgrade @pkgs
    if ($LASTEXITCODE -eq 0) { Write-Host "   OK: $label" }
    else { Write-Host "   FAILED: $label"; $script:Failed += $label }
}

Install-Group "basics" @("numpy", "pillow", "pillow-heif", "opencv-python", "truststore")
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Install-Group "PyTorch" @("torch", "torchvision")
} else {
    Write-Host ""
    Write-Host "No NVIDIA GPU found: using the CPU-only PyTorch build (much smaller download)."
    Install-Group "PyTorch" @("torch", "torchvision", "--index-url", "https://download.pytorch.org/whl/cpu")
}
Install-Group "bird detection" @("ultralytics")
Install-Group "scoring models" @("pyiqa")
Install-Group "bird ID" @("pybioclip")

# --- 4. Check that everything imports ---
Write-Host ""
Write-Host "== Checking installs =="
$check = @'
import importlib
bad = False
for label, mod in [("numpy","numpy"), ("Pillow","PIL"), ("pillow-heif","pillow_heif"),
                   ("OpenCV","cv2"), ("PyTorch","torch"), ("torchvision","torchvision"),
                   ("ultralytics","ultralytics"), ("pyiqa","pyiqa"), ("pybioclip","bioclip"),
                   ("Tkinter","tkinter")]:
    try:
        m = importlib.import_module(mod)
        print(f"  OK       {label:15} {getattr(m, '__version__', '')}")
    except Exception as e:
        print(f"  MISSING  {label:15} ({type(e).__name__}: {e})")
        bad = True
import sys
sys.exit(1 if bad else 0)
'@
# (Windows PowerShell 5.1 mangles quotes in arguments, so run it from a file)
$tmp = Join-Path $env:TEMP "gve_check.py"
Set-Content -Path $tmp -Value $check -Encoding ASCII
& $Py $tmp
if ($LASTEXITCODE -ne 0) { $Failed += "import check (see MISSING lines above)" }
Remove-Item $tmp -ErrorAction SilentlyContinue

# --- 5. Install the app, icon and shortcuts ---
Write-Host ""
Write-Host "== Setting up the shortcuts =="
$Newest = Get-ChildItem -Path $Here -Filter "exif_inspector*.py" |
    Sort-Object { [int](("0" + ($_.BaseName -replace '\D', ''))) } | Select-Object -Last 1
if (-not $Newest) {
    Write-Host "  No exif_inspector*.py found next to this installer; skipping shortcuts."
} else {
    New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
    Copy-Item $Newest.FullName (Join-Path $AppDir "exif_inspector.py") -Force
    Write-Host "  Installed $($Newest.Name) as $AppDir\exif_inspector.py"

    $icon = Join-Path $AppDir "icon.ico"
    $draw = @'
import sys
from PIL import Image, ImageDraw
s = 256
im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
d.rounded_rectangle((8, 8, s - 8, s - 8), radius=48, fill=(38, 50, 56))
d.ellipse((58, 58, 198, 198), fill=(30, 136, 229))
d.ellipse((88, 88, 168, 168), fill=(13, 71, 161))
d.ellipse((112, 104, 132, 124), fill=(255, 255, 255))
d.rounded_rectangle((150, 30, 214, 58), radius=10, fill=(255, 193, 7))
im.save(sys.argv[1], sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
'@
    $tmp = Join-Path $env:TEMP "gve_icon.py"
    Set-Content -Path $tmp -Value $draw -Encoding ASCII
    & $Py $tmp $icon
    Remove-Item $tmp -ErrorAction SilentlyContinue

    $shell = New-Object -ComObject WScript.Shell
    $places = @(
        (Join-Path ([Environment]::GetFolderPath("Programs")) "Grumpy Vet EXIF Inspector.lnk"),
        (Join-Path ([Environment]::GetFolderPath("Desktop")) "Grumpy Vet EXIF Inspector.lnk")
    )
    foreach ($lnk in $places) {
        $s = $shell.CreateShortcut($lnk)
        $s.TargetPath = $Pyw                     # pythonw: no console window
        $s.Arguments = "`"$AppDir\exif_inspector.py`""
        $s.WorkingDirectory = $AppDir
        $s.IconLocation = $icon
        $s.Description = "Read EXIF data, grade bird photos, identify birds"
        $s.Save()
    }
    Write-Host "  Added 'Grumpy Vet EXIF Inspector' to the Start menu and the desktop."
}

# --- 6. Summary ---
Write-Host ""
if ($Failed.Count -eq 0) { Write-Host "== All done. ==" }
else {
    Write-Host "== Finished with problems in: $($Failed -join ', ') =="
    Write-Host "Copy the error lines above and send them along."
}
Write-Host "Start the app from the Start menu or the desktop: Grumpy Vet EXIF Inspector"
Write-Host "(If it ever won't open, the reason is in $AppDir\last-run.log)"
Read-Host "Press Enter to close"
