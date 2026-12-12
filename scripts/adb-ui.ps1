# adb 无线调试 UI 驱动小工具（点 Winlator 的界面用）
# 用法： . .\scripts\adb-ui.ps1   然后 Show-Ui / Tap-Text 'Containers' / Wait-Text '...'

function Get-UiNodes {
    param([string]$Remote = '/sdcard/window_dump.xml')

    adb shell uiautomator dump $Remote --compressed 2>$null | Out-Null
    $raw = adb shell cat $Remote 2>$null
    if (-not $raw) { return @() }
    $txt = ($raw -join "`n") -replace "`r", ''
    $start = $txt.IndexOf('<?xml')
    if ($start -lt 0) { return @() }
    try { [xml]$doc = $txt.Substring($start) } catch { return @() }

    foreach ($n in $doc.SelectNodes('//node')) {
        $b = [string]$n.bounds
        if ($b -match '\[(\d+),(\d+)\]\[(\d+),(\d+)\]') {
            $x1 = [int]$Matches[1]; $y1 = [int]$Matches[2]
            $x2 = [int]$Matches[3]; $y2 = [int]$Matches[4]
            [pscustomobject]@{
                Text      = [string]$n.text
                Desc      = [string]$n.'content-desc'
                Class     = [string]$n.class
                Clickable = [string]$n.clickable
                X1 = $x1; Y1 = $y1; X2 = $x2; Y2 = $y2
                Cx = [int](($x1 + $x2) / 2)
                Cy = [int](($y1 + $y2) / 2)
            }
        }
    }
}

function Show-Ui {
    Get-UiNodes | Where-Object { $_.Text -or $_.Desc } |
        Select-Object Text, Desc, Class, Clickable, Cx, Cy |
        Format-Table -AutoSize
}

function Tap-Point([int]$x, [int]$y) {
    adb shell input tap $x $y | Out-Null
    Start-Sleep -Milliseconds 600
}

function Tap-Text {
    param([string]$Text, [switch]$Contains)
    $nodes = Get-UiNodes
    $hit = $nodes | Where-Object {
        if ($Contains) { $_.Text -like "*$Text*" -or $_.Desc -like "*$Text*" }
        else { $_.Text -eq $Text -or $_.Desc -eq $Text }
    } | Select-Object -First 1

    if (-not $hit) { return $false }
    Tap-Point $hit.Cx $hit.Cy
    return $true
}

function Wait-Text {
    param([string]$Text, [int]$TimeoutSec = 120, [switch]$Contains)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        $nodes = Get-UiNodes
        $hit = $nodes | Where-Object {
            if ($Contains) { $_.Text -like "*$Text*" -or $_.Desc -like "*$Text*" }
            else { $_.Text -eq $Text -or $_.Desc -eq $Text }
        } | Select-Object -First 1
        if ($hit) { return $hit }
        Start-Sleep -Seconds 2
    }
    return $null
}

function Get-FocusedActivity {
    (adb shell dumpsys activity activities 2>$null | Select-String 'mResumedActivity' | Select-Object -First 1).ToString().Trim()
}

function Start-Pkg([string]$activity = '') {
    if ($activity) { adb shell am start -n $activity | Out-Null }
    else { adb shell monkey -p com.winlator -c android.intent.category.LAUNCHER 1 2>$null | Out-Null }
    Start-Sleep -Seconds 2
}
