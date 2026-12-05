<#
.SYNOPSIS
    Portable launcher for MyRAG with hybrid self-update support:
    1) Startup auto-check/apply from MYRAG_UPDATE_MANIFEST_URL (3s timeout, safe offline).
    2) Seamless restart loop when the Web UI stages a patch and triggers restart.
    User data (`data\`, `.myrag_index\`, `.env`) is never overwritten.
#>

[CmdletBinding()]
param(
    [switch]$Lan,
    [switch]$NoBrowser,
    [switch]$SkipAutoUpdate,
    [int]$ApiPort = 5055,
    [int]$WebPort = 3000
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$PythonExe = Join-Path $Root "runtime\python\python.exe"
$NodeExe = Join-Path $Root "runtime\node\node.exe"
$FrontendDir = Join-Path $Root "frontend"
$FrontendServer = Join-Path $FrontendDir "server.js"
$EnvFile = Join-Path $Root ".env"
$EnvExample = Join-Path $Root ".env.example"
$DefaultVault = Join-Path $Root "data\vault"
$StagingDir = Join-Path $Root ".update_staging"
$ReadyFile = Join-Path $StagingDir "ready.json"
$RestartFlag = Join-Path $StagingDir "restart_requested"
$PayloadDir = Join-Path $StagingDir "payload"

$env:PYTHONPATH = $Root
$env:PYTHONNOUSERSITE = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PATH = "$(Join-Path $Root 'runtime\python');$(Join-Path $Root 'runtime\node');$env:SystemRoot\System32;$env:SystemRoot"

if (-not (Test-Path $PythonExe)) { throw "Khong tim thay Python portable tai '$PythonExe'." }
if (-not (Test-Path $NodeExe)) { throw "Khong tim thay Node.js portable tai '$NodeExe'." }
if (-not (Test-Path $FrontendServer)) { throw "Khong tim thay frontend standalone tai '$FrontendServer'." }

if (-not (Test-Path $DefaultVault)) {
    New-Item -ItemType Directory -Path $DefaultVault -Force | Out-Null
}

if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    $envText = Get-Content $EnvExample -Raw -Encoding UTF8
    $randBytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($randBytes)
    $encKey = -join ($randBytes | ForEach-Object { $_.ToString("x2") })
    $envText = $envText -replace 'MYRAG_VAULT_DIR=.*', 'MYRAG_VAULT_DIR=./data/vault'
    $envText = $envText -replace 'OPEN_NOTEBOOK_ENCRYPTION_KEY=.*', "OPEN_NOTEBOOK_ENCRYPTION_KEY=$encKey"
    Set-Content -Path $EnvFile -Value $envText -Encoding UTF8
}

function Apply-StagedUpdate {
    if (-not (Test-Path $PayloadDir)) { return $false }
    Write-Host "[MyRAG] Dang ap dung ban cap nhat (giu nguyen data\vault, chi muc va .env)..." -ForegroundColor Cyan
    $Protected = @("data", ".myrag_index", ".update_staging", ".env", ".env.local", ".git", ".venv")
    $Items = Get-ChildItem -Path $PayloadDir -Recurse -File
    foreach ($Item in $Items) {
        $Rel = $Item.FullName.Substring($PayloadDir.Length).TrimStart('\', '/')
        if (-not $Rel) { continue }
        $Top = ($Rel -split '[\\/]')[0]
        if ($Protected -contains $Top) { continue }
        $Dest = Join-Path $Root $Rel
        $DestParent = Split-Path -Parent $Dest
        if (-not (Test-Path $DestParent)) {
            New-Item -ItemType Directory -Path $DestParent -Force | Out-Null
        }
        Copy-Item -Path $Item.FullName -Destination $Dest -Force
    }
    Remove-Item -Path $StagingDir -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "[MyRAG] Cap nhat hoan tat!" -ForegroundColor Green
    return $true
}

# Step 0a: Apply any update staged from a previous session
if (Test-Path $ReadyFile) {
    Apply-StagedUpdate | Out-Null
}

# Step 0b: Optional startup online update check (3s timeout, silent skip when offline)
$ManifestUrl = ""
if (Test-Path $EnvFile) {
    foreach ($line in (Get-Content $EnvFile -Encoding UTF8)) {
        if ($line -match '^MYRAG_UPDATE_MANIFEST_URL\s*=\s*(.+)$') {
            $ManifestUrl = $Matches[1].Trim()
        }
    }
}

if (-not $SkipAutoUpdate -and ($ManifestUrl -match '^https?://')) {
    try {
        Write-Host "[MyRAG] Dang kiem tra ban cap nhat..." -ForegroundColor DarkCyan
        $manifest = Invoke-RestMethod -Uri $ManifestUrl -TimeoutSec 3 -UseBasicParsing
        if ($manifest -and $manifest.version -and $manifest.download_url) {
            $remoteVer = [string]$manifest.version
            $localVer = (& $PythonExe -c "from myrag import __version__; print(__version__)" 2>$null).Trim()
            & $PythonExe -c "import sys; from myrag.updater import is_newer_version; sys.exit(0 if is_newer_version(sys.argv[1], sys.argv[2]) else 1)" "$remoteVer" "$localVer" 2>$null
            if ($LASTEXITCODE -eq 0) {
                Write-Host "[MyRAG] Phat hien ban moi v$remoteVer (hien tai v$localVer). Dang tai..." -ForegroundColor Yellow
                $tmpZip = Join-Path $env:TEMP ("myrag-patch-" + [guid]::NewGuid().ToString("N") + ".zip")
                try {
                    Invoke-WebRequest -Uri ([string]$manifest.download_url) -OutFile $tmpZip -TimeoutSec 60 -UseBasicParsing
                    $sha = if ($manifest.sha256) { [string]$manifest.sha256 } else { "" }
                    & $PythonExe -c "import sys; from pathlib import Path; from myrag.updater import stage_update_zip_bytes, apply_staged_update_sync; r=Path(sys.argv[1]); stage_update_zip_bytes(Path(sys.argv[2]).read_bytes(), app_root=r, expected_sha256=sys.argv[3], target_version=sys.argv[4]); apply_staged_update_sync(r)" "$Root" "$tmpZip" "$sha" "$remoteVer"
                    if ($LASTEXITCODE -eq 0) {
                        Write-Host "[MyRAG] Da nang cap len v$remoteVer!" -ForegroundColor Green
                    }
                }
                finally {
                    Remove-Item $tmpZip -Force -ErrorAction SilentlyContinue
                }
            }
        }
    }
    catch {
        Write-Host "[MyRAG] Bo qua kiem tra cap nhat truc tuyen (khong co mang hoac server chua san sang)." -ForegroundColor DarkGray
    }
}

# Warn politely if placeholder API keys are still untouched (never print secret values)
if (Test-Path $EnvFile) {
    $hasPlaceholder = $false
    foreach ($line in (Get-Content $EnvFile -Encoding UTF8)) {
        if ($line -match '^(LLM_API_KEY|DECISION_MODEL_API_KEY|EMBEDDING_MODEL_API_KEY)\s*=\s*(your-.*|)$') {
            $hasPlaceholder = $true
            break
        }
    }
    if ($hasPlaceholder) {
        Write-Host ""
        Write-Host "[Luu y] Ban chua dien API Key vao file '.env'." -ForegroundColor Yellow
        Write-Host "        Hay mo file '.env' bang Notepad va dien 3 dong API key truoc khi chat." -ForegroundColor Yellow
        Write-Host ""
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
            if (_handle == IntPtr.Zero) { throw new Win32Exception(Marshal.GetLastWin32Error(), "CreateJobObject failed"); }
            var info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            int size = Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
            IntPtr ptr = Marshal.AllocHGlobal(size);
            try {
                Marshal.StructureToPtr(info, ptr, false);
                if (!SetInformationJobObject(_handle, JobObjectExtendedLimitInformation, ptr, (uint)size)) {
                    int err = Marshal.GetLastWin32Error();
                    CloseHandle(_handle);
                    _handle = IntPtr.Zero;
                    throw new Win32Exception(err, "SetInformationJobObject failed");
                }
            } finally {
                Marshal.FreeHGlobal(ptr);
            }
        }

        public void AddProcess(IntPtr processHandle)
        {
            if (_handle != IntPtr.Zero && processHandle != IntPtr.Zero) {
                AssignProcessToJobObject(_handle, processHandle);
            }
        }

        public void Dispose()
        {
            if (_handle != IntPtr.Zero) {
                CloseHandle(_handle);
                _handle = IntPtr.Zero;
            }
        }
    }
}
"@
}

$ApiHost = if ($Lan) { "0.0.0.0" } else { "127.0.0.1" }
$WebHost = if ($Lan) { "0.0.0.0" } else { "127.0.0.1" }
$FirstLaunch = $true

while ($true) {
    foreach ($Port in @($ApiPort, $WebPort)) {
        $Existing = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty OwningProcess -Unique
        if ($Existing) {
            throw "Cong $Port dang duoc su dung (PID $($Existing -join ', ')). Hay tat chuong trinh cu hoac khoi dong lai may."
        }
    }

    $Job = [MyRAG.ProcessJob]::new()
    $ApiProc = $null
    $WebProc = $null
    $RestartForUpdate = $false

    try {
        Write-Host "[MyRAG] Dang khoi dong may chu du lieu (FastAPI)..." -ForegroundColor Cyan
        $UvicornArgs = @("-m", "uvicorn", "myrag.api.main:app", "--host", $ApiHost, "--port", "$ApiPort")
        $ApiProc = Start-Process -FilePath $PythonExe -ArgumentList $UvicornArgs -WorkingDirectory $Root -NoNewWindow -PassThru
        $Job.AddProcess($ApiProc.Handle)

        $HealthUrl = "http://127.0.0.1:${ApiPort}/api/health"
        $Ready = $false
        for ($i = 0; $i -lt 40; $i++) {
            if ($ApiProc.HasExited) { throw "Backend thoat som voi ma loi $($ApiProc.ExitCode)." }
            try {
                $resp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2
                if ($resp.StatusCode -eq 200) { $Ready = $true; break }
            } catch { Start-Sleep -Milliseconds 500 }
        }
        if ($Ready) { Write-Host "[MyRAG] Backend san sang." -ForegroundColor Green }

        $env:INTERNAL_API_URL = "http://127.0.0.1:${ApiPort}"
        $env:HOSTNAME = $WebHost
        $env:PORT = "$WebPort"
        $env:NODE_ENV = "production"

        Write-Host "[MyRAG] Dang khoi dong giao dien Web..." -ForegroundColor Cyan
        $WebProc = Start-Process -FilePath $NodeExe -ArgumentList @($FrontendServer) -WorkingDirectory $FrontendDir -NoNewWindow -PassThru
        $Job.AddProcess($WebProc.Handle)

        $UiUrl = "http://localhost:${WebPort}"
        for ($i = 0; $i -lt 30; $i++) {
            if ($WebProc.HasExited) { throw "Giao dien Web thoat som voi ma loi $($WebProc.ExitCode)." }
            try {
                $wresp = Invoke-WebRequest -Uri $UiUrl -UseBasicParsing -TimeoutSec 2
                if ($wresp.StatusCode -ge 200 -and $wresp.StatusCode -lt 500) { break }
            } catch { Start-Sleep -Milliseconds 300 }
        }

        Write-Host ""
        Write-Host "============================================================" -ForegroundColor DarkCyan
        Write-Host "  MyRAG DANG CHAY" -ForegroundColor Green
        Write-Host "  Mo trinh duyet tai : $UiUrl" -ForegroundColor Cyan
        Write-Host "  Thu muc tai lieu   : $DefaultVault" -ForegroundColor White
        Write-Host "  De TAT ung dung    : Nhan nut [X] dong cua so nay." -ForegroundColor Yellow
        Write-Host "============================================================" -ForegroundColor DarkCyan
        Write-Host ""

        if ($FirstLaunch -and -not $NoBrowser) {
            Start-Process $UiUrl | Out-Null
        }
        $FirstLaunch = $false

        while (-not $WebProc.HasExited -and -not $ApiProc.HasExited) {
            Start-Sleep -Milliseconds 300
        }

        if ((Test-Path $ReadyFile) -and (Test-Path $RestartFlag)) {
            $RestartForUpdate = $true
        }
    }
    finally {
        Write-Host "`n[MyRAG] Dang dung tien trinh..." -ForegroundColor Yellow
        if ($null -ne $Job) { $Job.Dispose() }
        foreach ($Proc in @($WebProc, $ApiProc)) {
            if ($null -ne $Proc -and -not $Proc.HasExited) {
                & taskkill /PID $Proc.Id /T /F 2>$null | Out-Null
            }
        }
        Start-Sleep -Milliseconds 500
    }

    if ($RestartForUpdate) {
        Apply-StagedUpdate | Out-Null
        Write-Host "[MyRAG] Dang khoi dong lai sau khi cap nhat..." -ForegroundColor Cyan
        continue
    }
    break
}
Write-Host "[MyRAG] Da tat hoan toan." -ForegroundColor Green
