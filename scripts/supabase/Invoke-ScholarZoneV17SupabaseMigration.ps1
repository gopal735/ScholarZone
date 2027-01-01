#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet('Plan', 'ExportSource', 'BackupTarget', 'RestoreDataOnly', 'VerifyCounts')]
    [string]$Mode = 'Plan',

    [string]$WorkDir = '',

    [string]$SourceUrlEnvVar = 'SCHOLARZONE_SOURCE_DATABASE_URL',
    [string]$TargetUrlEnvVar = 'SCHOLARZONE_TARGET_DATABASE_URL',

    [string]$GpgRecipientFingerprint = '',

    [string]$RestoreManifestPath = '',
    [string]$TargetBackupManifestPath = '',
    [string]$SchemaParityReportPath = '',
    [string]$ExpectedTargetHost = '',
    [switch]$ConfirmOwnerAuthorized,

    [string]$CountsReportPath = ''
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$script:RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$script:MinimumPostgresMajor = 17
$script:PgEnvironmentNames = @(
    'PGHOST', 'PGHOSTADDR', 'PGPORT', 'PGDATABASE', 'PGUSER', 'PGPASSWORD', 'PGPASSFILE',
    'PGSERVICE', 'PGSERVICEFILE', 'PGOPTIONS', 'PGSSLMODE', 'PGREQUIRESSL', 'PGSSLROOTCERT',
    'PGSSLCERT', 'PGSSLKEY', 'PGCONNECT_TIMEOUT', 'PGAPPNAME', 'PGTZ', 'PGCLIENTENCODING',
    'PGCHANNELBINDING', 'PGTARGETSESSIONATTRS'
)
$script:ManagedEnvironmentNames = @()
$script:EnvironmentSnapshot = @{}
$script:PlaintextFiles = @()
$script:SourceUrlRaw = $null
$script:TargetUrlRaw = $null

function Write-SummaryLine {
    param([string]$Text = '')
    [Console]::Out.WriteLine($Text)
}

function Assert-EnvVarName {
    param([string]$Name, [string]$Label)
    if ($Name -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
        throw "$Label environment variable name is not valid."
    }
    if ($Name -match '^PG') {
        throw "$Label environment variable name must not start with 'PG'."
    }
}

function Resolve-CanonicalFilesystemPath {
    param([string]$Path)
    $full = [System.IO.Path]::GetFullPath($Path)
    $root = [System.IO.Path]::GetPathRoot($full)
    if ([string]::IsNullOrEmpty($root)) {
        return $full
    }
    $separators = [char[]]@([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
    $remaining = $full.Substring($root.Length)
    $parts = $remaining.Split($separators, [System.StringSplitOptions]::RemoveEmptyEntries)
    $current = $root
    foreach ($part in $parts) {
        $next = [System.IO.Path]::Combine($current, $part)
        for ($depth = 0; $depth -lt 16; $depth++) {
            if (-not ([System.IO.File]::Exists($next) -or [System.IO.Directory]::Exists($next))) {
                break
            }
            try {
                $item = Get-Item -LiteralPath $next -Force -ErrorAction Stop
                if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                    $target = @($item.Target)[0]
                    if (-not [string]::IsNullOrWhiteSpace([string]$target)) {
                        $targetPath = [string]$target
                        if (-not [System.IO.Path]::IsPathRooted($targetPath)) {
                            $targetPath = [System.IO.Path]::Combine([System.IO.Path]::GetDirectoryName($next), $targetPath)
                        }
                        $next = [System.IO.Path]::GetFullPath($targetPath)
                        continue
                    }
                }
            } catch {
                break
            }
            break
        }
        $current = $next
    }
    return $current
}

function Assert-PathOutsideRepository {
    param([string]$Path, [string]$Label)
    if ([string]::IsNullOrWhiteSpace($Path)) {
        throw "$Label path is empty."
    }
    $full = [System.IO.Path]::GetFullPath($Path)
    $repo = [System.IO.Path]::GetFullPath($script:RepoRoot)
    $canonicalFull = Resolve-CanonicalFilesystemPath -Path $full
    $canonicalRepo = Resolve-CanonicalFilesystemPath -Path $repo
    $separator = [System.IO.Path]::DirectorySeparatorChar
    $alternate = [System.IO.Path]::AltDirectorySeparatorChar
    foreach ($candidate in @($full, $canonicalFull)) {
        foreach ($repoRoot in @($repo, $canonicalRepo)) {
            $repoPrefix = $repoRoot.TrimEnd([char[]]@($separator, $alternate)) + $separator
            if ($candidate.Equals($repoRoot, [System.StringComparison]::OrdinalIgnoreCase) -or
                $candidate.StartsWith($repoPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
                throw "$Label must not be inside the repository."
            }
        }
    }
    return $full
}

function Resolve-WorkDirectory {
    param([string]$Path, [switch]$Create)
    $target = $Path
    if ([string]::IsNullOrWhiteSpace($target)) {
        $target = [System.IO.Path]::Combine([System.IO.Path]::GetTempPath(), 'scholarzone-v17-supabase-migration')
    }
    $full = Assert-PathOutsideRepository -Path $target -Label 'Work directory'
    if ([System.IO.File]::Exists($full)) {
        throw 'Work directory path points to an existing file.'
    }
    if ($Create) {
        [void][System.IO.Directory]::CreateDirectory($full)
    }
    return $full
}

function Write-JsonFile {
    param([string]$Path, $Object)
    $directory = [System.IO.Path]::GetDirectoryName($Path)
    if (-not [string]::IsNullOrEmpty($directory)) {
        [void][System.IO.Directory]::CreateDirectory($directory)
    }
    $json = ConvertTo-Json -InputObject $Object -Depth 8
    $encoding = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $json + [Environment]::NewLine, $encoding)
}

function Read-JsonFile {
    param([string]$Path, [string]$Label)
    try {
        $raw = [System.IO.File]::ReadAllText($Path)
    } catch {
        throw "$Label could not be read."
    }
    try {
        return ConvertFrom-Json -InputObject $raw
    } catch {
        throw "$Label is not valid JSON."
    }
}

function Get-RequiredProperty {
    param($Object, [string]$Name, [string]$Label)
    if ($null -eq $Object) {
        throw "$Label is empty or invalid."
    }
    $property = $Object.PSObject.Properties[$Name]
    if ($null -eq $property) {
        throw "$Label is missing required field '$Name'."
    }
    return $property.Value
}

function Get-FileSha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-StringSha256 {
    param([string]$Value)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($Value)
        $hash = $sha.ComputeHash($bytes)
        return (($hash | ForEach-Object { $_.ToString('x2') }) -join '')
    } finally {
        $sha.Dispose()
    }
}

function Remove-PlaintextFile {
    param([string]$Path)
    if ([string]::IsNullOrEmpty($Path)) {
        return
    }
    if ([System.IO.File]::Exists($Path)) {
        try {
            $length = (Get-Item -LiteralPath $Path).Length
            $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
            try {
                $zeros = New-Object byte[] 65536
                $remaining = [int64]$length
                while ($remaining -gt 0) {
                    $count = [int][Math]::Min([int64]$zeros.Length, $remaining)
                    $stream.Write($zeros, 0, $count)
                    $remaining -= $count
                }
                $stream.Flush()
            } finally {
                $stream.Dispose()
            }
        } catch {
        }
        Remove-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    }
}

function Get-ToolPath {
    param([string]$Name)
    $command = Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $command) {
        return $null
    }
    return [string]$command.Source
}

function Invoke-NativeCommand {
    param([string]$FilePath, [string[]]$Arguments)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $exitCode = -1
    $output = @()
    try {
        $output = & $FilePath @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    $lines = @()
    foreach ($item in @($output)) {
        if ($null -ne $item) {
            $lines += [string]$item
        }
    }
    return [pscustomobject]@{
        ExitCode = [int]$exitCode
        Output = ($lines -join [Environment]::NewLine)
    }
}

function Get-PostgresToolInfo {
    param([string]$Name)
    $result = [ordered]@{ Name = $Name; Available = $false; Path = ''; Version = ''; Major = 0; Compatible = $false }
    $path = Get-ToolPath -Name $Name
    if ([string]::IsNullOrEmpty($path)) {
        return [pscustomobject]$result
    }
    $result.Available = $true
    $result.Path = $path
    $run = Invoke-NativeCommand -FilePath $path -Arguments @('--version')
    if ($run.ExitCode -eq 0) {
        $firstLine = $run.Output -split "`r?`n" | Where-Object { $_.Trim().Length -gt 0 } | Select-Object -First 1
        if ($null -ne $firstLine) {
            $result.Version = ([string]$firstLine).Trim()
        }
        $match = [regex]::Match($result.Version, '(\d+)')
        if ($match.Success) {
            $result.Major = [int]$match.Groups[1].Value
        }
    }
    if ($result.Major -ge $script:MinimumPostgresMajor) {
        $result.Compatible = $true
    }
    return [pscustomobject]$result
}

function Get-GpgToolInfo {
    $result = [ordered]@{ Name = 'gpg'; Available = $false; Path = ''; Version = '' }
    $path = Get-ToolPath -Name 'gpg'
    if ([string]::IsNullOrEmpty($path)) {
        return [pscustomobject]$result
    }
    $result.Available = $true
    $result.Path = $path
    $run = Invoke-NativeCommand -FilePath $path -Arguments @('--version')
    if ($run.ExitCode -eq 0) {
        $firstLine = $run.Output -split "`r?`n" | Where-Object { $_.Trim().Length -gt 0 } | Select-Object -First 1
        if ($null -ne $firstLine) {
            $result.Version = ([string]$firstLine).Trim()
        }
    }
    return [pscustomobject]$result
}

function Get-RequiredPostgresTool {
    param([string]$Name)
    $info = Get-PostgresToolInfo -Name $Name
    if (-not $info.Available) {
        throw "Required tool '$Name' was not found on PATH."
    }
    if (-not $info.Compatible) {
        throw "Required tool '$Name' must be PostgreSQL major $($script:MinimumPostgresMajor) or newer; found major $($info.Major)."
    }
    return $info.Path
}

function Get-RequiredGpgTool {
    $info = Get-GpgToolInfo
    if (-not $info.Available) {
        throw "Required tool 'gpg' was not found on PATH."
    }
    return $info.Path
}

function Assert-GpgFingerprint {
    param([string]$Fingerprint)
    if ([string]::IsNullOrWhiteSpace($Fingerprint)) {
        throw 'GpgRecipientFingerprint is required.'
    }
    $trimmed = $Fingerprint.Trim()
    if ($trimmed -notmatch '^[0-9A-Fa-f]{40}$') {
        throw 'GpgRecipientFingerprint must be a full 40-character hexadecimal GPG fingerprint.'
    }
    return $trimmed.ToUpperInvariant()
}

function Initialize-EnvironmentSnapshot {
    param([string[]]$Names)
    $script:ManagedEnvironmentNames = @($Names)
    $script:EnvironmentSnapshot = @{}
    foreach ($name in $script:ManagedEnvironmentNames) {
        $script:EnvironmentSnapshot[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
    }
}

function Restore-EnvironmentSnapshot {
    foreach ($name in @($script:EnvironmentSnapshot.Keys)) {
        try {
            [Environment]::SetEnvironmentVariable($name, $script:EnvironmentSnapshot[$name], 'Process')
        } catch {
        }
    }
}

function Clear-DsnEnvironment {
    foreach ($name in @($SourceUrlEnvVar, $TargetUrlEnvVar)) {
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
}

function Set-PgEnvironment {
    param($Connection, [switch]$ReadOnly)
    foreach ($name in $script:PgEnvironmentNames) {
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    [Environment]::SetEnvironmentVariable('PGHOST', $Connection.Host, 'Process')
    [Environment]::SetEnvironmentVariable('PGPORT', [string]$Connection.Port, 'Process')
    [Environment]::SetEnvironmentVariable('PGDATABASE', $Connection.Database, 'Process')
    [Environment]::SetEnvironmentVariable('PGUSER', $Connection.User, 'Process')
    [Environment]::SetEnvironmentVariable('PGPASSWORD', $Connection.Password, 'Process')
    [Environment]::SetEnvironmentVariable('PGPASSFILE', 'NUL', 'Process')
    [Environment]::SetEnvironmentVariable('PGCONNECT_TIMEOUT', '15', 'Process')
    [Environment]::SetEnvironmentVariable('PGAPPNAME', 'scholarzone-v17-supabase-migration', 'Process')
    if (-not [string]::IsNullOrEmpty($Connection.SslMode)) {
        [Environment]::SetEnvironmentVariable('PGSSLMODE', $Connection.SslMode, 'Process')
    }
    if ($ReadOnly) {
        [Environment]::SetEnvironmentVariable('PGOPTIONS', '-c default_transaction_read_only=on', 'Process')
    }
}

function Get-SanitizedHost {
    param([string]$HostValue)
    if ([string]::IsNullOrWhiteSpace($HostValue)) {
        return ''
    }
    return $HostValue.Trim().Trim([char[]]@('[', ']')).ToLowerInvariant()
}

function ConvertFrom-DatabaseUrl {
    param([string]$Url, [string]$Label)
    if ([string]::IsNullOrWhiteSpace($Url)) {
        throw "$Label database URL environment variable is not set."
    }
    if ($Url -notmatch '^postgres(ql)?://') {
        throw "$Label database URL is not a postgresql:// URL."
    }
    try {
        $uri = New-Object System.Uri($Url)
    } catch {
        throw "$Label database URL is not a valid URL."
    }
    if (($uri.Scheme -ne 'postgres') -and ($uri.Scheme -ne 'postgresql')) {
        throw "$Label database URL has an unsupported scheme."
    }
    if ([string]::IsNullOrWhiteSpace($uri.Host)) {
        throw "$Label database URL is missing a host."
    }
    $userInfo = $uri.UserInfo
    if ([string]::IsNullOrEmpty($userInfo)) {
        throw "$Label database URL is missing a username."
    }
    $separatorIndex = $userInfo.IndexOf(':')
    if ($separatorIndex -lt 1) {
        throw "$Label database URL is missing a password."
    }
    $user = [System.Uri]::UnescapeDataString($userInfo.Substring(0, $separatorIndex))
    $password = [System.Uri]::UnescapeDataString($userInfo.Substring($separatorIndex + 1))
    if ([string]::IsNullOrEmpty($user)) {
        throw "$Label database URL is missing a username."
    }
    $database = [System.Uri]::UnescapeDataString($uri.AbsolutePath.TrimStart([char]'/'))
    if ([string]::IsNullOrWhiteSpace($database) -or $database.Contains('/')) {
        throw "$Label database URL is missing a valid database name."
    }
    $hostName = Get-SanitizedHost -HostValue $uri.Host
    if ([string]::IsNullOrWhiteSpace($hostName)) {
        throw "$Label database URL is missing a host."
    }
    $port = $uri.Port
    if ($port -le 0) {
        $port = 5432
    }
    $sslMode = 'require'
    if (-not [string]::IsNullOrEmpty($uri.Query)) {
        foreach ($pair in $uri.Query.TrimStart([char]'?').Split([char]'&')) {
            if ([string]::IsNullOrEmpty($pair)) {
                continue
            }
            $equalsIndex = $pair.IndexOf('=')
            if ($equalsIndex -lt 1) {
                continue
            }
            $key = [System.Uri]::UnescapeDataString($pair.Substring(0, $equalsIndex))
            if ($key -ieq 'sslmode') {
                $value = [System.Uri]::UnescapeDataString($pair.Substring($equalsIndex + 1)).ToLowerInvariant()
                if (@('disable', 'allow', 'prefer', 'require', 'verify-ca', 'verify-full') -notcontains $value) {
                    throw "$Label database URL has an invalid sslmode parameter."
                }
                $sslMode = $value
            }
        }
    }
    return [pscustomobject]@{
        Host = $hostName
        Port = $port
        Database = $database
        User = $user
        Password = $password
        SslMode = $sslMode
    }
}

function Get-ConnectionFromRaw {
    param([string]$RawUrl, [string]$Label)
    if ([string]::IsNullOrWhiteSpace($RawUrl)) {
        throw "$Label database URL environment variable is not set."
    }
    return ConvertFrom-DatabaseUrl -Url $RawUrl -Label $Label
}

function Assert-ManifestTimestamp {
    param($Manifest, [string]$Label)
    $raw = [string](Get-RequiredProperty -Object $Manifest -Name 'generated_at_utc' -Label $Label)
    try {
        $stamp = [DateTimeOffset]::Parse($raw, [System.Globalization.CultureInfo]::InvariantCulture, [System.Globalization.DateTimeStyles]::RoundtripKind)
    } catch {
        throw "$Label has an invalid generated_at_utc value."
    }
    if ($stamp.ToUniversalTime() -gt ([DateTimeOffset]::UtcNow.AddMinutes(5))) {
        throw "$Label is future-dated."
    }
    return $stamp
}

function Get-VerifiedManifest {
    param([string]$Path, [string]$Label, [string]$ExpectedKind, [string]$Recipient)
    if ([string]::IsNullOrWhiteSpace($Path)) {
        throw "$Label path is required."
    }
    $full = [System.IO.Path]::GetFullPath($Path)
    if (-not [System.IO.File]::Exists($full)) {
        throw "$Label file was not found."
    }
    $manifest = Read-JsonFile -Path $full -Label $Label
    $version = Get-RequiredProperty -Object $manifest -Name 'manifest_version' -Label $Label
    if ([int]$version -ne 1) {
        throw "$Label has an unsupported manifest_version."
    }
    $kind = [string](Get-RequiredProperty -Object $manifest -Name 'kind' -Label $Label)
    if ($ExpectedKind -eq 'any-restore') {
        if (($kind -ne 'source-export') -and ($kind -ne 'target-backup')) {
            throw "$Label has an unexpected kind."
        }
    } elseif ($kind -ne $ExpectedKind) {
        throw "$Label kind does not match the required kind."
    }
    $manifestRecipient = [string](Get-RequiredProperty -Object $manifest -Name 'gpg_recipient_fingerprint' -Label $Label)
    if ($manifestRecipient -ine $Recipient) {
        throw "$Label GPG recipient fingerprint does not match the supplied fingerprint."
    }
    $cipherName = [string](Get-RequiredProperty -Object $manifest -Name 'ciphertext_file' -Label $Label)
    if ([string]::IsNullOrWhiteSpace($cipherName) -or ($cipherName -match '[\\/:]') -or ($cipherName -eq '.') -or ($cipherName -eq '..')) {
        throw "$Label has an invalid ciphertext_file value."
    }
    $directory = [System.IO.Path]::GetDirectoryName($full)
    $cipherPath = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($directory, $cipherName))
    $directoryFull = [System.IO.Path]::GetFullPath($directory)
    $separator = [System.IO.Path]::DirectorySeparatorChar
    $alternate = [System.IO.Path]::AltDirectorySeparatorChar
    $directoryPrefix = $directoryFull.TrimEnd([char[]]@($separator, $alternate)) + $separator
    if (-not $cipherPath.StartsWith($directoryPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label has an invalid ciphertext_file value."
    }
    if (-not [System.IO.File]::Exists($cipherPath)) {
        throw "$Label ciphertext file was not found."
    }
    $expectedHash = ([string](Get-RequiredProperty -Object $manifest -Name 'ciphertext_sha256' -Label $Label)).ToLowerInvariant()
    if ($expectedHash -notmatch '^[0-9a-f]{64}$') {
        throw "$Label has an invalid ciphertext_sha256."
    }
    $actualHash = Get-FileSha256 -Path $cipherPath
    if ($actualHash -ne $expectedHash) {
        throw "$Label ciphertext checksum does not match the manifest."
    }
    $plainHash = ([string](Get-RequiredProperty -Object $manifest -Name 'plaintext_sha256' -Label $Label)).ToLowerInvariant()
    if ($plainHash -notmatch '^[0-9a-f]{64}$') {
        throw "$Label has an invalid plaintext_sha256."
    }
    return [pscustomobject]@{
        ManifestPath = $full
        Manifest = $manifest
        Kind = $kind
        CiphertextPath = $cipherPath
        PlaintextSha256 = $plainHash
    }
}

function Assert-SchemaParityReport {
    param([string]$Path, [string]$ExpectedHost)
    if ([string]::IsNullOrWhiteSpace($Path)) {
        throw 'SchemaParityReportPath is required for RestoreDataOnly.'
    }
    $full = [System.IO.Path]::GetFullPath($Path)
    if (-not [System.IO.File]::Exists($full)) {
        throw 'Schema parity report file was not found.'
    }
    $report = Read-JsonFile -Path $full -Label 'Schema parity report'
    $verified = Get-RequiredProperty -Object $report -Name 'verified' -Label 'Schema parity report'
    if ($verified -ne $true) {
        throw 'Schema parity report is not verified.'
    }
    $reportHost = [string](Get-RequiredProperty -Object $report -Name 'target_host' -Label 'Schema parity report')
    if ((Get-SanitizedHost -HostValue $reportHost) -ne (Get-SanitizedHost -HostValue $ExpectedHost)) {
        throw 'Schema parity report target host does not match ExpectedTargetHost.'
    }
    $checkedAtRaw = [string](Get-RequiredProperty -Object $report -Name 'checked_at' -Label 'Schema parity report')
    try {
        $checkedAt = [DateTimeOffset]::Parse($checkedAtRaw, [System.Globalization.CultureInfo]::InvariantCulture, [System.Globalization.DateTimeStyles]::RoundtripKind)
    } catch {
        throw 'Schema parity report checked_at is not a valid timestamp.'
    }
    $age = [DateTimeOffset]::UtcNow - $checkedAt.ToUniversalTime()
    if (($age.TotalHours -gt 24) -or ($age.TotalMinutes -lt -5)) {
        throw 'Schema parity report is stale or future-dated; it must be within 24 hours.'
    }
    foreach ($field in @('missing_in_target', 'extra_in_target', 'column_mismatches')) {
        $value = Get-RequiredProperty -Object $report -Name $field -Label 'Schema parity report'
        if (@($value).Count -gt 0) {
            throw "Schema parity report lists unresolved differences in '$field'."
        }
    }
    return $report
}

function New-EncryptedDump {
    param($Connection, [string]$Kind, [string]$Recipient, [string]$WorkDirectory)

    $pgDumpPath = Get-RequiredPostgresTool -Name 'pg_dump'
    $gpgPath = Get-RequiredGpgTool
    $resolvedWorkDir = Resolve-WorkDirectory -Path $WorkDirectory -Create
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $runFolderName = $Kind + '-' + $stamp + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 8)
    $runDirectory = Assert-PathOutsideRepository -Path (Join-Path $resolvedWorkDir $runFolderName) -Label 'Output directory'
    [void][System.IO.Directory]::CreateDirectory($runDirectory)

    $baseName = 'scholarzone-v17-' + $Kind + '-' + $stamp
    $plainPath = Join-Path $runDirectory ($baseName + '.dump')
    $cipherPath = Join-Path $runDirectory ($baseName + '.dump.gpg')
    $manifestPath = Join-Path $runDirectory ($baseName + '.manifest.json')
    $script:PlaintextFiles += $plainPath

    try {
        Set-PgEnvironment -Connection $Connection -ReadOnly
        $dump = Invoke-NativeCommand -FilePath $pgDumpPath -Arguments @('--format=custom', '--no-owner', '--no-privileges', '--no-password', '--file', $plainPath)
        if ($dump.ExitCode -ne 0) {
            throw "pg_dump failed with exit code $($dump.ExitCode)."
        }
        if (-not [System.IO.File]::Exists($plainPath)) {
            throw 'pg_dump did not create the expected dump file.'
        }
        $plainInfo = Get-Item -LiteralPath $plainPath
        if ($plainInfo.Length -le 0) {
            throw 'pg_dump produced an empty dump file.'
        }
        $plainHash = Get-FileSha256 -Path $plainPath

        $encrypt = Invoke-NativeCommand -FilePath $gpgPath -Arguments @('--batch', '--yes', '--trust-model', 'always', '--recipient', $Recipient, '--output', $cipherPath, '--encrypt', $plainPath)
        if ($encrypt.ExitCode -ne 0) {
            throw "gpg encryption failed with exit code $($encrypt.ExitCode)."
        }
        if (-not [System.IO.File]::Exists($cipherPath)) {
            throw 'gpg did not create the expected encrypted dump file.'
        }
        $cipherInfo = Get-Item -LiteralPath $cipherPath
        if ($cipherInfo.Length -le 0) {
            throw 'gpg produced an empty encrypted dump file.'
        }
        $cipherHash = Get-FileSha256 -Path $cipherPath

        $pgDumpInfo = Get-PostgresToolInfo -Name 'pg_dump'
        $manifest = [ordered]@{
            manifest_version = 1
            kind = $Kind
            generated_at_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
            archive_format = 'pg_dump custom'
            pg_dump_version = $pgDumpInfo.Version
            pg_dump_major = $pgDumpInfo.Major
            dump_flags = @('--format=custom', '--no-owner', '--no-privileges')
            schema_scope = 'all schemas in the source database'
            gpg_recipient_fingerprint = $Recipient
            ciphertext_file = [System.IO.Path]::GetFileName($cipherPath)
            ciphertext_sha256 = $cipherHash
            ciphertext_bytes = [int64]$cipherInfo.Length
            plaintext_sha256 = $plainHash
            plaintext_bytes = [int64]$plainInfo.Length
            host_sha256 = Get-StringSha256 -Value $Connection.Host
        }
        Write-JsonFile -Path $manifestPath -Object $manifest
        return [pscustomobject]@{
            ManifestPath = $manifestPath
            CiphertextPath = $cipherPath
            Manifest = $manifest
        }
    } finally {
        Remove-PlaintextFile -Path $plainPath
    }
}

function Invoke-PlanMode {
    $ready = $true
    Write-SummaryLine 'ScholarZone V17 Supabase migration tooling - Plan'
    Write-SummaryLine 'Mode: Plan (no database connection is made)'
    Write-SummaryLine 'Tooling:'
    foreach ($name in @('pg_dump', 'pg_restore', 'psql')) {
        $info = Get-PostgresToolInfo -Name $name
        if (-not $info.Available) {
            Write-SummaryLine ("  {0}: MISSING" -f $name)
            $ready = $false
        } elseif (-not $info.Compatible) {
            Write-SummaryLine ("  {0}: {1} - UNSUPPORTED (PostgreSQL 17+ required)" -f $name, $info.Version)
            $ready = $false
        } else {
            Write-SummaryLine ("  {0}: {1} - OK" -f $name, $info.Version)
        }
    }
    $gpg = Get-GpgToolInfo
    if (-not $gpg.Available) {
        Write-SummaryLine '  gpg: MISSING'
        $ready = $false
    } else {
        Write-SummaryLine ("  gpg: {0} - OK" -f $gpg.Version)
    }

    Write-SummaryLine 'Environment:'
    $sourceConnection = $null
    $targetConnection = $null
    if ([string]::IsNullOrWhiteSpace($script:SourceUrlRaw)) {
        Write-SummaryLine ("  {0}: not set" -f $SourceUrlEnvVar)
        $ready = $false
    } else {
        try {
            $sourceConnection = ConvertFrom-DatabaseUrl -Url $script:SourceUrlRaw -Label 'Source'
            Write-SummaryLine ("  {0}: set, syntax valid" -f $SourceUrlEnvVar)
        } catch {
            Write-SummaryLine ("  {0}: set, syntax invalid" -f $SourceUrlEnvVar)
            $ready = $false
        }
    }
    if ([string]::IsNullOrWhiteSpace($script:TargetUrlRaw)) {
        Write-SummaryLine ("  {0}: not set" -f $TargetUrlEnvVar)
        $ready = $false
    } else {
        try {
            $targetConnection = ConvertFrom-DatabaseUrl -Url $script:TargetUrlRaw -Label 'Target'
            Write-SummaryLine ("  {0}: set, syntax valid" -f $TargetUrlEnvVar)
        } catch {
            Write-SummaryLine ("  {0}: set, syntax invalid" -f $TargetUrlEnvVar)
            $ready = $false
        }
    }

    try {
        [void](Resolve-WorkDirectory -Path $WorkDir)
        Write-SummaryLine '  Work directory: outside repository, OK'
    } catch {
        Write-SummaryLine '  Work directory: invalid (must be outside the repository)'
        $ready = $false
    }

    if ([string]::IsNullOrWhiteSpace($GpgRecipientFingerprint)) {
        Write-SummaryLine '  GPG recipient fingerprint: not provided (required for export, backup, and restore)'
    } else {
        try {
            [void](Assert-GpgFingerprint -Fingerprint $GpgRecipientFingerprint)
            Write-SummaryLine '  GPG recipient fingerprint: format valid (40 hex)'
        } catch {
            Write-SummaryLine '  GPG recipient fingerprint: invalid'
            $ready = $false
        }
    }

    if ([string]::IsNullOrWhiteSpace($ExpectedTargetHost)) {
        Write-SummaryLine '  ExpectedTargetHost: not provided (required for RestoreDataOnly)'
    } elseif ($null -eq $targetConnection) {
        Write-SummaryLine '  ExpectedTargetHost: cannot evaluate (target URL not valid)'
    } else {
        $expectedHost = Get-SanitizedHost -HostValue $ExpectedTargetHost
        if (($expectedHost.Length -gt 0) -and ($targetConnection.Host -eq $expectedHost)) {
            Write-SummaryLine '  ExpectedTargetHost: matches target URL host'
        } else {
            Write-SummaryLine '  ExpectedTargetHost: does NOT match target URL host'
            $ready = $false
        }
    }

    if ([string]::IsNullOrWhiteSpace($SchemaParityReportPath)) {
        Write-SummaryLine '  Schema parity report: not provided (required for RestoreDataOnly)'
    } else {
        try {
            if ([string]::IsNullOrWhiteSpace($ExpectedTargetHost)) {
                throw 'ExpectedTargetHost is required.'
            }
            $expectedHost = Get-SanitizedHost -HostValue $ExpectedTargetHost
            [void](Assert-SchemaParityReport -Path $SchemaParityReportPath -ExpectedHost $expectedHost)
            Write-SummaryLine '  Schema parity report: valid'
        } catch {
            Write-SummaryLine '  Schema parity report: invalid or missing'
            $ready = $false
        }
    }

    Write-SummaryLine 'Compatibility: PostgreSQL client tools major 17 or newer are required.'
    if ($ready) {
        Write-SummaryLine 'Result: READY'
        return 0
    }
    Write-SummaryLine 'Result: NOT READY'
    return 1
}

function Invoke-ExportOrBackupMode {
    param([string]$Kind, [string]$Label)
    $recipient = Assert-GpgFingerprint -Fingerprint $GpgRecipientFingerprint
    if ($Kind -eq 'source-export') {
        $connection = Get-ConnectionFromRaw -RawUrl $script:SourceUrlRaw -Label 'Source'
    } else {
        $connection = Get-ConnectionFromRaw -RawUrl $script:TargetUrlRaw -Label 'Target'
    }
    $result = New-EncryptedDump -Connection $connection -Kind $Kind -Recipient $recipient -WorkDirectory $WorkDir
    Write-SummaryLine ("{0} completed." -f $Label)
    Write-SummaryLine ("  Manifest: {0}" -f $result.ManifestPath)
    Write-SummaryLine ("  Ciphertext: {0}" -f $result.CiphertextPath)
    Write-SummaryLine ("  Ciphertext SHA-256: {0}" -f $result.Manifest.ciphertext_sha256)
    Write-SummaryLine ("  Plaintext SHA-256: {0}" -f $result.Manifest.plaintext_sha256)
    Write-SummaryLine '  Plaintext cleanup: complete'
    return 0
}

function Invoke-RestoreDataOnlyMode {
    if (-not $ConfirmOwnerAuthorized) {
        throw 'ConfirmOwnerAuthorized switch is required for RestoreDataOnly.'
    }
    if ([string]::IsNullOrWhiteSpace($ExpectedTargetHost)) {
        throw 'ExpectedTargetHost is required for RestoreDataOnly.'
    }
    if ([string]::IsNullOrWhiteSpace($SchemaParityReportPath)) {
        throw 'SchemaParityReportPath is required for RestoreDataOnly.'
    }
    if ([string]::IsNullOrWhiteSpace($TargetBackupManifestPath)) {
        throw 'TargetBackupManifestPath is required for RestoreDataOnly.'
    }
    if ([string]::IsNullOrWhiteSpace($RestoreManifestPath)) {
        throw 'RestoreManifestPath is required for RestoreDataOnly.'
    }

    $recipient = Assert-GpgFingerprint -Fingerprint $GpgRecipientFingerprint
    $expectedHost = Get-SanitizedHost -HostValue $ExpectedTargetHost
    if ([string]::IsNullOrWhiteSpace($expectedHost) -or ($expectedHost -notmatch '^[a-z0-9._:-]+$')) {
        throw 'ExpectedTargetHost has an invalid format.'
    }
    $targetConnection = Get-ConnectionFromRaw -RawUrl $script:TargetUrlRaw -Label 'Target'
    if ($targetConnection.Host -ne $expectedHost) {
        throw 'Target database host does not match ExpectedTargetHost.'
    }

    [void](Assert-SchemaParityReport -Path $SchemaParityReportPath -ExpectedHost $expectedHost)

    $backupManifest = Get-VerifiedManifest -Path $TargetBackupManifestPath -Label 'Target backup manifest' -ExpectedKind 'target-backup' -Recipient $recipient
    [void](Assert-ManifestTimestamp -Manifest $backupManifest.Manifest -Label 'Target backup manifest')
    $backupHostHash = [string](Get-RequiredProperty -Object $backupManifest.Manifest -Name 'host_sha256' -Label 'Target backup manifest')
    if ($backupHostHash -ne (Get-StringSha256 -Value $expectedHost)) {
        throw 'Target backup manifest does not match ExpectedTargetHost.'
    }

    $restoreManifest = Get-VerifiedManifest -Path $RestoreManifestPath -Label 'Restore manifest' -ExpectedKind 'any-restore' -Recipient $recipient
    [void](Assert-ManifestTimestamp -Manifest $restoreManifest.Manifest -Label 'Restore manifest')

    $pgRestorePath = Get-RequiredPostgresTool -Name 'pg_restore'
    $gpgPath = Get-RequiredGpgTool
    $resolvedWorkDir = Resolve-WorkDirectory -Path $WorkDir -Create

    $tempDirectory = Assert-PathOutsideRepository -Path (Join-Path $resolvedWorkDir ('restore-temp-' + [Guid]::NewGuid().ToString('N'))) -Label 'Restore working directory'
    [void][System.IO.Directory]::CreateDirectory($tempDirectory)
    $plainPath = Join-Path $tempDirectory 'restore-input.dump'
    $script:PlaintextFiles += $plainPath

    try {
        $decrypt = Invoke-NativeCommand -FilePath $gpgPath -Arguments @('--batch', '--yes', '--quiet', '--output', $plainPath, '--decrypt', $restoreManifest.CiphertextPath)
        if ($decrypt.ExitCode -ne 0) {
            throw "gpg decryption failed with exit code $($decrypt.ExitCode)."
        }
        if (-not [System.IO.File]::Exists($plainPath)) {
            throw 'gpg did not produce the expected decrypted plaintext.'
        }
        $actualPlainHash = Get-FileSha256 -Path $plainPath
        if ($actualPlainHash -ne $restoreManifest.PlaintextSha256) {
            throw 'Decrypted plaintext checksum does not match the manifest.'
        }

        Set-PgEnvironment -Connection $targetConnection
        $restore = Invoke-NativeCommand -FilePath $pgRestorePath -Arguments @('--data-only', '--single-transaction', '--exit-on-error', '--no-owner', '--no-privileges', '--exclude-schema=supabase_migrations', '--no-password', $plainPath)
        if ($restore.ExitCode -ne 0) {
            throw "pg_restore failed with exit code $($restore.ExitCode); the single transaction was rolled back."
        }
    } finally {
        Remove-PlaintextFile -Path $plainPath
        Remove-Item -LiteralPath $tempDirectory -Recurse -Force -ErrorAction SilentlyContinue
    }

    Write-SummaryLine 'RestoreDataOnly completed.'
    Write-SummaryLine '  pg_restore flags: --data-only --single-transaction --exit-on-error --no-owner --no-privileges'
    Write-SummaryLine '  Excluded schema data: supabase_migrations'
    Write-SummaryLine '  Plaintext cleanup: complete'
    return 0
}

function Get-PublicTableCounts {
    param($Connection, [string]$PsqlPath, [string]$Label)
    Set-PgEnvironment -Connection $Connection -ReadOnly

    $listRun = Invoke-NativeCommand -FilePath $PsqlPath -Arguments @('-X', '-A', '-t', '-v', 'ON_ERROR_STOP=1', '--no-password', '-c', "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;")
    if ($listRun.ExitCode -ne 0) {
        throw "psql table listing failed on the $Label database (exit code $($listRun.ExitCode))."
    }
    $tables = @()
    foreach ($line in ($listRun.Output -split "`r?`n")) {
        $trimmed = $line.Trim()
        if ($trimmed.Length -gt 0) {
            $tables += $trimmed
        }
    }

    $counts = [ordered]@{}
    foreach ($table in $tables) {
        $escaped = $table.Replace('"', '""')
        $sql = 'SELECT count(*) FROM public."' + $escaped + '";'
        $countRun = Invoke-NativeCommand -FilePath $PsqlPath -Arguments @('-X', '-A', '-t', '-v', 'ON_ERROR_STOP=1', '--no-password', '-c', $sql)
        if ($countRun.ExitCode -ne 0) {
            throw "psql row count failed on the $Label database for one public table (exit code $($countRun.ExitCode))."
        }
        $valueLine = $countRun.Output -split "`r?`n" | Where-Object { $_.Trim().Length -gt 0 } | Select-Object -First 1
        if ($null -eq $valueLine) {
            throw "psql returned no row count on the $Label database for one public table."
        }
        $parsed = [int64]0
        if (-not [int64]::TryParse(([string]$valueLine).Trim(), [ref]$parsed)) {
            throw "psql returned a non-numeric row count on the $Label database."
        }
        $counts[$table] = $parsed
    }
    return $counts
}

function Invoke-VerifyCountsMode {
    $psqlPath = Get-RequiredPostgresTool -Name 'psql'
    $sourceConnection = Get-ConnectionFromRaw -RawUrl $script:SourceUrlRaw -Label 'Source'
    $targetConnection = Get-ConnectionFromRaw -RawUrl $script:TargetUrlRaw -Label 'Target'

    $resolvedWorkDir = Resolve-WorkDirectory -Path $WorkDir -Create
    if ([string]::IsNullOrWhiteSpace($CountsReportPath)) {
        $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
        $reportPath = Assert-PathOutsideRepository -Path (Join-Path $resolvedWorkDir ('row-counts-' + $stamp + '.json')) -Label 'Counts report'
    } else {
        $reportPath = Assert-PathOutsideRepository -Path $CountsReportPath -Label 'Counts report'
    }

    $sourceCounts = Get-PublicTableCounts -Connection $sourceConnection -PsqlPath $psqlPath -Label 'source'
    $targetCounts = Get-PublicTableCounts -Connection $targetConnection -PsqlPath $psqlPath -Label 'target'

    $allTables = @($sourceCounts.Keys + $targetCounts.Keys | Sort-Object -Unique)
    $mismatches = @()
    $sourceOnly = @()
    $targetOnly = @()
    $tableRows = @()

    foreach ($table in $allTables) {
        $inSource = $sourceCounts.Contains($table)
        $inTarget = $targetCounts.Contains($table)
        $sourceRows = $null
        $targetRows = $null
        if ($inSource) {
            $sourceRows = $sourceCounts[$table]
        }
        if ($inTarget) {
            $targetRows = $targetCounts[$table]
        }
        if ((-not $inSource) -and $inTarget) {
            $targetOnly += $table
        }
        if ($inSource -and (-not $inTarget)) {
            $sourceOnly += $table
        }
        $match = ($inSource -and $inTarget -and ($sourceRows -eq $targetRows))
        if ($inSource -and $inTarget -and (-not $match)) {
            $mismatches += $table
        }
        $tableRows += [ordered]@{
            table = $table
            source_rows = $sourceRows
            target_rows = $targetRows
            match = [bool]$match
        }
    }

    $allMatch = (($mismatches.Count -eq 0) -and ($sourceOnly.Count -eq 0) -and ($targetOnly.Count -eq 0))
    $report = [ordered]@{
        report = 'scholarzone-v17-row-count-verification'
        generated_at_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
        source_table_count = $sourceCounts.Count
        target_table_count = $targetCounts.Count
        all_match = [bool]$allMatch
        count_mismatches = $mismatches
        source_only_tables = $sourceOnly
        target_only_tables = $targetOnly
        tables = $tableRows
    }
    Write-JsonFile -Path $reportPath -Object $report

    Write-SummaryLine 'VerifyCounts completed.'
    Write-SummaryLine ("  Public tables compared: {0} source / {1} target" -f $sourceCounts.Count, $targetCounts.Count)
    Write-SummaryLine ("  All public table row counts match: {0}" -f $allMatch)
    Write-SummaryLine ("  Report: {0}" -f $reportPath)
    if ($allMatch) {
        return 0
    }
    [Console]::Error.WriteLine('ERROR: Row count verification found mismatches or missing tables; review the local report.')
    return 1
}

function Invoke-Main {
    switch ($Mode) {
        'Plan' {
            return Invoke-PlanMode
        }
        'ExportSource' {
            return Invoke-ExportOrBackupMode -Kind 'source-export' -Label 'ExportSource'
        }
        'BackupTarget' {
            return Invoke-ExportOrBackupMode -Kind 'target-backup' -Label 'BackupTarget'
        }
        'RestoreDataOnly' {
            return Invoke-RestoreDataOnlyMode
        }
        'VerifyCounts' {
            return Invoke-VerifyCountsMode
        }
        default {
            throw 'Unsupported mode.'
        }
    }
}

$exitCode = 1
try {
    Assert-EnvVarName -Name $SourceUrlEnvVar -Label 'Source'
    Assert-EnvVarName -Name $TargetUrlEnvVar -Label 'Target'
    if ($SourceUrlEnvVar -ieq $TargetUrlEnvVar) {
        throw 'Source and target environment variable names must be different.'
    }
    $managedNames = @($script:PgEnvironmentNames)
    $managedNames += $SourceUrlEnvVar
    $managedNames += $TargetUrlEnvVar
    Initialize-EnvironmentSnapshot -Names $managedNames
    $script:SourceUrlRaw = [Environment]::GetEnvironmentVariable($SourceUrlEnvVar, 'Process')
    $script:TargetUrlRaw = [Environment]::GetEnvironmentVariable($TargetUrlEnvVar, 'Process')
    Clear-DsnEnvironment
    $exitCode = Invoke-Main
} catch {
    [Console]::Error.WriteLine('ERROR: ' + $_.Exception.Message)
    $exitCode = 1
} finally {
    foreach ($plainPath in @($script:PlaintextFiles)) {
        Remove-PlaintextFile -Path $plainPath
    }
    Restore-EnvironmentSnapshot
}
exit $exitCode
