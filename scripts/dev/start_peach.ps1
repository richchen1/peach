[CmdletBinding()]
param(
    [ValidateSet('master', 'dev', 'mobile')]
    [string]$Profile = 'dev',
    [string]$DataRoot = '',
    [switch]$Lan
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path

if (-not $DataRoot) {
    if ($env:PEACH_DATA_ROOT) {
        $DataRoot = $env:PEACH_DATA_ROOT
    } else {
        $Cursor = $RepoRoot
        for ($i = 0; $i -lt 4; $i++) {
            $Parent = Split-Path -Parent $Cursor
            if (-not $Parent -or $Parent -eq $Cursor) { break }
            $Candidate = Join-Path $Parent 'peach-data'
            if (Test-Path -LiteralPath $Candidate -PathType Container) {
                $DataRoot = $Candidate
                break
            }
            $Cursor = $Parent
        }
    }
}

if (-not $DataRoot) {
    throw '找不到共用的 peach-data 目录；请传入 -DataRoot 或设置 PEACH_DATA_ROOT。'
}

switch ($Profile) {
    'master' {
        $Port = 8900
        $BindHost = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
        $ExtraArgs = @('--no-ledger-sync')
    }
    'dev' {
        $Port = 8081
        $BindHost = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
        $ExtraArgs = @('--no-mdns', '--no-ledger-sync')
    }
    'mobile' {
        $Port = 8082
        $BindHost = '0.0.0.0'
        $ExtraArgs = @('--no-mdns', '--no-ledger-sync')
    }
}

$env:PEACH_DATA_ROOT = (Resolve-Path -LiteralPath $DataRoot).Path
$env:PEACH_HOST = $BindHost
$env:PEACH_PORT = [string]$Port

Write-Host "Peach profile : $Profile"
Write-Host "Data root     : $env:PEACH_DATA_ROOT"
Write-Host "Listen        : http://${BindHost}:${Port}"

if ($Profile -eq 'mobile') {
    $LanIps = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
        Select-Object -ExpandProperty IPAddress
    foreach ($Ip in $LanIps) {
        Write-Host "Mobile HTTP   : http://${Ip}:${Port}/"
    }
}

$PeachExe = Join-Path $RepoRoot '.venv\Scripts\peach.exe'
if (Test-Path -LiteralPath $PeachExe -PathType Leaf) {
    & $PeachExe serve --host $BindHost --port $Port @ExtraArgs
} else {
    & uv run --project $RepoRoot peach serve --host $BindHost --port $Port @ExtraArgs
}
exit $LASTEXITCODE
