# Builds a single-file dist\LocalAI.exe. Needs: Python 3.10+, pip install -r requirements.txt
# (keep this file ASCII-only: Windows PowerShell 5.1 misreads BOM-less UTF-8)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
python tools\make_icon.py
python -m PyInstaller --noconfirm --onefile --windowed --name LocalAI --icon app\icon.ico `
    --add-data "ui;ui" --add-data "VERSION;." --paths app --hidden-import catalog --hidden-import engine --hidden-import hw --hidden-import server `
    --hidden-import chats --hidden-import updater --hidden-import single --hidden-import window --hidden-import hf --hidden-import docs --hidden-import textify --hidden-import truststore `
    --collect-all pypdfium2 --collect-all pypdfium2_raw --copy-metadata pypdfium2 `
    --exclude-module numpy --exclude-module PIL `
    app\main.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
# The release asset: the self-update downloads exactly this name (see app\updater.py)
Compress-Archive -LiteralPath dist\LocalAI.exe -DestinationPath dist\LocalAI.zip -Force
Write-Host "Done: $PSScriptRoot\dist\LocalAI.exe, LocalAI.zip"
