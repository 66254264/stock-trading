<#
.SYNOPSIS
    量化交易系统 — 服务管理脚本

.DESCRIPTION
    支持 start / stop / restart / status 四个子命令

.EXAMPLE
    .\service.ps1 start              # 模拟盘模式启动（默认）
    .\service.ps1 start -Mode live   # 实盘模式启动
    .\service.ps1 start -Mode web-only  # 仅 Web 服务
    .\service.ps1 stop               # 停止服务
    .\service.ps1 restart            # 重启服务
    .\service.ps1 status             # 查看运行状态
#>

param(
    [Parameter(Position = 0, Mandatory = $true)]
    [ValidateSet("start", "stop", "restart", "status")]
    [string]$Action,

    [Parameter()]
    [ValidateSet("paper", "live", "web-only")]
    [string]$Mode = "paper",

    [Parameter()]
    [int]$Port = 8550
)

# ── 路径配置 ────────────────────────────────────────────────
$ROOT      = Split-Path -Parent $MyInvocation.MyCommand.Path
$VENV      = Join-Path $ROOT ".venv\Scripts\python.exe"
$MAIN      = Join-Path $ROOT "main.py"
$LOGS_DIR  = Join-Path $ROOT "logs"
$PID_FILE  = Join-Path $ROOT "state\service.pid"
$LOG_FILE  = Join-Path $LOGS_DIR "service.log"

# ── 工具函数 ─────────────────────────────────────────────────
function Write-Log {
    param([string]$Msg, [string]$Level = "INFO")
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $line = "[$ts][$Level] $Msg"
    Write-Host $line
    Add-Content -Path $LOG_FILE -Value $line -Encoding UTF8
}

function Ensure-Dirs {
    if (-not (Test-Path $LOGS_DIR))              { New-Item -ItemType Directory -Path $LOGS_DIR -Force | Out-Null }
    if (-not (Test-Path (Split-Path $PID_FILE))) { New-Item -ItemType Directory -Path (Split-Path $PID_FILE) -Force | Out-Null }
}

function Get-ServicePid {
    if (Test-Path $PID_FILE) {
        $raw = Get-Content $PID_FILE -ErrorAction SilentlyContinue
        if ($raw -match '^\d+$') { return [int]$raw }
    }
    return $null
}

function Is-Running {
    $pid = Get-ServicePid
    if ($null -eq $pid) { return $false }
    $proc = Get-Process -Id $pid -ErrorAction SilentlyContinue
    return ($null -ne $proc)
}

function Save-Pid([int]$Id) {
    Set-Content -Path $PID_FILE -Value $Id -Encoding ASCII
}

function Remove-PidFile {
    if (Test-Path $PID_FILE) { Remove-Item $PID_FILE -Force }
}

# ── 检查运行时 ────────────────────────────────────────────────
function Assert-Python {
    if (-not (Test-Path $VENV)) {
        Write-Log "未找到虚拟环境 Python: $VENV" "ERROR"
        Write-Log "请先执行: python -m venv .venv && .venv\Scripts\pip install -r requirements.txt" "ERROR"
        exit 1
    }
}

# ── 子命令实现 ────────────────────────────────────────────────
function Start-Service {
    Ensure-Dirs
    Assert-Python

    if (Is-Running) {
        $existPid = Get-ServicePid
        Write-Log "服务已在运行（PID=$existPid），请先执行 stop 或使用 restart。" "WARN"
        exit 0
    }

    # 构建启动参数
    $args = @($MAIN, "--mode", $Mode, "--port", $Port)

    $startTs = Get-Date -Format "yyyy-MM-dd_HH-mm-ss"
    $stdoutLog = Join-Path $LOGS_DIR "stdout_$startTs.log"

    Write-Log "启动服务 [模式=$Mode, 端口=$Port]..."
    Write-Log "标准输出日志: $stdoutLog"

    $proc = Start-Process `
        -FilePath $VENV `
        -ArgumentList $args `
        -WorkingDirectory $ROOT `
        -RedirectStandardOutput $stdoutLog `
        -RedirectStandardError  $stdoutLog `
        -NoNewWindow `
        -PassThru

    if ($null -eq $proc) {
        Write-Log "启动失败，进程未创建。" "ERROR"
        exit 1
    }

    Save-Pid $proc.Id
    Write-Log "服务已启动，PID=$($proc.Id)"
    Write-Log "访问地址: http://127.0.0.1:$Port"
    Write-Log "使用 '.\service.ps1 status' 查看状态，'.\service.ps1 stop' 停止服务"
}

function Stop-Service {
    Ensure-Dirs

    if (-not (Is-Running)) {
        Write-Log "服务未在运行，无需停止。" "WARN"
        Remove-PidFile
        exit 0
    }

    $pid = Get-ServicePid
    Write-Log "正在停止服务（PID=$pid）..."

    try {
        # 先温和地发送关闭信号（Ctrl+C 等价）
        $proc = Get-Process -Id $pid -ErrorAction Stop

        # 尝试温和停止（等待最多 10 秒）
        $proc.CloseMainWindow() | Out-Null
        $exited = $proc.WaitForExit(10000)

        if (-not $exited) {
            Write-Log "温和停止超时，强制终止..." "WARN"
            Stop-Process -Id $pid -Force
        }

        Remove-PidFile
        Write-Log "服务已停止（PID=$pid）"
    }
    catch {
        Write-Log "停止时发生异常: $_" "ERROR"
        # PID 文件已失效，清除
        Remove-PidFile
    }
}

function Restart-Service {
    Write-Log "重启服务..."
    Stop-Service
    Start-Sleep -Seconds 2
    Start-Service
}

function Show-Status {
    Ensure-Dirs

    $pid = Get-ServicePid
    if ($null -eq $pid) {
        Write-Host ""
        Write-Host "  状态: ○ 未运行（无 PID 文件）" -ForegroundColor DarkGray
        Write-Host ""
        return
    }

    $proc = Get-Process -Id $pid -ErrorAction SilentlyContinue
    Write-Host ""
    if ($null -ne $proc) {
        $elapsed = (Get-Date) - $proc.StartTime
        $mem     = [math]::Round($proc.WorkingSet64 / 1MB, 1)
        Write-Host "  状态:    ● 运行中" -ForegroundColor Green
        Write-Host "  PID:     $pid"
        Write-Host "  运行时长: $([int]$elapsed.TotalHours)h $($elapsed.Minutes)m $($elapsed.Seconds)s"
        Write-Host "  内存占用: ${mem} MB"
        Write-Host "  访问地址: http://127.0.0.1:$Port"
    }
    else {
        Write-Host "  状态: ✗ 异常（PID=$pid 进程不存在，残留 PID 文件）" -ForegroundColor Red
        Write-Host "  提示: 执行 '.\service.ps1 stop' 清理后重新启动"
    }
    Write-Host ""
}

# ── 入口分发 ─────────────────────────────────────────────────
switch ($Action) {
    "start"   { Start-Service }
    "stop"    { Stop-Service }
    "restart" { Restart-Service }
    "status"  { Show-Status }
}
