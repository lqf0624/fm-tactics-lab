param([string]$Project, [string]$Data, [string]$Game, [string]$Runtime)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
if (!$Data) {
    $settings = Join-Path $env:LOCALAPPDATA 'FM27TacticsDesktop.settings.json'
    $Data = if (Test-Path -LiteralPath $settings) {
        (Get-Content -Raw -Encoding UTF8 -LiteralPath $settings | ConvertFrom-Json).data_directory
    } else { Join-Path $env:LOCALAPPDATA 'FM27TacticsDesktop' }
}
if (!$Project) { $Project = $Data }
if (!$Game) {
    $savedGame = Join-Path $Data 'game-root.txt'
    if (Test-Path -LiteralPath $savedGame) {
        $Game = (Get-Content -Raw -Encoding UTF8 -LiteralPath $savedGame).Trim()
    }
}
$form = New-Object Windows.Forms.Form
$form.Text = 'FM27 单队联赛模拟'
$form.ClientSize = New-Object Drawing.Size(520, 577)
$form.StartPosition = 'CenterScreen'
function Field($caption, $value, $y) {
    $label = New-Object Windows.Forms.Label
    $label.Text = $caption
    $label.SetBounds(12,$y,150,24)
    $box = New-Object Windows.Forms.TextBox
    $box.Text = $value
    $box.SetBounds(165,$y,340,24)
    $form.Controls.AddRange(@($label,$box))
    return $box
}
$projectBox = Field '已导入的实验目录' $Project 15
$club = Field '球队 UID（自动识别）' '' 50
$year = Field '赛季开始年份（自动识别）' '' 85
$tactic = Field '存档战术槽（从 0 起）' '0' 120
$seed = Field '随机种子' '271201' 155
$policy = Field '规则 JSON（可留空）' '' 190
$initial = Field '赛前状态 JSON（可留空）' '' 225
$label = New-Object Windows.Forms.Label
$label.Text = '赛后士气'
$label.SetBounds(12,260,150,24)
$mode = New-Object Windows.Forms.ComboBox
$mode.DropDownStyle = 'DropDownList'
$mode.SetBounds(165,260,340,24)
$mode.Items.AddRange(@('按规则配置（默认沿用原生终场值）','逐人沿用原生终场值','按胜平负调整','固定开季值（对照）','原生终场值 + 赛间士气估计'))
$mode.SelectedIndex = 0
$form.Controls.AddRange(@($label,$mode))
$file = Field '存档文件（可留空）' '' 296
$file.Width = 258
$browse = New-Object Windows.Forms.Button
$browse.Text = '选 .fm'
$browse.SetBounds(429,294,76,26)
$browse.Add_Click({
    $dialog = New-Object Windows.Forms.OpenFileDialog
    $dialog.Filter = 'Football Manager 存档 (*.fm)|*.fm'
    try {
        if ($dialog.ShowDialog() -eq 'OK') {
            $file.Text = $dialog.FileName
            $club.Clear()
            $year.Clear()
        }
    } finally { $dialog.Dispose() }
})
$form.Controls.Add($browse)
$career = Field '生涯分支名（可留空）' '' 330
$recordings = Field '同生涯 PKM 目录（可空）' '' 365
$evidence = Field '医疗 / 规则核对 JSON' '' 400
$calibrate = New-Object Windows.Forms.CheckBox
$calibrate.Text = '从本次存档校准（含赛季中途存档）'
$calibrate.SetBounds(165,435,330,28)
$form.Controls.Add($calibrate)
$telemetry = New-Object Windows.Forms.CheckBox
$telemetry.Text = '导出逐事件日志（Steam 27.1.1 / 27.2.0 / 27.2.1）'
$telemetry.SetBounds(165,462,340,28)
$form.Controls.Add($telemetry)
$calibrate.Add_CheckedChanged({ $telemetry.Enabled = !$calibrate.Checked })
$go = New-Object Windows.Forms.Button
$go.Text = '开始'
$go.SetBounds(165,505,210,34)
$go.DialogResult = [Windows.Forms.DialogResult]::OK
$form.AcceptButton = $go
$form.Controls.Add($go)
if ($form.ShowDialog() -ne 'OK') { return }
try {
    if (!$Runtime) {
        $localRelease = Split-Path -Parent $PSScriptRoot
        if (Test-Path -LiteralPath (Join-Path $localRelease 'python/python.exe')) {
            $Runtime = $localRelease
        } else {
            $release = Get-ChildItem -LiteralPath (Join-Path $Data 'releases') -Directory -ErrorAction SilentlyContinue |
                Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'source/simulate_season.py') } |
                Sort-Object LastWriteTime -Descending | Select-Object -First 1
            if ($release) { $Runtime = $release.FullName }
        }
    }
    if (!$Runtime -or !(Test-Path -LiteralPath (Join-Path $Runtime 'source/simulate_season.py'))) {
        throw '请先运行含赛季模拟的桌面版本，或用 -Runtime 指定其解包目录。'
    }
    if (!$Game -or !(Test-Path -LiteralPath $Game -PathType Container)) {
        $folder = New-Object Windows.Forms.FolderBrowserDialog
        $folder.Description = '选择 Football Manager 27 游戏安装目录'
        try {
            if ($folder.ShowDialog() -ne 'OK') { return }
            $Game = $folder.SelectedPath
        } finally { $folder.Dispose() }
    }
    $out = Join-Path $Data ('seasons/' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
    $opts = @('--runtime',$Runtime,'--game',$Game,'--project',$projectBox.Text,
              '--tactic',$tactic.Text,'--seed',$seed.Text,'--output',$out)
    if ($career.Text.Trim()) { $opts += @('--career',$career.Text.Trim()) }
    if ($calibrate.Checked) {
        if (!$career.Text.Trim()) { throw '请输入生涯分支名，例如 我的科伦纳一周目。' }
        $opts += '--calibrate'
        if ($recordings.Text) { $opts += @('--recordings',$recordings.Text) }
        if ($evidence.Text) { $opts += @('--evidence',$evidence.Text) }
    }
    if ($file.Text) { $opts += @('--save-file',$file.Text) }
    if ($telemetry.Checked -and $telemetry.Enabled) { $opts += '--event-telemetry' }
    if ($club.Text) { $opts += @('--club',$club.Text) }
    if ($year.Text) { $opts += @('--season',$year.Text) }
    if ($mode.SelectedIndex -gt 0) {
        $values = @('native_finish','result_delta','fixed','interval_estimate')
        $opts += @('--morale-mode',$values[$mode.SelectedIndex - 1])
    }
    if ($policy.Text) { $opts += @('--policy',$policy.Text) }
    if ($initial.Text) { $opts += @('--initial',$initial.Text) }
    $form.Text = 'FM27 赛季模拟进行中'
    $form.Controls.Clear()
    $progress = New-Object Windows.Forms.Label
    $progress.SetBounds(20,30,480,65)
    $progress.Text = '正在读取赛程…'
    $form.Controls.Add($progress)
    $form.ControlBox = $false
    $form.Show()
    $form.Refresh()
    $scriptFile = Join-Path $Runtime 'source/simulate_season.py'
    $log = New-Object System.Collections.Generic.List[string]
    # Windows PowerShell wraps native stderr (including reader warnings) in ErrorRecord.
    $oldPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & (Join-Path $Runtime 'python/python.exe') $scriptFile @opts 2>&1 | ForEach-Object {
            $line = $_.ToString()
            $log.Add($line)
            $progress.Text = $line
            $form.Refresh()
            [Windows.Forms.Application]::DoEvents()
        }
    } finally { $ErrorActionPreference = $oldPreference }
    if ($LASTEXITCODE -ne 0) { throw (($log | Select-Object -Last 7) -join [Environment]::NewLine) }
    $report = if ($calibrate.Checked) { 'calibration.html' } else { 'season.html' }
    Invoke-Item -LiteralPath (Join-Path $out $report)
} catch { [void][Windows.Forms.MessageBox]::Show($_.Exception.Message, '赛季模拟'); exit 1 }
finally { $form.Dispose() }
