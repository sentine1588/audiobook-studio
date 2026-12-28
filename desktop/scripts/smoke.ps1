# Run on a disposable Windows runner. Exercise the installed shell and WebView2.
param([Parameter(Mandatory)][string]$Installer, [string]$PreviousInstaller = $Installer)

$ErrorActionPreference = 'Stop'
$workspace = Join-Path $env:RUNNER_TEMP "Studio é $([guid]::NewGuid())"
$installDir = Join-Path $workspace 'Application'
$env:STUDIO_ROOT = Join-Path $workspace 'Library'
# The runner can supply an 8.3 alias for the temporary folder.
$root = python -c "import os, pathlib; path = pathlib.Path(os.environ['STUDIO_ROOT']); path.mkdir(parents=True); from audiobook_studio import store; from tests.fixtures import legacy; assert store.ROOT.samefile(path); legacy(store); print(store.ROOT)"
if ($LASTEXITCODE -ne 0 -or !$root) { throw 'Failed to prepare disposable recordings' }
$env:STUDIO_ROOT = $root
$env:WEBVIEW2_USER_DATA_FOLDER = Join-Path $workspace 'WebView'

function Invoke-StudioPost([string]$Path, [hashtable]$Data) {
    Invoke-RestMethod "$base/api/$Path" -Method Post -Headers @{'x-studio'='local'} `
        -ContentType 'application/json' -Body (ConvertTo-Json $Data)
}

function Wait-StudioJob([string]$Kind) {
    $deadline = [DateTime]::UtcNow.AddSeconds(90)
    while ([DateTime]::UtcNow -lt $deadline) {
        Start-Sleep -Milliseconds 300
        $job = (Invoke-RestMethod "$base/api/jobs") |
            Where-Object { $_.kind -eq $Kind } | Select-Object -First 1
        if ($job.state -eq 'complete') { return }
        if ($job.state -in 'failed','interrupted','review') { throw "$Kind failed. $($job.error)" }
    }
    throw "Timed out waiting for $Kind"
}

function Wait-StudioLibrary([System.Diagnostics.Process]$Process, [int]$Port) {
    $deadline = [DateTime]::UtcNow.AddSeconds(90)
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($Process.HasExited) { throw "Studio exited during startup ($($Process.ExitCode))" }
        Start-Sleep -Milliseconds 500
        try {
            $pages = Invoke-RestMethod "http://127.0.0.1:$Port/json/list" -TimeoutSec 3
        } catch {
            # WebView2 starts asynchronously.
            continue
        }
        foreach ($page in $pages) {
            if ($page.title -like 'Library *Audiobook Studio' -and
                $page.url -match '^(http://127\.0\.0\.1:\d+)/studio/$') {
                return $Matches[1]
            }
        }
    }
    throw 'WebView2 did not load the React library.'
}

# First launch uses a published baseline. The second launch installs the
# candidate over the same application and opens the same disposable library.
# Without -PreviousInstaller this is a same-build reinstall check only.
foreach ($launch in 1, 2) {
    $build = if ($launch -eq 1) { $PreviousInstaller } else { $Installer }
    $setup = Start-Process -FilePath $build -ArgumentList "/S /D=$installDir" -PassThru -Wait
    if ($setup.ExitCode -ne 0) { throw "NSIS failed ($($setup.ExitCode))" }
    $apps = @(Get-ChildItem -LiteralPath $installDir -Filter '*.exe' -File -Exclude 'uninstall.exe')
    if ($apps.Count -ne 1) { throw 'Expected one installed application' }
    foreach ($path in @("$installDir/runtime/python.exe", "$installDir/tools/ffmpeg.exe",
                        "$installDir/tools/ffprobe.exe", "$installDir/tools/sox.exe")) {
        if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing $path" }
    }
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $listener.Stop()
    $env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = "--remote-debugging-port=$port"
    $studio = Start-Process -FilePath $apps[0].FullName -WorkingDirectory $installDir -PassThru
    try {
        $base = Wait-StudioLibrary $studio $port
        $library = Invoke-RestMethod "$base/api/library"
        if ($library.root -ne $env:STUDIO_ROOT) { throw 'Unexpected library directory' }
        if ($launch -eq 1) {
            $book = Invoke-RestMethod "$base/api/import" -Method Post -Headers @{'x-studio'='local'} `
                -Body @{title='First launch'; text='The studio opened.'}
            if (!$book.id) { throw 'Import failed' }
            $null = Invoke-StudioPost 'existing' @{}
            Wait-StudioJob 'scan'
            foreach ($chapter in 1, 2) {
                $takes = Invoke-RestMethod "$base/api/books/existing/takes/$chapter/002-01"
                $null = Invoke-StudioPost 'books/existing/approve' @{chapter=$chapter; take=$takes[0].id}
            }
            $null = Invoke-StudioPost 'books/existing/jobs' @{kind='master'; chapters=@(1,2)}
            Wait-StudioJob 'master'
        } elseif ($book.id -notin $library.books.id) {
            throw 'Imported project missing after restart'
        }
        $project = Invoke-RestMethod "$base/api/books/existing"
        $master = $project.assets | Where-Object { $_.kind -eq 'master' }
        if (!$master.path -or ($master.meta.chapters -join ',') -ne '1,2') { throw 'Missing two-chapter master' }
        $audio = Join-Path $env:STUDIO_ROOT $master.path
        $voice = $project.cast.iris
        $line = (Invoke-RestMethod "$base/api/books/existing/chapters/1") |
            Where-Object { $_.id -eq '002-01' }
        if (!$voice -or !$line.take -or !$line.path) { throw 'Missing assigned voice or selected take' }
        $voiceRef = $project.voices | Where-Object { $_.id -eq $voice }
        if (!$voiceRef.available) { throw 'Assigned voice no longer available' }
        $masterHash = (Get-FileHash -LiteralPath $audio -Algorithm SHA256).Hash
        $takeHash = (Get-FileHash -LiteralPath (Join-Path $env:STUDIO_ROOT $line.path) -Algorithm SHA256).Hash
        if ($launch -eq 1) {
            $previous = @{voice=$voice; take=$line.take; takePath=$line.path; takeHash=$takeHash;
                          masterPath=$master.path; masterHash=$masterHash; masterId=$master.id;
                          projectRev=$project.rev}
        } else {
            if ($voice -ne $previous.voice -or $line.take -ne $previous.take -or
                $line.path -ne $previous.takePath -or $takeHash -ne $previous.takeHash -or
                $master.path -ne $previous.masterPath -or $master.id -ne $previous.masterId -or
                $masterHash -ne $previous.masterHash -or $project.rev -ne $previous.projectRev) {
                throw 'In-place upgrade changed the library selection, assignment, revision or exported audio'
            }
            $backup = Invoke-StudioPost 'backups' @{}
            if (!$backup.id -or !$backup.count) { throw 'Library backup failed' }
            $restored = Invoke-StudioPost 'backups/restore' @{id=$backup.id; confirm=$true}
            if (!$restored.path -or $restored.path -eq $env:STUDIO_ROOT) { throw 'Invalid restored copy' }
            if ((Get-FileHash -LiteralPath (Join-Path $restored.path $master.path) -Algorithm SHA256).Hash -ne $masterHash -or
                (Get-FileHash -LiteralPath (Join-Path $restored.path $line.path) -Algorithm SHA256).Hash -ne $takeHash) {
                throw 'Restored media differs from selected take or master'
            }
        }
        $probe = & "$installDir/tools/ffprobe.exe" -v error -show_chapters -of json $audio | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0 -or $probe.chapters.Count -ne 2) { throw 'Invalid M4B chapter markers' }
        $studio.Refresh()
        if (!$studio.CloseMainWindow() -or !$studio.WaitForExit(20000) -or $studio.ExitCode -ne 0) {
            throw 'Native close failed'
        }
    } finally {
        if (!$studio.HasExited) { $studio.Kill($true) }
        $studio.Dispose()
    }
}
