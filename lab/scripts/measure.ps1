param(
  [string]$Out = "results/lab.csv",
  [int]$IntervalSec = 15,
  [int]$DurationSec = 0
)
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $Out
if ($dir) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
"timestamp,container,cpu_percent,mem_usage,mem_percent,net_io,block_io" | Set-Content -Encoding UTF8 $Out
$deadline = if ($DurationSec -gt 0) { (Get-Date).AddSeconds($DurationSec) } else { [datetime]::MaxValue }
Write-Host "Sampling docker stats every ${IntervalSec}s into $Out (Ctrl+C to stop)"
while ((Get-Date) -lt $deadline) {
  $ts = (Get-Date).ToString("yyyy-MM-ddTHH:mm:ss")
  docker stats --no-stream --format "{{json .}}" | ForEach-Object {
    $s = $_ | ConvertFrom-Json
    $mem = $s.MemUsage -replace " ", ""
    $line = '{0},{1},{2},{3},{4},{5},{6}' -f $ts, $s.Name, ($s.CPUPerc -replace '%',''), $mem, ($s.MemPerc -replace '%',''), $s.NetIO, $s.BlockIO
    Add-Content -Path $Out -Value $line
  }
  Start-Sleep -Seconds $IntervalSec
}
docker system df | Out-File -Append -Encoding UTF8 ($Out -replace '\.csv$', '-df.txt')
Write-Host "Done. Disk snapshot appended."
