param(
    [string]$GrafanaHome = (Join-Path $env:ProgramFiles 'GrafanaLabs\grafana'),
    [ValidateRange(1024, 65535)]
    [int]$Port = 3300,
    [switch]$Preview
)

$ErrorActionPreference = 'Stop'
$grafanaExe = Join-Path $GrafanaHome 'bin\grafana.exe'
if (-not (Test-Path -LiteralPath $grafanaExe -PathType Leaf)) {
    throw "Grafana executable not found: $grafanaExe. Set -GrafanaHome to the installation directory."
}
$GrafanaHome = (Resolve-Path -LiteralPath $GrafanaHome).Path
$runtimePath = Join-Path $PSScriptRoot '.local'
if ($Preview) {
    if (-not $PSBoundParameters.ContainsKey('Port')) {
        $Port = 3398
    }
    & python -X utf8 -B (Join-Path $PSScriptRoot 'build_preview_dashboards.py') --port $Port
    if ($LASTEXITCODE -ne 0) {
        throw "Could not build the Grafana preview dashboards (exit code $LASTEXITCODE)."
    }
    Write-Host "Cellect SCADA preview: http://127.0.0.1:$Port/d/cellect-2a-main"
    & $grafanaExe server --homepath $GrafanaHome --config (Join-Path $runtimePath 'preview\preview.ini')
    if ($LASTEXITCODE -ne 0) {
        throw "Grafana preview exited with code $LASTEXITCODE."
    }
    return
}
$logPath = Join-Path $runtimePath 'logs'
$stepper = 'cellect-stepper-panel'
$stepperPath = Join-Path $runtimePath "plugins\$stepper"
New-Item -ItemType Directory -Force -Path $stepperPath | Out-Null
Copy-Item -Path (Join-Path $PSScriptRoot "plugins\$stepper\*") -Destination $stepperPath -Force
$settings = @{
    GF_PATHS_DATA = $runtimePath
    GF_PATHS_LOGS = $logPath
    GF_PATHS_PLUGINS = Join-Path $runtimePath 'plugins'
    GF_PATHS_PROVISIONING = Join-Path $PSScriptRoot 'provisioning'
    GF_SERVER_HTTP_ADDR = '127.0.0.1'
    GF_SERVER_HTTP_PORT = [string]$Port
    SCADA_GRAFANA_DASHBOARDS = Join-Path $PSScriptRoot 'dashboards'
}
$originalSettings = @{}
$originalPassword = [Environment]::GetEnvironmentVariable('CELLECT_PG_PASSWORD', 'Process')

try {
    # Team DB (provisioning/datasources/battery-db.yaml). The password never goes into the repository.
    # Leave it empty to run only the simulation dashboards (DB panels and alert rules then show errors).
    if ([string]::IsNullOrEmpty($originalPassword)) {
        $password = Read-Host 'Team DB grafana password (Enter = skip, DB panels off)' -AsSecureString
        $env:CELLECT_PG_PASSWORD = [Net.NetworkCredential]::new('', $password).Password
        $password.Dispose()
    }
    foreach ($key in $settings.Keys) {
        $originalSettings[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        [Environment]::SetEnvironmentVariable($key, $settings[$key], 'Process')
    }

    Write-Host "Cellect SCADA: http://127.0.0.1:$Port/d/cellect-scada-demo"
    & $grafanaExe server --homepath $GrafanaHome --config (Join-Path $PSScriptRoot 'grafana.ini') "cfg:default.paths.logs=$logPath"
    if ($LASTEXITCODE -ne 0) {
        throw "Grafana exited with code $LASTEXITCODE. Check the console and $logPath."
    }
} finally {
    foreach ($key in $originalSettings.Keys) {
        [Environment]::SetEnvironmentVariable($key, $originalSettings[$key], 'Process')
    }
    [Environment]::SetEnvironmentVariable('CELLECT_PG_PASSWORD', $originalPassword, 'Process')
}
