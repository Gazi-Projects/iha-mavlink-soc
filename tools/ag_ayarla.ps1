# Iki bilgisayarli LAN demosu icin Windows Guvenlik Duvari kurallarini acar.
# HEDEF makinede (backend + drone calisan bilgisayar) Yonetici PowerShell
# penceresinde BIR KEZ calistirilir:
#
#   powershell -ExecutionPolicy Bypass -File tools\ag_ayarla.ps1
#
# Actigi portlar:
#   UDP 14560  - drone -> backend telemetri
#   UDP 14561  - operator/saldirgan -> backend komut
#   UDP 14570  - backend -> panel (yerel, pratikte disaridan gelmez)
#   UDP 14571  - backend -> drone (yerel, pratikte disaridan gelmez)
#   TCP 8000   - SOC paneli (http://<bu-makinenin-ip-si>:8000)
#
# Kaldirmak icin: powershell -ExecutionPolicy Bypass -File tools\ag_ayarla.ps1 -Kaldir

param(
    [switch]$Kaldir
)

$kurallar = @(
    @{ Ad = "IHA_SOC_UDP_14560"; Protokol = "UDP"; Port = 14560 },
    @{ Ad = "IHA_SOC_UDP_14561"; Protokol = "UDP"; Port = 14561 },
    @{ Ad = "IHA_SOC_UDP_14570"; Protokol = "UDP"; Port = 14570 },
    @{ Ad = "IHA_SOC_UDP_14571"; Protokol = "UDP"; Port = 14571 },
    @{ Ad = "IHA_SOC_TCP_8000";  Protokol = "TCP"; Port = 8000  }
)

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "Bu betik Yonetici olarak calistirilmali (PowerShell'i 'Yonetici olarak calistir' ile acin)." -ForegroundColor Red
    exit 1
}

foreach ($k in $kurallar) {
    if ($Kaldir) {
        Remove-NetFirewallRule -DisplayName $k.Ad -ErrorAction SilentlyContinue
        Write-Host "Kaldirildi: $($k.Ad)"
    } else {
        if (Get-NetFirewallRule -DisplayName $k.Ad -ErrorAction SilentlyContinue) {
            Write-Host "Zaten var: $($k.Ad)"
            continue
        }
        New-NetFirewallRule -DisplayName $k.Ad -Direction Inbound -Protocol $k.Protokol `
            -LocalPort $k.Port -Action Allow | Out-Null
        Write-Host "Eklendi: $($k.Ad) ($($k.Protokol)/$($k.Port))"
    }
}

if (-not $Kaldir) {
    Write-Host ""
    Write-Host "Bu makinenin IP adresleri:" -ForegroundColor Cyan
    Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notmatch "Loopback" } |
        Select-Object InterfaceAlias, IPAddress | Format-Table -AutoSize
    Write-Host "Bu IP'lerden birini diger bilgisayarda --target / --out olarak kullanin." -ForegroundColor Cyan
}
