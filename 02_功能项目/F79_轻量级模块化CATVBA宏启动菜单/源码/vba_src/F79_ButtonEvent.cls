VERSION 1.0 CLASS
BEGIN
  MultiUse = -1
END
Attribute VB_Name = "F79_ButtonEvent"
Attribute VB_GlobalNameSpace = False
Attribute VB_Creatable = False
Attribute VB_PredeclaredId = False
Attribute VB_Exposed = False
' Inspired by kantoku-code/CATIA_V5_SimpleMacroMenu (Copyright (c) 2020 kantoku, MIT License)
Option Explicit
Private WithEvents btn As MSForms.CommandButton
Private host As F79_MenuView
Private data As Object

Public Sub Bind(ByVal owner As F79_MenuView, ByVal control As MSForms.CommandButton, ByVal item As Object)
    Set host = owner: Set btn = control: Set data = item
End Sub

Public Sub Detach()
    Set btn = Nothing: Set host = Nothing: Set data = Nothing
End Sub

Public Function BeginModelessRun() As Boolean
    If gBusy Then Exit Function
    On Error GoTo failed
    gBusy = True
    host.UpdateStatus
    If host.Visible Then host.Repaint
    BeginModelessRun = True
    Exit Function
failed:
    EndModelessRun
End Function

Public Sub EndModelessRun()
    On Error Resume Next
    gBusy = False
    If Not host Is Nothing Then host.UpdateStatus
End Sub

Private Sub btn_Click()
    On Error GoTo failed
    Dim kind As String, path As String, moduleName As String, ep As String, docs As String
    Dim closeNow As Boolean, answer As String, ownsGuard As Boolean
    If gBusy Then Exit Sub
    kind = data("Type"): path = data("Path"): moduleName = data("Module")
    ep = data("Entry"): docs = data("DocTypes")
    closeNow = host.CloseOnRun Or host.IsModal
    If closeNow Then
        Unload host
    Else
        ownsGuard = BeginModelessRun()
        If Not ownsGuard Then Exit Sub
    End If
    answer = ExecuteMenuItemCore(kind, path, moduleName, ep, docs)
cleanup:
    On Error Resume Next
    If ownsGuard Then EndModelessRun
    If Left$(answer, 4) = "ERR|" Then MsgBox Mid$(answer, 5), vbExclamation, "F79"
    Exit Sub
failed:
    answer = "ERR|" & U("6267 884C 5931 8D25") & " " & Err.Description
    Resume cleanup
End Sub
