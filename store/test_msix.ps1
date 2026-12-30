# CI only: signs a COPY with a throwaway certificate, installs it and checks that the app window opens.
# Do not run this on your own PC: it trusts a test certificate.
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "CI only" }
$sdk = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\signtool.exe" |
    Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1
[xml]$m = Get-Content "store\AppxManifest.xml"
$copy = "$env:RUNNER_TEMP\test.msix"
Copy-Item "dist\page-capture.msix" $copy
$cert = New-SelfSignedCertificate -Type Custom -Subject $m.Package.Identity.Publisher -KeyUsage DigitalSignature `
    -FriendlyName "page-capture test" -CertStoreLocation "Cert:\CurrentUser\My" `
    -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")
Export-Certificate -Cert $cert -FilePath "$env:RUNNER_TEMP\test.cer" | Out-Null
Import-Certificate -FilePath "$env:RUNNER_TEMP\test.cer" -CertStoreLocation "Cert:\LocalMachine\TrustedPeople" | Out-Null
& $sdk.FullName sign /fd SHA256 /sha1 $cert.Thumbprint $copy
if ($LASTEXITCODE -ne 0) { throw "sign failed" }
Add-AppxPackage $copy
$pkg = Get-AppxPackage $m.Package.Identity.Name
Write-Host "installed: $($pkg.PackageFullName)"
Start-Process "shell:AppsFolder\$($pkg.PackageFamilyName)!PageCapture"
$p = $null
foreach ($i in 1..30) {
    Start-Sleep 1
    $p = Get-Process page-capture -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq "page-capture" }
    if ($p) { break }
}
if (-not $p) { throw "app window did not open" }
Write-Host "window: $($p.MainWindowTitle)  path: $($p.Path)"
if ($p.Path -notlike "*WindowsApps*") { throw "not running from the package" }
Start-Sleep 2
Stop-Process -Id $p.Id
