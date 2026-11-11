$dir = $args[0]
$target = Join-Path $dir 'Start FollowUp Desk.bat'
Set-Content -Path $target -Value '@echo off'
$s=(New-Object -ComObject WScript.Shell).CreateShortcut($dir+'\FollowUp Desk.lnk'); $s.TargetPath=$target; $s.WorkingDirectory=$dir; $s.WindowStyle=7; $s.Save()
$r=(New-Object -ComObject WScript.Shell).CreateShortcut($dir+'\FollowUp Desk.lnk')
"target=" + $r.TargetPath; "workdir=" + $r.WorkingDirectory; "style=" + $r.WindowStyle
