# TXT zip tool - venv + PyInstaller build
$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$VenvDir = Join-Path $ProjectRoot ".venv"
$Python = Join-Path $VenvDir "Scripts\python.exe"
$ExeName = "自动压缩"
$Exe = Join-Path $ProjectRoot "dist\$ExeName.exe"

Write-Host "Project: $ProjectRoot"

if (-not (Test-Path $Python)) {
    Write-Host "Creating venv..."
    python -m venv $VenvDir
}

Write-Host "Installing deps..."
& $Python -m pip install --upgrade pip -q
& $Python -m pip install -r (Join-Path $ProjectRoot "requirements.txt") -q

Write-Host "Building logo.ico..."
$iconScript = @'
from pathlib import Path
from PIL import Image
root = Path(__file__).resolve().parent if '__file__' in dir() else Path(r"PROJECT_ROOT")
'@
$iconPy = Join-Path $env:TEMP "build_icon_yasuo.py"
@'
from pathlib import Path
from PIL import Image
root = Path(r"PROJECT_ROOT_PLACEHOLDER")
assets = root / "assets"
src = assets / "logo.png"
img = Image.open(src).convert("RGBA")
w, h = img.size
side = min(w, h)
sq = img.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
imgs = [sq.resize(s, Image.Resampling.LANCZOS) for s in sizes]
# Windows exe 图标资源需要 BMP 格式；Pillow 默认 PNG 压缩会导致资源管理器显示默认图标
imgs[0].save(assets / "logo.ico", format="ICO", sizes=sizes, bitmap_format="bmp")
print("logo.ico ok (bmp)")
'@ -replace 'PROJECT_ROOT_PLACEHOLDER', $ProjectRoot | Set-Content -Path $iconPy -Encoding UTF8
& $Python $iconPy

Write-Host "PyInstaller build..."
& $Python -m PyInstaller --noconfirm --clean (Join-Path $ProjectRoot "自动压缩.spec")

if (Test-Path $Exe) {
    Write-Host "Done: $Exe" -ForegroundColor Green
} else {
    throw "Missing output: $Exe"
}
