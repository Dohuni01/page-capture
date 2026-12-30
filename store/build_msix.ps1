# Builds page-capture.msix for Microsoft Store upload (unsigned: the Store signs it).
# Run from the repository root on Windows with Python and the Windows SDK installed.
$ErrorActionPreference = "Stop"
function Run($exe, $arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "$exe failed: $LASTEXITCODE" }
}
$sdk = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\makeappx.exe" |
    Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1 | ForEach-Object { $_.DirectoryName }
Write-Host "SDK: $sdk"

# onedir: every DLL stays inside the Store-signed package instead of being unpacked to TEMP
Run python @("-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--name", "page-capture",
    "--icon", "icon.ico", "--add-data", "icon.ico;.", "--distpath", "build\store", "--workpath", "build\store-work",
    "page_capture_gui.py")

$layout = "build\msix"
if (Test-Path $layout) { Remove-Item $layout -Recurse -Force }
New-Item -ItemType Directory "$layout\Assets", "dist" -Force | Out-Null
Copy-Item "build\store\page-capture" "$layout\app" -Recurse
Copy-Item "store\assets\*.png" "$layout\Assets"
Copy-Item "store\AppxManifest.xml" $layout

Run "$sdk\makepri.exe" @("createconfig", "/cf", "build\priconfig.xml", "/dq", "ko-KR", "/o")
Run "$sdk\makepri.exe" @("new", "/pr", $layout, "/cf", "build\priconfig.xml", "/mn", "$layout\AppxManifest.xml", "/of", "$layout\resources.pri", "/o")
Run "$sdk\makeappx.exe" @("pack", "/o", "/d", $layout, "/p", "dist\page-capture.msix")
