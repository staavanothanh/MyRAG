<#
.SYNOPSIS
    Single-command local launcher for MyRAG (FastAPI backend + Next.js frontend).
    Binds all child/grandchild processes to a Windows Job Object with KILL_ON_JOB_CLOSE
    so closing the terminal window (Ctrl+C or [X] button) stops every server cleanly.
.EXAMPLE
    .\main.ps1
    .\main.ps1 -Lan
    .\main.ps1 -Prod -NoBrowser
#>

[CmdletBinding()]
param(
    [switch]$Lan,
    [switch]$Prod,
    [switch]$NoBrowser,
    [int]$ApiPort = 5055,
    [int]$WebPort = 3000
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$PythonExe = Join-Path $Root ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $Root "frontend"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Missing Python virtualenv at '$PythonExe'. Create it and install dependencies first."
    exit 1
}

foreach ($Port in @($ApiPort, $WebPort)) {
    $Existing = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
    if ($Existing) {
        Write-Error "Port $Port is already in use by PID $($Existing -join ', '). Stop it first before launching MyRAG."
        exit 1
    }
}

if (-not ("MyRAG.ProcessJob" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

namespace MyRAG
{
    public sealed class ProcessJob : IDisposable
    {
        [StructLayout(LayoutKind.Sequential)]
        private struct IO_COUNTERS
        {
            public ulong ReadOperationCount;
            public ulong WriteOperationCount;
            public ulong OtherOperationCount;
            public ulong ReadTransferCount;
            public ulong WriteTransferCount;
            public ulong OtherTransferCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct JOBOBJECT_BASIC_LIMIT_INFORMATION
        {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        {
            public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
            public IO_COUNTERS IoInfo;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }

        private const int JobObjectExtendedLimitInformation = 9;
        private const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000;

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string lpName);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool SetInformationJobObject(
            IntPtr hJob,
            int infoClass,
            IntPtr lpJobObjectInfo,
            uint cbJobObjectInfoLength
        );

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool AssignProcessToJobObject(IntPtr hJob, IntPtr hProcess);

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool CloseHandle(IntPtr hObject);

        private IntPtr _handle;

        public ProcessJob()
        {
            _handle = CreateJobObject(IntPtr.Zero, null);
            if (_handle == IntPtr.Zero)
            {
                throw new Win32Exception(Marshal.GetLastWin32Error(), "CreateJobObject failed");
            }

            var info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;

            int size = Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
            IntPtr ptr = Marshal.AllocHGlobal(size);
            try
            {
                Marshal.StructureToPtr(info, ptr, false);
                if (!SetInformationJobObject(_handle, JobObjectExtendedLimitInformation, ptr, (uint)size))
                {
                    int err = Marshal.GetLastWin32Error();
                    CloseHandle(_handle);
                    _handle = IntPtr.Zero;
                    throw new Win32Exception(err, "SetInformationJobObject failed");
                }
            }
            finally
            {
                Marshal.FreeHGlobal(ptr);
            }
        }

        public void AddProcess(IntPtr processHandle)
        {
            if (_handle != IntPtr.Zero && processHandle != IntPtr.Zero)
            {
                AssignProcessToJobObject(_handle, processHandle);
            }
        }

        public void Dispose()
        {
            if (_handle != IntPtr.Zero)
            {
                CloseHandle(_handle);
                _handle = IntPtr.Zero;
            }
        }
    }
}
"@
}

if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "[MyRAG] Installing frontend dependencies (npm install)..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    try {
        & npm.cmd install
        if ($LASTEXITCODE -ne 0) {
            throw "npm install failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

$ApiHost = if ($Lan) { "0.0.0.0" } else { "127.0.0.1" }
$WebHost = if ($Lan) { "0.0.0.0" } else { "localhost" }

$UvicornArgs = @("-m", "uvicorn", "myrag.api.main:app", "--host", $ApiHost, "--port", "$ApiPort")
if (-not $Prod) {
    $UvicornArgs += "--reload"
}

$Job = [MyRAG.ProcessJob]::new()
$ApiProc = $null
$WebProc = $null

try {
    Write-Host "[MyRAG] Starting FastAPI backend on http://${ApiHost}:${ApiPort}..." -ForegroundColor Cyan
    $ApiProc = Start-Process -FilePath $PythonExe -ArgumentList $UvicornArgs -WorkingDirectory $Root -NoNewWindow -PassThru
    $Job.AddProcess($ApiProc.Handle)

    $HealthUrl = "http://127.0.0.1:${ApiPort}/api/health"
    $Ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($ApiProc.HasExited) {
            throw "Backend exited early with code $($ApiProc.ExitCode)."
        }
        try {
            $resp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) {
                $Ready = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 500
        }
    }

    if (-not $Ready) {
        Write-Warning "[MyRAG] Backend health probe timed out after 15s; continuing startup anyway."
    }
    else {
        Write-Host "[MyRAG] Backend healthy ($HealthUrl)" -ForegroundColor Green
    }

    $env:INTERNAL_API_URL = "http://127.0.0.1:${ApiPort}"

    if ($Prod -and -not (Test-Path (Join-Path $FrontendDir ".next"))) {
        Write-Host "[MyRAG] Building production Next.js bundle..." -ForegroundColor Yellow
        Push-Location $FrontendDir
        try {
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) {
                throw "Frontend production build failed with exit code $LASTEXITCODE"
            }
        }
        finally {
            Pop-Location
        }
    }

    $NpmScript = if ($Prod) { "start" } else { "dev" }
    $WebArgs = @("/c", "npm.cmd", "run", $NpmScript, "--", "-H", $WebHost, "-p", "$WebPort")
    Write-Host "[MyRAG] Starting Next.js frontend on http://${WebHost}:${WebPort}..." -ForegroundColor Cyan
    $WebProc = Start-Process -FilePath "cmd.exe" -ArgumentList $WebArgs -WorkingDirectory $FrontendDir -NoNewWindow -PassThru
    $Job.AddProcess($WebProc.Handle)

    $UiUrl = "http://localhost:${WebPort}"
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor DarkCyan
    Write-Host "  MyRAG running ($(if ($Prod) { 'PROD' } else { 'DEV' }))" -ForegroundColor Cyan
    Write-Host "  Backend API : http://${ApiHost}:${ApiPort}"
    Write-Host "  Frontend UI : $UiUrl $(if ($Lan) { '(LAN enabled)' } else { '' })"
    Write-Host "  Close this terminal ([X] or Ctrl+C) to stop both servers." -ForegroundColor Yellow
    Write-Host "============================================================" -ForegroundColor DarkCyan
    Write-Host ""

    if (-not $NoBrowser) {
        Start-Job -ScriptBlock {
            param($Url)
            Start-Sleep -Seconds 3
            Start-Process $Url | Out-Null
        } -ArgumentList $UiUrl | Out-Null
    }

    while (-not $WebProc.HasExited -and -not $ApiProc.HasExited) {
        Start-Sleep -Milliseconds 300
    }
}
finally {
    Write-Host "`n[MyRAG] Stopping backend and frontend process trees..." -ForegroundColor Yellow
    Get-Job | Remove-Job -Force -ErrorAction SilentlyContinue | Out-Null
    if ($null -ne $Job) {
        $Job.Dispose()
    }
    foreach ($Proc in @($WebProc, $ApiProc)) {
        if ($null -ne $Proc -and -not $Proc.HasExited) {
            & taskkill /PID $Proc.Id /T /F 2>$null | Out-Null
        }
    }
    Write-Host "[MyRAG] All ports and child processes cleaned up." -ForegroundColor Green
}
