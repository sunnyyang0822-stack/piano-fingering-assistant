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

function Test-PianoService($Status) {
    return ($Status.app -eq 'piano-fingering-assistant' -and $Status.workflowVersion -eq 4 -and
        $Status.autoHandRouting -and $Status.strategySupport -and $Status.libraryVersion -eq 1)
}

# 同一台电脑可能保留多份支持曲谱库的发行版，只复用本目录启动的服务。
function Test-PianoDirectory([int]$Number) {
    $listener = Get-NetTCPConnection -State Listen -LocalAddress '127.0.0.1' -LocalPort $Number -ErrorAction SilentlyContinue
    if (!$listener) { return $false }
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    return $process.CommandLine -like ('*"' + [WildcardPattern]::Escape($script) + '"*')
}

$mutex = [Threading.Mutex]::new($false, 'Local\PianoFingeringAssistantLaunch')
$locked = $false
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
    $script = Join-Path $PSScriptRoot 'server.py'
    try { $locked = $mutex.WaitOne(30000) }
    catch [Threading.AbandonedMutexException] { $locked = $true }
    if (!$locked) { throw '启动超时，请稍后重试。' }

    $ports = if ($PSBoundParameters.ContainsKey('Port')) { @($Port) } else { 8765..8775 }
    $listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    $free = $null
    $server = $null
    foreach ($number in $ports) {
        if ($number -notin $listeners.Port) {
            if (!$free) { $free = $number }
            continue
        }
        $url = "http://127.0.0.1:$number/"
        if (!(Test-PianoDirectory $number)) { continue }
        $candidate = Get-PianoService
        if (Test-PianoService $candidate) {
            $server = $candidate
            $Port = $number
            break
        }
    }
    if (!$server) {
        if (!$free) { throw '端口已占用，未找到可用的新版服务。' }
        $Port = $free
        $url = "http://127.0.0.1:$Port/"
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
        $pythonArgs += @(('"' + $script + '"'), '--port', $Port)
        $logFolder = Join-Path $env:LOCALAPPDATA 'PianoFingeringAssistant'
        New-Item -ItemType Directory -Force -Path $logFolder | Out-Null
        $logId = [guid]::NewGuid().ToString('N')
        $serviceProcess = Start-Process -FilePath $python -ArgumentList $pythonArgs -WindowStyle Hidden -PassThru -WorkingDirectory $PSScriptRoot `
            -RedirectStandardOutput (Join-Path $logFolder "$logId.out.log") `
            -RedirectStandardError (Join-Path $logFolder "$logId.err.log")
        for ($attempt = 0; !$server -and $attempt -lt 25; $attempt++) {
            if ($serviceProcess.HasExited) { break }
            Start-Sleep -Milliseconds 200
            $server = Get-PianoService
        }
        if (!$server) { throw "Local service did not start. Logs: $logFolder" }
    }
    if (!(Test-PianoService $server) -or !(Test-PianoDirectory $Port)) {
        throw '本机服务版本不匹配，请检查桌面入口。'
    }
    $mutex.ReleaseMutex()
    $locked = $false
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
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
