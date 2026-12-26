# SPDX-License-Identifier: GPL-2.0-only
# Installer and portable version, in dist\. Usage: packaging\build.ps1 [python]
param([string]$Python = "python")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$version = (Select-String cncstudio\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
$n = ($version -replace '[^\d.].*').Split('.')
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($($n -join ','),0), prodvers=($($n -join ','),0), OS=0x40004, fileType=1),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('ProductName', 'CNC Studio'),
    StringStruct('FileDescription', 'CNC Studio'),
    StringStruct('ProductVersion', '$version'),
    StringStruct('LegalCopyright', 'GPL-2.0-only, based on bCNC')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"@ | Set-Content packaging\version.txt -Encoding ascii
function Check { if ($LASTEXITCODE) { throw "failed ($LASTEXITCODE)" } }
$ErrorActionPreference = "Continue"
& $Python -m PyInstaller --noconfirm --log-level WARN --distpath dist --workpath build packaging\cncstudio.spec; Check
& $Python packaging\manifest.py "dist\CNC Studio"; Check
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" | Where-Object { Test-Path $_ } | Select-Object -First 1
& $iscc /Qp "/DVersion=$version" packaging\installer.iss; Check
# The portable version keeps its settings beside the program
$zip = "dist\CNC-Studio-$version-portable.zip"
New-Item -ItemType File -Force "dist\CNC Studio\portable" | Out-Null
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive "dist\CNC Studio" $zip
Remove-Item "dist\CNC Studio\portable"
Get-ChildItem dist -File | ForEach-Object { "{0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB) }
