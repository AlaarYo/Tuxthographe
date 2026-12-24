Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")
strDir = objFSO.GetParentFolderName(WScript.ScriptFullName)
strPythonW = strDir & "\.venv\Scripts\pythonw.exe"
strMain = strDir & "\main.py"
If objFSO.FileExists(strPythonW) Then
    objShell.CurrentDirectory = strDir
    objShell.Run """" & strPythonW & """ """ & strMain & """", 0, False
Else
    MsgBox "Environnement virtuel .venv introuvable dans : " & strDir, 16, "Tuxthographe"
End If
