Option Explicit
Dim sh, fs, folder, launcher, result, q, log
Set sh = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
launcher = fs.BuildPath(folder, "Start-Market-Scanner.cmd")
log = fs.BuildPath(sh.ExpandEnvironmentStrings("%TEMP%"), "PoeDirector-startup.log")
q = Chr(34)
result = sh.Run("cmd.exe /d /s /c " & q & q & launcher & q & " --no-pause > " & q & log & q & " 2>&1" & q, 0, True)
If result <> 0 Then MsgBox "PoeDirector could not start. See " & log, vbCritical, "PoeDirector"
