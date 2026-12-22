param([ValidateRange(1024, 65535)][int]$Port = 8765, [switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$url = "http://127.0.0.1:$Port/"

function Get-PianoService {
    try {
        Invoke-RestMethod -Uri (${url} + 'api/status') -TimeoutSec 1
    } catch {
        $null
    }
}

try {
    Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1"
    $config = Join-Path $PSScriptRoot 'launch.local.psd1'
    $settings = @{}
    if (Test-Path -LiteralPath $config) {
        $settings = Import-PowerShellDataFile -LiteralPath $config
    }
    foreach ($key in 'AUDIVERIS_EXE', 'MUSESCORE_EXE', 'TESSDATA_PREFIX', '_JAVA_OPTIONS', 'PYTHONPATH') {
        if ($settings.ContainsKey($key)) {
            [Environment]::SetEnvironmentVariable($key, $settings[$key], 'Process')
        }
    }
    $server = Get-PianoService
    # Keep downloads on an older, still-running service available during an upgrade.
    while ($Port -lt 8775 -and !$PSBoundParameters.ContainsKey('Port') -and $server.app -eq 'piano-fingering-assistant' -and
        $server.workflowVersion -eq 4 -and (!$server.autoHandRouting -or !$server.strategySupport)) {
        $Port++
        $url = "http://127.0.0.1:$Port/"
        $server = Get-PianoService
    }
    if (!$server) {
        $pythonArgs = @()
        $python = $settings['PYTHON_EXE']
        if (!$python) {
            $venv = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
            if (Test-Path -LiteralPath $venv) {
                $python = $venv
            } elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
                $python = (Get-Command py.exe).Source
                $pythonArgs += '-3'
            } else {
                $python = (Get-Command python.exe).Source
            }
        }
        $script = Join-Path $PSScriptRoot 'server.py'
        $pythonArgs += @(('"' + $script + '"'), '--port', $Port)
        $logFolder = Join-Path $env:LOCALAPPDATA 'PianoFingeringAssistant'
        New-Item -ItemType Directory -Force -Path $logFolder | Out-Null
        $logId = [guid]::NewGuid().ToString('N')
        $serviceProcess = Start-Process -FilePath $python -ArgumentList $pythonArgs -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $logFolder "$logId.out.log") `
            -RedirectStandardError (Join-Path $logFolder "$logId.err.log")
        for ($attempt = 0; !$server -and $attempt -lt 25; $attempt++) {
            if ($serviceProcess.HasExited) { break }
            Start-Sleep -Milliseconds 200
            $server = Get-PianoService
        }
        if (!$server) { throw "Local service did not start. Logs: $logFolder" }
    }
    if ($server.app -ne 'piano-fingering-assistant') {
        throw "Port $Port is occupied by another program."
    }
    if ($server.workflowVersion -ne 4 -or !$server.autoHandRouting -or !$server.strategySupport) {
        throw "Port $Port is running an older Piano Fingering Assistant workflow. Close that service or choose another port."
    }
    if ($NoBrowser) { return $url }
    $edge = @(
        "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
    ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if ($edge) {
        Start-Process -FilePath $edge -ArgumentList ('--app="' + $url + '"')
    } else {
        Start-Process $url
    }
} catch {
    if ($NoBrowser) { throw }
    $shell = New-Object -ComObject WScript.Shell
    $shell.Popup("无法启动钢琴指法助手。$($_.Exception.Message)", 0, '钢琴指法助手', 16) | Out-Null
    exit 1
}
