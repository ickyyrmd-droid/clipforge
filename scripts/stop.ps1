# Stops the ClipForge backend (port 8000) and frontend (port 3000).
$ports = 8000, 3000
foreach ($port in $ports) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
        if ($p -and ($p.ProcessName -in @("python", "node"))) {
            Write-Host "Stopping $($p.ProcessName) (PID $($p.Id)) on port $port"
            taskkill /T /F /PID $p.Id | Out-Null
        } elseif ($p) {
            Write-Host "Port $port is used by $($p.ProcessName) (PID $($p.Id)) - not a ClipForge process, leaving it alone."
        }
    }
}
Get-Process cmd -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like "ClipForge*" } | ForEach-Object { taskkill /T /F /PID $_.Id | Out-Null }
Write-Host "ClipForge Studio stopped."
