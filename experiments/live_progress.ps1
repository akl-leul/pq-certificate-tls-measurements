# Live progress view of the E2 to E6 run. Reads the job log only, changes nothing. Ctrl+C to stop.
$raw = Join-Path $PSScriptRoot "..\data\raw"
$totals = [ordered]@{ E2 = 36; E3 = 48; E4 = 12; E5 = 18; E6 = 12 }
$names = @{ E2 = "certificate size sweep"; E3 = "TCP initial window"; E4 = "certificate compression"; E5 = "hybrid key exchange"; E6 = "server write mode" }
function Get-Bar($done, $total) {
    $n = [int][math]::Floor(30 * $done / $total)
    return "[" + ("#" * $n) + ("." * (30 - $n)) + "] " + ("{0,3}%  {1,3}/{2}" -f [int][math]::Floor(100 * $done / $total), $done, $total)
}
$start = $null; $startCount = 0
while ($true) {
    $lines = @(Get-Content (Join-Path $raw "jobs_done_v2.jsonl") -ErrorAction SilentlyContinue)
    if ($null -eq $start) { $start = Get-Date; $startCount = $lines.Count }
    Clear-Host
    Write-Host "Paper 2 experiments, updated $(Get-Date -Format HH:mm:ss) (refreshes every 5 s)"
    Write-Host ""
    Write-Host ("E0  {0,-26} {1}" -f "baseline, no delay", (Get-Bar 1 1))
    Write-Host ("E1  {0,-26} {1}" -f "main delay and loss test", (Get-Bar 1 1))
    $sum = 0; $all = 0
    foreach ($k in $totals.Keys) {
        $d = @($lines | Where-Object { $_ -like "*`"$k|*" }).Count
        $sum += $d; $all += $totals[$k]
        Write-Host ("{0}  {1,-26} {2}" -f $k, $names[$k], (Get-Bar $d $totals[$k]))
    }
    Write-Host ""
    Write-Host ("Re-run total                   {0}" -f (Get-Bar $sum $all))
    $gained = $lines.Count - $startCount
    $mins = ((Get-Date) - $start).TotalMinutes
    if ($gained -ge 3 -and $sum -lt $all) {
        Write-Host ("Estimated time left: about {0} minutes" -f [int][math]::Ceiling(($all - $sum) * $mins / $gained))
    } elseif ($sum -lt $all) {
        Write-Host "Estimated time left: measuring..."
    }
    if ($sum -ge $all) { Write-Host "All experiments finished."; break }
    Start-Sleep -Seconds 5
}
