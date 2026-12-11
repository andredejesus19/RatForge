# Descobre o VID/PID do mouse (dongle 2.4 GHz e Bluetooth).
# Duplo clique neste arquivo, ou no PowerShell:  .\descobrir_mouse.ps1
#Requires -Version 5.1

$ErrorActionPreference = "Continue"

Write-Host ""
Write-Host "Mouses, receptores HID e dispositivos Bluetooth presentes" -ForegroundColor Cyan
Write-Host "Copie a linha verde (VID_xxxx&PID_yyyy) para o campo Identificador do Mouse."
Write-Host "Dongle e Bluetooth quase sempre têm IDs diferentes: use os dois, separados por vírgula."
Write-Host ""

$devices = Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object {
    $_.Class -in @("Mouse", "HIDClass", "Bluetooth") -and $_.FriendlyName
}

if (-not $devices) {
    Write-Host "Get-PnpDevice não retornou nada. Tentando WMI..." -ForegroundColor Yellow
    Get-CimInstance Win32_PnPEntity | Where-Object {
        $_.Status -eq "OK" -and $_.PNPClass -in @("Mouse", "HIDClass", "Bluetooth")
    } | ForEach-Object {
        Write-Host $_.Name -ForegroundColor White
        Write-Host "  ID: $($_.PNPDeviceID)"
        if ($_.PNPDeviceID -match "VID_[0-9A-F]{4}&PID_[0-9A-F]{4}") {
            Write-Host "  Use este identificador: $($Matches[0].ToUpper())" -ForegroundColor Green
        }
        Write-Host ""
    }
} else {
    foreach ($device in $devices) {
        $hardwareIds = @()
        try {
            $property = Get-PnpDeviceProperty -InstanceId $device.InstanceId -KeyName "DEVPKEY_Device_HardwareIds" -ErrorAction Stop
            $hardwareIds = @($property.Data) | Where-Object { $_ }
        } catch {
            $hardwareIds = @($device.InstanceId)
        }

        $vidPid = $null
        foreach ($id in $hardwareIds) {
            if ($id -match "VID_[0-9A-F]{4}&PID_[0-9A-F]{4}") {
                $vidPid = $Matches[0].ToUpper()
                break
            }
        }

        Write-Host $device.FriendlyName -ForegroundColor White
        Write-Host "  Classe: $($device.Class)    Status: $($device.Status)"
        if ($vidPid) {
            Write-Host "  Use este identificador: $vidPid" -ForegroundColor Green
        } else {
            Write-Host "  Sem VID/PID clássico. Copie o Hardware ID abaixo se for o seu mouse." -ForegroundColor DarkYellow
        }
        foreach ($id in $hardwareIds) {
            Write-Host "  Hardware ID: $id"
        }
        Write-Host ""
    }
}

Write-Host "Pelo Gerenciador de Dispositivos, se preferir:" -ForegroundColor Cyan
Write-Host "  1. Win+X, Gerenciador de Dispositivos"
Write-Host "  2. Abra 'Mouses e outros dispositivos apontadores' e também 'Dispositivos de interface humana'"
Write-Host "  3. Clique com o botão direito no mouse ou no receptor USB, Propriedades, aba Detalhes"
Write-Host "  4. Em Propriedade, escolha 'IDs de hardware'"
Write-Host "  5. Copie o trecho VID_xxxx&PID_yyyy da primeira linha"
Write-Host ""
Write-Host "Para separar Bluetooth do dongle: desligue um dos dois, rode o script, anote o ID,"
Write-Host "depois faça o contrário. O identificador some da lista quando o aparelho não está presente."
Write-Host ""
Read-Host "Pressione Enter para fechar"
