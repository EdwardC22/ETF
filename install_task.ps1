param(
    [ValidateSet("Install", "Uninstall", "Status")]
    [string]$Action = "Install",
    [string]$Time = "10:05"
)

$ErrorActionPreference = "Stop"
$TaskName = "ETF_Daily_Share_Sync"
$WorkDir = $PSScriptRoot
$BatPath = Join-Path $WorkDir "run_daily.bat"

if ($Action -eq "Status") {
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $task) {
        Write-Host "任务 [$TaskName] 尚未安装。"
        exit 0
    }
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    Write-Host "任务名称: $($task.TaskName)"
    Write-Host "当前状态: $($task.State)"
    Write-Host "上次运行: $($info.LastRunTime) (返回码: $($info.LastTaskResult))"
    Write-Host "下次运行: $($info.NextRunTime)"
    exit 0
}

if ($Action -eq "Uninstall") {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "已卸载定时任务 [$TaskName]。"
    } else {
        Write-Host "任务 [$TaskName] 不存在，无需卸载。"
    }
    exit 0
}

if (-not (Test-Path $BatPath)) {
    Write-Error "未找到批处理文件: $BatPath"
    exit 1
}

$parsedTime = [datetime]::ParseExact($Time, "HH:mm", $null)
$taskTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At $parsedTime
$taskAction = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$BatPath`"" -WorkingDirectory $WorkDir
$taskSettings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
$taskPrincipal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $taskAction `
    -Trigger $taskTrigger `
    -Settings $taskSettings `
    -Principal $taskPrincipal `
    -Description "每个工作日自动从上交所/深交所获取 ETF 每日份额并更新本地看板数据库与变动报表" `
    -Force | Out-Null

$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Host "已注册定时任务 [$TaskName]（每周一至周五 $Time 执行，对应北京时间提前 1 小时）。"
Write-Host "下次运行时间: $($info.NextRunTime)"
