Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
script = dir & "\build_gui.py"
Function TryRun(exe)
    On Error Resume Next
    Err.Clear
    shell.Run exe & " """ & script & """", 0, False
    TryRun = (Err.Number = 0)
End Function
If Not TryRun("pythonw.exe") Then
    If Not TryRun("pyw.exe") Then
        If Not TryRun("python.exe") Then
            If Not TryRun("py.exe") Then
                MsgBox "Python 3.10+ not found. Please install Python and check Add Python to PATH.", 16, "Kacha Deploy"
            End If
        End If
    End If
End If
