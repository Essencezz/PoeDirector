Option Explicit
Dim sh, fs, folder, executable, quote
Set sh = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
executable = fs.BuildPath(folder, "src-tauri\target\windows\PoeDirector.exe")
quote = Chr(34)
If Not fs.FileExists(executable) Then
    MsgBox "Windows build missing. Follow the build instructions in README.md.", vbCritical, "PoeDirector"
    WScript.Quit 1
End If
sh.Run quote & executable & quote, 1, False
