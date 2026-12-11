# Switches Windows' long paths on, once, so videos with long names work. A video's working folder is named after it
# and so are the files in it, so a long release name passes Windows' 260-character limit, and the run stops such a
# video until long paths are on (README, Windows). It needs administrator rights: Windows asks once to allow it.
# Does nothing when they're on already. install.ps1 and update.bat run it. Created 2026-11-10. From the
# context-notes folder:
#
#     powershell -NoProfile -ExecutionPolicy Bypass -File scripts\long-paths.ps1

$Key = 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem'

function Test-LongPaths {
    $value = Get-ItemProperty -Path $Key -Name LongPathsEnabled -ErrorAction SilentlyContinue
    return ($null -ne $value -and $value.LongPathsEnabled -eq 1)
}

if (Test-LongPaths) { exit 0 }

Write-Host ''
Write-Host ('Switching long paths on, so videos with long names work. Windows will ask to allow it ' +
            '(once; it changes one Windows setting).') -ForegroundColor Cyan
# The setting needs an administrator's PowerShell: start one for this line alone, passed encoded so no quote is lost.
$Line = "Set-ItemProperty -Path '$Key' -Name LongPathsEnabled -Value 1 -Type DWord"
$Encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Line))
try {
    Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -WindowStyle Hidden -ErrorAction Stop `
        -ArgumentList "-NoProfile -EncodedCommand $Encoded"
} catch {
    # No in Windows' prompt ("The operation was canceled by the user"), or no administrator on this account
}

if (Test-LongPaths) {
    Write-Host ('Long paths are on. Sign out of Windows and back in (or restart) before you run a video with a ' +
                'long name.') -ForegroundColor Cyan
    exit 0
}
Write-Host ('Long paths are still off, so a video with a long name will stop with a message saying so. To switch ' +
            'them on later, open PowerShell as administrator and run:') -ForegroundColor Yellow
Write-Host "    Set-ItemProperty '$Key' LongPathsEnabled 1"
Write-Host 'then sign out of Windows and back in.'
exit 1
