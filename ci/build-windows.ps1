# Builds the portable version or the installer. Meant to be started with "Build Portable.bat" or "Build Setup.bat".
#
# Needs Windows 10 or 11 (64-bit) and, the first time, an internet connection. Python and NSIS are downloaded to
# build\tools, so nothing is installed on this PC. The result is put in dist.
param([Parameter(Mandatory)][ValidateSet("portable", "setup")][string]$Kind, [switch]$NoOpen)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Showing it makes downloads very slow
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$root = Split-Path $PSScriptRoot
$tools = "$root\build\tools"
$dist = "$root\dist"

function Get-Tool($name, $version, $sha256) {
    $folder = "$tools\$name-$version"
    if (-not (Test-Path "$folder\tools")) {
        Write-Host "Downloading $name $version..."
        New-Item -ItemType Directory -Force $tools | Out-Null
        $archive = "$folder.zip"
        Invoke-WebRequest -UseBasicParsing "https://api.nuget.org/v3-flatcontainer/$name/$version/$name.$version.nupkg" -OutFile $archive
        if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne $sha256) {
            Remove-Item $archive
            throw "The download of $name is not the expected file."
        }
        # Only gets its final name when it is complete
        if (Test-Path "$folder.new") { Remove-Item -Recurse -Force "$folder.new" }
        Expand-Archive $archive "$folder.new"
        Move-Item "$folder.new" $folder
        Remove-Item $archive
    }
    return "$folder\tools"
}

function Invoke-Python {
    # Errors and warnings of programs are not errors of this script. Their exit code is what counts
    $ErrorActionPreference = "Continue"
    & $python @args
    if ($LASTEXITCODE) { throw "Python stopped with error $LASTEXITCODE." }
}

try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw "Building needs a 64-bit Windows." }
    Set-Location $root
    $env:PYTHONNOUSERSITE = "1"  # Only what is installed below
    $env:PYTHONPATH = $env:PYTHONHOME = $null
    $python = (Get-Tool "python" "3.11.9" "9283876d58c017e0e846f95b490da3bca0fc0a6ee1134b2870677cfb7eec3c67") + "\python.exe"
    if ($Kind -eq "setup") {
        $env:PATH = (Get-Tool "nsis-tool" "3.11.0" "b0297bb539facd4d68665cfe58ddaf064881db98f71b841ec321cbcc8e132aa7") + ";$env:PATH"
    }

    Write-Host "Installing what Syncplay is made of..."
    # The same versions as in .github\workflows\build.yml
    Invoke-Python -m pip install --quiet --disable-pip-version-check --no-warn-script-location `
        -r requirements.txt "PySide6-Essentials>=6.11,<6.12" "py2exe==0.14.0.0"

    $version = (Select-String -Path syncplay\__init__.py -Pattern "^version = '(.+)'").Matches[0].Groups[1].Value
    $built = "$root\syncplay_v$version"
    foreach ($old in $built, "$root\syncplay_setup.nsi", "$root\build\portable") {
        if (Test-Path $old) { Remove-Item -Recurse -Force $old }
    }
    New-Item -ItemType Directory -Force $dist | Out-Null

    Write-Host "Building Syncplay $version. This takes a minute or two..."
    $log = "$root\build\build.log"
    $options = @(if ($Kind -eq "portable") { "--no-installer" })
    try {
        Invoke-Python buildPy2exe.py @options *> $log
    } catch {
        Get-Content $log -Tail 25 | Write-Host
        throw "$_ The full log is $log"
    }

    if ($Kind -eq "portable") {
        $result = "$dist\Syncplay-$version-Portable.zip"
        New-Item -ItemType Directory "$root\build\portable" | Out-Null
        Move-Item $built "$root\build\portable\Syncplay"
        # Syncplay keeps its settings in this file if it exists next to the program
        Set-Content "$root\build\portable\Syncplay\syncplay.ini" " " -Encoding Ascii
        Invoke-Python -c "import shutil, sys; shutil.make_archive(sys.argv[1][:-4], 'zip', sys.argv[2])" $result "$root\build\portable"
    } else {
        $result = "$dist\Syncplay-$version-Setup.exe"
        if (-not (Test-Path "$root\Syncplay-$version-Setup.exe")) { throw "NSIS did not create the installer. See $log" }
        Move-Item -Force "$root\Syncplay-$version-Setup.exe" $result
        Remove-Item -Recurse -Force $built
    }
    Write-Host "`nDone: $result" -ForegroundColor Green
    if (-not $NoOpen) { explorer.exe "/select,$result" }
    exit 0
} catch {
    Write-Host "`nFailed: $_" -ForegroundColor Red
    exit 1
}
