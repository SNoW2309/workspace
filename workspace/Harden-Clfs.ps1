<#
.SYNOPSIS
    Harden-Clfs.ps1 - настройка политики безопасности Windows, снижающая
    достижимость уязвимости CVE-2026-20820 (переполнение буфера в clfs.sys).

.DESCRIPTION
    Скрипт реализует метод закрытия уязвимости средствами политики
    безопасности ОС: переводит драйвер общего журнала (CLFS) в режим
    принудительной аутентификации файлов журналов, сокращает привилегии,
    используемые цепочками локального повышения прав, включает контрольные
    механизмы выполнения кода ядра (HVCI/VBS), правила Attack Surface
    Reduction и аудит, а также подтверждает факт установки исправления.

    Перед применением состояние узла сохраняется в JSON-снимок
    (state_before.json), после применения - в state_after.json, что
    обеспечивает демонстрацию «что было и что стало» и возврат настроек.

.PARAMETER Mode
    Audit   - только диагностика, изменения не выполняются;
    Apply   - применение эталонной политики (сначала снимок «было»);
    Verify  - сравнение снимков «было/стало» и оценка соответствия;
    Restore - возврат настроек по снимку state_before.json.

.PARAMETER WorkDir
    Каталог для снимков состояния, резервных копий и журнала.

.PARAMETER ClfsMode
    Требуемый режим аутентификации CLFS: 0 - принудительно,
    1 - обучающий режим, 2 - отключено.

.PARAMETER TransitionDays
    Срок перехода (EnforcementTransitionPeriod) в днях.

.PARAMETER TrimBackupRestore
    Дополнительно сокращает SeBackupPrivilege/SeRestorePrivilege.

.PARAMETER AuthenticateStaleLogs
    Выполняет fsutil clfs authenticate для журналов .blf без кодов.

.EXAMPLE
    .\Harden-Clfs.ps1 -Mode Audit
    .\Harden-Clfs.ps1 -Mode Apply -TrimBackupRestore
    .\Harden-Clfs.ps1 -Mode Verify
    .\Harden-Clfs.ps1 -Mode Restore

.NOTES
    Требуется сеанс от имени администратора (Built-in LocalAccount).
    Для доменной среды эталонные значения переносятся в GPO
    (Административные шаблоны -> Система -> Файловая система) -
    см. $WorkDir\reference.inf и пояснения в тексте работы.
    Имя автора: учебный курс «Безопасность ОС», вариант CLFS/Kernel.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [ValidateSet('Audit', 'Apply', 'Verify', 'Restore')]
    [string] $Mode = 'Audit',

    [string] $WorkDir = 'C:\KernelPolicy',

    [ValidateSet(0, 1, 2)]
    [int] $ClfsMode = 0,

    [ValidateRange(0, 365)]
    [int] $TransitionDays = 7,

    [ValidateSet('Enable', 'Warn', 'Disable')]
    [string] $AsrAction = 'Warn',

    [switch] $TrimBackupRestore,
    [switch] $AuthenticateStaleLogs
)

# 0. Константы эталонной политики

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Continue'

# Требуемые (исправленные) сборки ОС по данным Microsoft для CVE-2026-20820
$FixedBuilds = [ordered]@{
    'Windows 10 1607 / Server 2016' = '10.0.14393.8783'
    'Windows 10 1809 / Server 2019' = '10.0.17763.8276'
    'Windows 10 21H2'               = '10.0.19044.6809'
    'Windows 10 22H2'               = '10.0.19045.6809'
    'Windows 11 23H2'               = '10.0.22631.6491'
    'Windows 11 24H2'               = '10.0.26100.7623'
    'Windows 11 25H2'               = '10.0.26200.7623'
    'Windows Server 2025'           = '10.0.26100.32261'
}
$FixedKb = 'KB5074109 (кумулятивное обновление от 13.01.2026)'

# Минимальная версия драйвера общего журнала, содержащая исправление
$FixedClfsVersion = [Version]'10.0.26100.7623'

# Идентификаторы привилегий и их этальные владельцы (только администраторы)
$PrivilegeTemplate = [ordered]@{
    SeCreateSymbolicLinkPrivilege = '*S-1-5-32-544'   # создание символьных связей
    SeDebugPrivilege              = '*S-1-5-32-544'
    SeLoadDriverPrivilege         = '*S-1-5-32-544'
    SeBackupPrivilege             = '*S-1-5-32-544,*S-1-5-32-569'
    SeRestorePrivilege            = '*S-1-5-32-544,*S-1-5-32-569'
}
# Правило ASR «Блокировать выполнение исполняемых файлов, если они не
# соответствуют критерию распространённости, возраста или списка доверенных»
$AsrPrevalence = '01443614-c743-4d7e-9fc9-da2db46eb97c'

$ClfsAuthKey   = 'HKLM:\SYSTEM\CurrentControlSet\Services\CLFS\Authentication'
$ClfsParamKey  = 'HKLM:\SYSTEM\CurrentControlSet\Services\CLFS\Parameters'
$ClfsPolKey    = 'HKLM:\SYSTEM\CurrentControlSet\Policies'
$DevModeKey    = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock'
$DgKey         = 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard'
$HvciKey       = "$DgKey\Scenarios\HypervisorEnforcedCodeIntegrity"
$AuditSysKey   = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Audit'
$CrashKey      = 'HKLM:\SYSTEM\CurrentControlSet\Control\CrashControl'
$ClfsDriver    = Join-Path $env:SystemRoot 'System32\drivers\clfs.sys'

$BeforeFile    = Join-Path $WorkDir 'state_before.json'
$AfterFile     = Join-Path $WorkDir 'state_after.json'
$SecInfBackup  = Join-Path $WorkDir 'privileges_backup.inf'
$SecInfRef     = Join-Path $WorkDir 'reference.inf'
$LogFile       = Join-Path $WorkDir ("harden-clfs_{0}.log" -f (Get-Date -Format 'yyyyMMdd'))

# 1. Служебные функции

function Write-Log {
    param([string] $Message, [ValidateSet('INFO', 'WARN', 'ERROR')][string] $Level = 'INFO')
    $line = '{0}  [{1,-5}] {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
    Write-Host $line
    if (Test-Path $WorkDir) { Add-Content -Path $LogFile -Value $line -Encoding UTF8 }
}

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $pr = New-Object Security.Principal.WindowsPrincipal $id
    if (-not $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Log 'Требуются права администратора: перезапустите сеанс в возвышенном режиме.' 'ERROR'
        exit 1
    }
}

function Get-RegValue {
    param([string] $Path, [string] $Name, [string] $Default = '<не задано>')
    if (-not (Test-Path $Path)) { return $Default }
    $v = (Get-ItemProperty -Path $Path -ErrorAction SilentlyContinue).$Name
    if ($null -eq $v) { return $Default }
    return $v
}

function Get-ProductCaption {
    $sw    = [Environment]::OSVersion.Version
    $srv   = (Get-CimInstance Win32_OperatingSystem).ProductType -ne 1
    $name  = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion').ProductName
    $dver  = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion').DisplayVersion
    if ($srv) { return "$name (сборка $($sw.Build) $dver)" }
    return "$name $dver"
}

function Get-HvciState {
    try {
        $dg = Get-CimInstance -Namespace 'root\Microsoft\Windows\DeviceGuard' `
              -ClassName Win32_DeviceGuard -ErrorAction Stop
        $run = $dg.SecurityServicesRunning -join ','
        $vbs = switch ($dg.VirtualizationBasedSecurityStatus) {
            0 { 'выключен' } 1 { 'требуется безопасная загрузка' }
            2 { 'работает' }  default { 'неизвестно' } }
        if ($run -match '(^|,)2(,|$)') { return "работает (VBS: $vbs)" }
        return "не работает (VBS: $vbs, службы: $run)"
    } catch { return '<недоступно>' }
}

function Export-PolicySnapshot {
    # экспортирует текущую локальную политику в INF-файл и возвращает путь к нему
    $tmp = Join-Path $env:TEMP 'harden_clfs_policy.inf'
    secedit /export /cfg $tmp /quiet | Out-Null
    if (-not (Test-Path $tmp)) { return $null }
    return $tmp
}

function Get-UserRightsText {
    param([string] $InfPath, [string] $Name)
    if (-not $InfPath) { return '<ошибка secedit>' }
    $line = Select-String -Path $InfPath -Pattern ('^\s*' + $Name + '\s*=') | Select-Object -First 1
    if (-not $line) { return '<не задано>' }
    return ($line.Line -split '=', 2)[1].Trim()
}

function Get-AsrState {
    try {
        $p = Get-MpPreference
        $i = [Array]::IndexOf($p.AttackSurfaceReductionRules_Ids, $AsrPrevalence)
        if ($i -lt 0) { return '<не настроено>' }
        return switch ([int]$p.AttackSurfaceReductionRules_Actions[$i]) {
            0 { 'Disable' } 1 { 'Enable (блокировка)' }
            2 { 'Audit (предупреждение)' } default { 'иное' } }
    } catch { return '<Defender недоступен>' }
}

function Get-AuditSubcategory {
    param([string] $Subcategory)
    $r = (auditpol /get /subcategory:"$Subcategory" /r) | Select-Object -Skip 1
    if (-not $r) { return '<нет>' }
    $row = @($r)[0]
    $c = ($row -split ',')[2].Trim('"')
    return $c
}

# 2. Снимок состояния узла (было / станет)

function Get-HostState {
    $st = [ordered]@{}

    # --- 2.1 Аутентификация журналов CLFS --------------------------------
    $m = Get-RegValue -Path $ClfsAuthKey -Name 'Mode' -Default $null
    $st['CLFS:Authentication/Mode'] = switch ($m) {
        0       { '0 (принудительно)' }
        1       { '1 (обучающий)' }
        2       { '2 (отключено)' }
        $null   { '<не задано: обучающий режим>' }
        default { [string]$m }
    }
    $tp = Get-RegValue $ClfsAuthKey 'EnforcementTransitionPeriod' $null
    $st['CLFS:TransitionPeriodDays'] =
        if ($null -eq $tp) { '<по умолчанию 90>' } else { [math]::Round($tp / 86400, 1) }
    $st['Policy:ClfsAuthenticationChecking'] =
        Get-RegValue $ClfsPolKey 'ClfsAuthenticationChecking' '<не задано>'
    $st['CLFS:Parameters/FlushThreshold'] = Get-RegValue $ClfsParamKey 'FlushThreshold' '<не задано>'
    # поддержка аутентификации появляется только в сборках с обновлённым clfs.sys
    $fsu = ((cmd /c 'fsutil clfs 2>&1') -join ' ')
    $st['CLFS:AuthenticationSupported'] = if ($fsu -match 'authenticate') { 'да' } else { 'нет' }

    # --- 2.2 Режим разработчика и создание символьных связей -------------
    $st['DevMode:AllowDevelopmentWithoutDevLicense'] =
        Get-RegValue $DevModeKey 'AllowDevelopmentWithoutDevLicense' '<не задано>'
    $polInf = Export-PolicySnapshot
    foreach ($p in $PrivilegeTemplate.Keys) {
        $st["Right:$p"] = Get-UserRightsText -InfPath $polInf -Name $p
    }

    # --- 2.3 Контроль выполнения кода ядра -------------------------------
    $st['DeviceGuard:EnableVirtualizationBasedSecurity'] =
        Get-RegValue $DgKey 'EnableVirtualizationBasedSecurity' '<не задано>'
    $st['HVCI:Enabled']   = Get-RegValue $HvciKey 'Enabled' '<не задано>'
    $st['HVCI:Runtime']   = Get-HvciState
    $st['Defender:ASR-Prevalence'] = Get-AsrState

    # --- 2.4 Контролируемость ---------------------------------------------
    $st['Audit:ProcessCreation']       = Get-AuditSubcategory 'Process Creation'
    $st['Audit:FileSystem']            = Get-AuditSubcategory 'File System'
    $st['Audit:CommandLineLogging']    = Get-RegValue $AuditSysKey 'ProcessCreationIncludeCmdLine_Enabled' '<не задано>'
    $st['Dump:CrashDumpEnabled']       = Get-RegValue $CrashKey 'CrashDumpEnabled' '<не задано>'

    # --- 2.5 Инвентаризация файлов журналов в пользовательских каталогах --
    $blfPaths = @("$env:SystemDrive\Users", "$env:SystemDrive\Temp", $env:ProgramData)
    $blf = @(Get-ChildItem -Path $blfPaths -Filter '*.blf' -Recurse -Force `
               -ErrorAction SilentlyContinue)
    $st['Inventory:BlfFilesUserWritable'] = $blf.Count

    # --- 2.6 Версия ОС/драйвера и признак исправления ---------------------
    $osv = [Environment]::OSVersion.Version
    $st['OS:Product'] = Get-ProductCaption
    $st['OS:Build']   = '{0}.{1}.{2}.{3}' -f $osv.Major, $osv.Minor, $osv.Build, $osv.Revision
    if (Test-Path $ClfsDriver) {
        $fv = [Version](Get-Item $ClfsDriver).VersionInfo.FileVersion
        $st['clfs.sys:FileVersion'] = $fv.ToString()
        $st['Patch:CVE-2026-20820'] = ($fv -ge $FixedClfsVersion)
    } else {
        $st['clfs.sys:FileVersion'] = '<не найден>'
        $st['Patch:CVE-2026-20820'] = '<не определено>'
    }
    return [pscustomobject]$st
}

function Save-State {
    param([pscustomobject] $State, [string] $Path)
    $State | ConvertTo-Json -Depth 5 | Set-Content -Path $Path -Encoding UTF8
    Write-Log "Снимок состояния сохранён: $Path"
}

function Format-State {
    param([pscustomobject] $State)
    foreach ($p in $State.PSObject.Properties) {
        Write-Host ('  {0,-46}: {1}' -f $p.Name, ([string]$p.Value))
    }
}

# 3. Режимы работы

function Invoke-Audit {
    Write-Log "--- Диагностика узла $env:COMPUTERNAME ($Mode-режим) ---"
    $s = Get-HostState
    Format-State -State $s

    if ($s.'CLFS:Authentication/Mode' -like '1*' -or
        $s.'CLFS:Authentication/Mode' -like '<*') {
        Write-Log 'CLFS работает в обучающем режиме: драйвер принимает журналы без кодов аутентификации.' 'WARN'
    }
    if ($s.'CLFS:Authentication/Mode' -like '2*') {
        Write-Log 'Аутентификация журналов CLFS ОТКЛЮЧЕНА: разбор произвольных .blf выполняется без проверок.' 'ERROR'
    }
    if ($s.'Right:SeCreateSymbolicLinkPrivilege' -notmatch '^(\*)?S-1-5-32-544$') {
        Write-Log 'Создание символьных связей доступно не только администраторам (перенаправление путей объектного менеджера).' 'WARN'
    }
    if ($s.'HVCI:Runtime' -like 'не работает*') {
        Write-Log 'HVCI не активен: неподписанные/уязвимые драйверы могут быть загружены в ядро.' 'WARN'
    }
    if ($s.'Patch:CVE-2026-20820' -eq $false) {
        Write-Log ("Патч CVE-2026-20820 НЕ установлен: требуется clfs.sys >= {0} ({1})" `
                   -f $FixedClfsVersion, $FixedKb) 'WARN'
    }
    Write-Host ''
    Write-Log ('Обнаружено файлов журналов в доступных для записи каталогах: {0}' `
               -f $s.'Inventory:BlfFilesUserWritable')
    return $s
}

function Invoke-Apply {
    $before = Get-HostState
    Save-State -State $before -Path $BeforeFile

    # --- 3.1 Аутентификация журналов CLFS ---------------------------------
    if (-not (Test-Path $ClfsAuthKey)) {
        New-Item -Path $ClfsAuthKey -Force | Out-Null
        Write-Log 'Создан ключ HKLM\SYSTEM\CurrentControlSet\Services\CLFS\Authentication'
    }
    if ($before.'CLFS:AuthenticationSupported' -eq 'нет') {
        Write-Log 'Данная сборка clfs.sys не поддерживает аутентификацию журналов: ' +
                  'применяются только компенсирующие меры (группы 2-4)' 'WARN'
    }
    if ($PSCmdlet.ShouldProcess('CLFS', 'установить режим аутентификации')) {
        Set-ItemProperty -Path $ClfsPolKey -Name 'ClfsAuthenticationChecking' -Value 1 -Type DWord
        Set-ItemProperty -Path $ClfsAuthKey -Name 'Mode' -Value $ClfsMode -Type DWord
        Set-ItemProperty -Path $ClfsAuthKey -Name 'EnforcementTransitionPeriod' `
                         -Value ($TransitionDays * 86400) -Type DWord
        Write-Log ('Групповая политика: ClfsAuthenticationChecking=1 (разрешено), ' +
                   'локальный режим Mode={0}, срок перехода {1} дн. (было: {2})' `
                   -f $ClfsMode, $TransitionDays, $before.'CLFS:Authentication/Mode')
    }
    if ($AuthenticateStaleLogs) {
        $stale = @(Get-ChildItem -Path "$env:SystemDrive\Users", "$env:ProgramData" -Filter '*.blf' `
                    -Recurse -Force -ErrorAction SilentlyContinue)
        foreach ($f in $stale) {
            fsutil clfs authenticate $f.FullName | Out-Null
            if ($LASTEXITCODE -eq 0) { Write-Log "Коды аутентификации добавлены: $($f.FullName)" }
            else { Write-Log "fsutil clfs authenticate завершился с ошибкой: $($f.FullName)" 'WARN' }
        }
        Write-Log 'Инвентаризация завершена: старые журналы подписаны до перехода в принудительный режим'
    }

    # --- 3.2 Режим разработчика и привилегии ------------------------------
    Set-ItemProperty -Path $DevModeKey -Name 'AllowDevelopmentWithoutDevLicense' -Value 0 -Type DWord
    Write-Log 'Режим разработчика отключён (символьные связи без лицензии Windows Developer)'

    $tmp = Join-Path $env:TEMP 'harden_clfs.inf'
    secedit /export /cfg $tmp /quiet | Out-Null
    Copy-Item $tmp $SecInfBackup -Force
    Write-Log "Резервная копия политики привилегий: $SecInfBackup"
    $lines = Get-Content $tmp
    for ($i = 0; $i -lt $lines.Count; $i++) {
        foreach ($p in $PrivilegeTemplate.Keys) {
            if ($lines[$i] -notmatch ('^\s*' + $p + '\s*=')) { continue }
            if ($p -in 'SeBackupPrivilege', 'SeRestorePrivilege' -and -not $TrimBackupRestore) { continue }
            $oldValue = ($lines[$i] -split '=', 2)[1].Trim()
            $lines[$i] = '{0}={1}' -f $p, $PrivilegeTemplate[$p]
            Write-Log ('  {0}: {1} -> {2}' -f $p, $oldValue, $PrivilegeTemplate[$p])
        }
    }
    Set-Content -Path $tmp -Value $lines -Encoding UTF8
    Copy-Item $tmp $SecInfRef -Force
    secedit /configure /db harden-clfs.sdb /cfg $tmp /areas USER_RIGHTS /quiet | Out-Null
    Write-Log 'Обновлены права пользователей (secedit /areas USER_RIGHTS)'

    # --- 3.3 Контроль выполнения кода ядра --------------------------------
    $vg = Get-CimInstance -ClassName Win32_ComputerSystem
    if (-not $vg.VirtualizationFirmwareEnabled) {
        Write-Log 'Виртуализация в прошивке отключена: HVCI заработает только после включения VT-x/AMD-V' 'WARN'
    }
    Set-ItemProperty -Path $DgKey -Name 'EnableVirtualizationBasedSecurity' -Value 1 -Type DWord
    if (-not (Test-Path $HvciKey)) { New-Item -Path $HvciKey -Force | Out-Null }
    Set-ItemProperty -Path $HvciKey -Name 'Enabled' -Value 1 -Type DWord
    Write-Log 'VBS/HVCI (Memory Integrity) включены в реестре: вступление в силу после перезагрузки'

    if (Get-Command Get-MpPreference -ErrorAction SilentlyContinue) {
        $act = switch ($AsrAction) { 'Enable' { 1 } 'Warn' { 2 } default { 0 } }
        Set-MpPreference -AttackSurfaceReductionRules_Ids $AsrPrevalence `
                         -AttackSurfaceReductionRules_Actions $act `
                         -Force -ErrorAction SilentlyContinue
        Write-Log "Правило ASR «выполнение по критерию распространённости»: $AsrAction (было: $($before.'Defender:ASR-Prevalence'))"
    } else {
        Write-Log 'Microsoft Defender недоступен: правило ASR не применено' 'WARN'
    }

    # --- 3.4 Контролируемость ---------------------------------------------
    auditpol /set /subcategory:"Process Creation" /success:enable  | Out-Null
    auditpol /set /subcategory:"File System" /success:enable /failure:enable | Out-Null
    auditpol /set /subcategory:"Sensitive Privilege Use" /success:enable /failure:enable | Out-Null
    Set-ItemProperty -Path $AuditSysKey -Name 'ProcessCreationIncludeCmdLine_Enabled' -Value 1 -Type DWord
    Set-ItemProperty -Path $CrashKey -Name 'CrashDumpEnabled' -Value 1 -Type DWord   # полный дамп
    Write-Log 'Включён аудит создания процессов, доступа к файлам, использования привилегий; полный дамп памяти'

    # --- 3.5 Контроль факта установки исправления --------------------------
    $s = Get-HostState
    if ($s.'Patch:CVE-2026-20820' -eq $false) {
        Write-Log ('Установлен clfs.sys {0}: требуется обновление до {1}, пакет {2}' `
                   -f $s.'clfs.sys:FileVersion', $FixedClfsVersion, $FixedKb) 'WARN'
        Write-Log 'До установки КУ политика носит компенсирующий характер' 'WARN'
    } else {
        Write-Log 'Исправление CVE-2026-20820 подтверждено по версии clfs.sys'
    }
    $installed = @(Get-HotFix | Where-Object { $_.HotFixID -eq ($FixedKb -split ' ')[0] }).Count
    if ($installed -eq 0) {
        Write-Log "Пакет $($FixedKb -split ' ')[0] не обнаружен в списке установленных обновлений" 'WARN'
    }
    Save-State -State $s -Path $AfterFile
    Write-Log 'Готово. Проверка: .\Harden-Clfs.ps1 -Mode Verify ; возврат: -Mode Restore'
}

function Invoke-Verify {
    if (-not (Test-Path $BeforeFile)) {
        Write-Log 'Отсутствует снимок state_before.json - сравнение невозможно' 'ERROR'; return
    }
    $before = Get-Content $BeforeFile -Raw | ConvertFrom-Json
    $after  = Get-HostState
    Write-Log '--- Дифферент «было -> стало» ---'
    $ok = 0; $total = 0
    foreach ($p in $after.PSObject.Properties) {
        $b = [string]$before.($p.Name)
        $total++
        if ($b -ne [string]$p.Value) {
            Write-Host ('  {0,-46}: {1,-34} -> {2}' -f $p.Name, $b, [string]$p.Value)
        }
    }
    $checks = @(
        { $after.'CLFS:Authentication/Mode' -like "$ClfsMode*" },
        { $after.'Policy:ClfsAuthenticationChecking' -eq 1 },
        { ($after.'CLFS:TransitionPeriodDays' -is [int]) -and
          ($after.'CLFS:TransitionPeriodDays' -le $TransitionDays) },
        { $after.'DevMode:AllowDevelopmentWithoutDevLicense' -eq 0 },
        { $after.'Right:SeCreateSymbolicLinkPrivilege' -match '^(\*)?S-1-5-32-544$' },
        { $after.'HVCI:Enabled' -eq 1 },
        { $after.'Audit:ProcessCreation' -match 'Success|Failure' },
        { $after.'Audit:CommandLineLogging' -eq 1 },
        { $after.'Dump:CrashDumpEnabled' -eq 1 }
    )
    foreach ($c in $checks) { if (& $c) { $ok++ } }
    Write-Host ''
    Write-Log ('Соответствие эталону: {0} из {1} контрольных точек' -f $ok, $checks.Count)
    Write-Log ('Проверка патча CVE-2026-20820: clfs.sys {0}, установлен = {1}' `
               -f $after.'clfs.sys:FileVersion', $after.'Patch:CVE-2026-20820')
    if ($after.'HVCI:Runtime' -like 'не работает*') {
        Write-Log ('HVCI включён в реестре, но не активен: {0} (требуется перезагрузка)' `
                   -f $after.'HVCI:Runtime') 'WARN'
    }
    Save-State -State $after -Path $AfterFile
}

function Invoke-Restore {
    if (-not (Test-Path $BeforeFile)) {
        Write-Log 'Отсутствует снимок state_before.json - возврат невозможен' 'ERROR'; return
    }
    if (Test-Path $SecInfBackup) {
        secedit /configure /db harden-clfs-restore.sdb /cfg $SecInfBackup /areas USER_RIGHTS /quiet | Out-Null
        Write-Log 'Права пользователей восстановлены из резервной копии политики'
    }
    $before = Get-Content $BeforeFile -Raw | ConvertFrom-Json
    if ($before.'CLFS:Authentication/Mode' -like '<не задано*') {
        Remove-ItemProperty -Path $ClfsAuthKey -Name 'Mode' -ErrorAction SilentlyContinue
        Remove-ItemProperty -Path $ClfsPolKey  -Name 'ClfsAuthenticationChecking' -ErrorAction SilentlyContinue
        Write-Log 'Значения аутентификации CLFS удалены (возврат к настройке по умолчанию)'
    } else {
        $m = [int](($before.'CLFS:Authentication/Mode' -split ' ')[0])
        Set-ItemProperty -Path $ClfsAuthKey -Name 'Mode' -Value $m -Type DWord
        Write-Log "Режим аутентификации CLFS восстановлен: Mode=$m"
    }
    if ($before.'DevMode:AllowDevelopmentWithoutDevLicense' -match '[01]') {
        Set-ItemProperty -Path $DevModeKey -Name 'AllowDevelopmentWithoutDevLicense' `
                         -Value ([int]$Matches[0]) -Type DWord
        Write-Log "Режим разработчика возвращён: $($Matches[0])"
    }
    Set-ItemProperty -Path $HvciKey -Name 'Enabled' -Value 0 -Type DWord
    Set-MpPreference -AttackSurfaceReductionRules_Ids $AsrPrevalence `
                     -AttackSurfaceReductionRules_Actions 0 -ErrorAction SilentlyContinue
    auditpol /set /subcategory:"Process Creation" /success:disable | Out-Null
    Write-Log 'Компенсирующие мероприятия отключены; изменения реестра требуют перезагрузки'
}

# 4. Точка входа

if (-not (Test-Path $WorkDir)) { New-Item -Path $WorkDir -ItemType Directory -Force | Out-Null }
Assert-Admin
Write-Log ("Старт: режим {0}, узел {1}, требуемый режим CLFS Mode={2}, срок перехода {3} дн., ASR={4}" `
           -f $Mode, $env:COMPUTERNAME, $ClfsMode, $TransitionDays, $AsrAction)

switch ($Mode) {
    'Audit'   { Invoke-Audit | Out-Null }
    'Apply'   { Invoke-Apply }
    'Verify'  { Invoke-Verify }
    'Restore' { Invoke-Restore }
}
