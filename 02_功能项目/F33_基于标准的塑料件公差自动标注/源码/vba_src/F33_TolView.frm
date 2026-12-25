VERSION 5.00
Begin {C62A69F0-16DC-11CE-9E98-00AA00574A4F} F33_TolView
   Caption = "F33"
End
Attribute VB_Name = "F33_TolView"
Attribute VB_GlobalNameSpace = False
Attribute VB_Creatable = False
Attribute VB_PredeclaredId = True
Attribute VB_Exposed = False
' F33 | v0.1
' Reference: Scibourne23/Vectia-CATIA-Macros
' Copyright (c) 2025 VikramKR232, MIT License (full notice in README.md).
Option Explicit
Private handlers As Collection, db As Object, current As Object
Private busy As Boolean, config As String, lastPreview As String, blocked As Long

Private Function c(ByVal id As String) As Object
    Set c = Me.Controls(id)
End Function

Private Sub AddCtl(ByVal kind As String, ByVal id As String, ByVal title As String, ByVal x As Single, ByVal y As Single, ByVal w As Single, ByVal h As Single)
    Dim ctl As Object, handler As F33_TolEvents, k As Variant
    Set ctl = Me.Controls.Add("Forms." & kind & ".1", id, True)
    ctl.Move x, y, w, h
    ctl.Font.name = "Microsoft YaHei": ctl.Font.Size = 9
    Select Case kind
        Case "ComboBox"
            ctl.style = 2
            For Each k In Split(title, "|")
                ctl.AddItem k
            Next
            If ctl.ListCount Then ctl.ListIndex = 0
        Case "TextBox"
            ctl.MultiLine = True: ctl.Locked = True: ctl.ScrollBars = 2: ctl.WordWrap = True
            ctl.BackColor = RGB(255, 255, 255)
            Exit Sub
        Case Else
            ctl.Caption = title
            If kind = "Label" Then
                ctl.ForeColor = RGB(21, 66, 95): ctl.BackStyle = 0
                If Left$(id, 1) = "H" Then ctl.Font.Bold = True
                Exit Sub
            End If
            If kind <> "CommandButton" Then ctl.BackStyle = 0
    End Select
    Set handler = New F33_TolEvents
    handler.Bind Me, ctl, kind: handlers.Add handler
End Sub

Private Sub UserForm_Initialize()
    busy = True
    Set handlers = New Collection
    Me.Caption = "F33   /   " & U("5851 6599 4EF6 516C 5DEE 81EA 52A8 6807 6CE8") & "    " & SCRIPT_VERSION
    Me.Width = 624: Me.Height = 522: Me.BackColor = RGB(241, 245, 248)
    AddCtl "Label", "Hstd", U("0030 0031 0020 0020 0020 6807 51C6 4F53 7CFB"), 14, 10, 172, 15
    AddCtl "Label", "Hmat", U("6750 6599 65CF 0020 002F 0020 7528 9014"), 194, 10, 300, 15
    AddCtl "Label", "Hgrade", U("516C 5DEE 7B49 7EA7"), 510, 10, 88, 15
    AddCtl "ComboBox", "system", "", 14, 27, 172, 20
    AddCtl "ComboBox", "material", "", 194, 27, 308, 20
    AddCtl "ComboBox", "grade", "", 510, 27, 88, 20
    AddCtl "Label", "desc", "", 14, 52, 584, 18
    AddCtl "Label", "Hscope", U("0030 0032 0020 0020 0020 4F5C 7528 8303 56F4"), 14, 77, 90, 17
    AddCtl "OptionButton", "SELECTION", U("9884 9009 5C3A 5BF8"), 108, 75, 103, 19
    AddCtl "OptionButton", "ACTIVE_VIEW", U("5F53 524D 89C6 56FE"), 220, 75, 104, 19
    AddCtl "OptionButton", "ACTIVE_SHEET", U("5F53 524D 56FE 7EB8 9875"), 333, 75, 118, 19
    AddCtl "OptionButton", "ALL_SHEETS", U("5168 90E8 56FE 7EB8 9875"), 462, 75, 136, 19
    c(IIf(HasSelection(), "SELECTION", "ACTIVE_SHEET")).value = True
    AddCtl "Label", "Hstyle", U("0030 0033 0020 0020 0020 8FC7 6EE4 4E0E 683C 5F0F"), 14, 104, 103, 17
    AddCtl "Label", "styleLabel", U("663E 793A 6837 5F0F"), 127, 104, 66, 16
    AddCtl "ComboBox", "style", "TOL_NUM2|ANS_NUM2|DIN_NUM2|TOL_1.0", 194, 101, 133, 20
    AddCtl "Label", "roundLabel", U("5706 6574 65B9 5F0F"), 345, 104, 66, 16
    AddCtl "ComboBox", "rounding", U("7CBE 786E 6807 51C6 503C") & "|0.05 mm|0.01 mm", 414, 101, 184, 20
    AddCtl "CheckBox", "protect", U("4FDD 62A4 5DF2 6709 516C 5DEE"), 14, 129, 154, 18
    AddCtl "CheckBox", "radius", U("5305 542B 534A 5F84 002F 5706 89D2 5C3A 5BF8"), 179, 129, 170, 18
    AddCtl "CheckBox", "black", U("5E94 7528 540E 91CD 7F6E 5DF2 5904 7406 5C3A 5BF8 4E3A 9ED1 8272"), 355, 129, 243, 18
    AddCtl "CheckBox", "note", U("5199 5165 002F 66F4 65B0 56FE 7EB8 516C 5DEE 603B 6CE8"), 14, 151, 207, 18
    AddCtl "CheckBox", "csv", U("5BFC 51FA 0020 0043 0053 0056 0020 5BA1 6838 6E05 5355"), 230, 151, 180, 18
    c("protect").value = True: c("note").value = True
    AddCtl "CommandButton", "NW", U("9009 533A 6807 84DD 0028 004E 0057 0029"), 14, 177, 108, 25
    AddCtl "CommandButton", "PRESERVE", U("9009 533A 6807 7EFF 0028 4FDD 62A4 0029"), 129, 177, 112, 25
    AddCtl "CommandButton", "CLEAR", U("6E05 9664 4E00 822C 516C 5DEE"), 248, 177, 110, 25
    AddCtl "CommandButton", "export", U("5BFC 51FA 4F01 6807 6A21 677F"), 365, 177, 112, 25
    AddCtl "CommandButton", "reload", U("91CD 65B0 52A0 8F7D 4F01 6807"), 484, 177, 114, 25
    AddCtl "Label", "Hpreview", U("0030 0034 0020 0020 0020 53EA 8BFB 9884 89C8 0020 002F 0020 6267 884C 660E 7EC6"), 14, 212, 584, 16
    AddCtl "TextBox", "report", "", 14, 231, 584, 139
    AddCtl "Label", "saveHint", U("5B8F 4E0D 81EA 52A8 4FDD 5B58 3002 68C0 67E5 540E 8BF7 4FDD 5B58 6216 53E6 5B58 FF1B 653E 5F03 5173 95ED 5C06 540C 65F6 4E22 5931 672C 6587 6863 5176 4ED6 672A 4FDD 5B58 7F16 8F91 3002"), 14, 379, 584, 20
    AddCtl "CommandButton", "preview", U("53EA 8BFB 9884 89C8"), 14, 405, 177, 30
    AddCtl "CommandButton", "apply", U("786E 8BA4 5E94 7528 516C 5DEE"), 199, 405, 212, 30
    AddCtl "CommandButton", "cancel", U("5173 95ED 002F 53D6 6D88"), 419, 405, 179, 30
    c("apply").BackColor = RGB(19, 92, 124): c("apply").ForeColor = vbWhite
    c("cancel").Cancel = True
    AddCtl "Label", "status", "", 14, 444, 584, 23
    ReloadData
    busy = False
End Sub

Private Sub ReloadData()
    Dim msg As String, enc As String, k As Variant
    Set db = Standards(config, msg, enc)
    c("system").Clear
    For Each k In db.keys
        c("system").AddItem db(k)("Name") & "  [" & k & "]"
    Next
    c("system").ListIndex = 0: ChooseSystem
    Invalidate
    c("report").value = U("5DF2 52A0 8F7D 6807 51C6 6570 0020") & db.Count & "  " & enc & vbCrLf & msg
End Sub

Private Function SystemKey() As String
    Dim keys As Variant
    keys = db.keys: SystemKey = keys(c("system").ListIndex)
End Function

Private Sub ChooseSystem()
    Dim k As Variant, idx As Long
    Set current = db(SystemKey())
    c("material").Clear: c("grade").Clear
    For Each k In current("Grades").keys
        c("grade").AddItem k
    Next
    For Each k In current("Materials").keys
        c("material").AddItem k
        If current("Materials")(k) = current("DefaultGrade") Then idx = c("material").ListCount - 1
    Next
    c("material").ListIndex = idx
    c("grade").value = current("DefaultGrade")
    c("desc").Caption = Describe(current)
End Sub

Private Function ScopeKey() As String
    Dim k As Variant
    For Each k In Array("SELECTION", "ACTIVE_VIEW", "ACTIVE_SHEET", "ALL_SHEETS")
        If c(k).value Then ScopeKey = k: Exit Function
    Next
End Function

Private Function RunJob(ByVal writeNow As Boolean, ByVal path As String) As String
    Dim mode As String
    mode = Choose(c("rounding").ListIndex + 1, "NONE", "0.05", "0.01")
    If writeNow Then
        RunJob = ApplyTolerancesSilent(SystemKey(), c("grade").value, ScopeKey(), c("radius").value, Not c("protect").value, c("style").value, mode, c("black").value, c("note").value, path, config)
    Else
        RunJob = PreviewTolerancesSilent(SystemKey(), c("grade").value, ScopeKey(), c("radius").value, Not c("protect").value, c("style").value, mode, c("black").value, c("note").value, config)
    End If
End Function

Private Sub Invalidate()
    lastPreview = "": c("apply").Enabled = False
    c("status").Caption = U("8BF7 6838 5BF9 9009 9879 5E76 91CD 65B0 9884 89C8")
    c("report").value = ""
End Sub

Private Function outputPath(ByVal ext As String) As String
    Dim path As String, fs As Object
    path = CATIA.FileSelectionBox(U("9009 62E9 8F93 51FA 6587 4EF6"), "*." & ext, 1)
    If Len(path) = 0 Then Exit Function
    If LCase$(Right$(path, 4)) <> "." & ext Then path = path & "." & ext
    Set fs = CreateObject("Scripting.FileSystemObject")
    If fs.FileExists(path) Then
        If MsgBox(U("8986 76D6 5DF2 6709 6587 4EF6 FF1F") & vbCrLf & path, vbYesNo + vbDefaultButton2) <> vbYes Then Exit Function
    End If
    outputPath = path
End Function

Public Sub Dispatch(ByVal id As String)
    Dim msg As String, path As String
    If busy Then blocked = blocked + 1: Exit Sub
    On Error GoTo failed
    busy = True
    Select Case id
        Case "cancel": Me.Hide
        Case "reload": ReloadData
        Case "export"
            path = outputPath("ini")
            If Len(path) Then msg = ExportStandardTemplateSilent(path)
        Case "NW", "PRESERVE", "CLEAR"
            msg = Maintenance(id, ScopeKey(), c("radius").value, c("black").value)
            Invalidate
        Case "preview"
            msg = RunJob(False, "")
            lastPreview = msg: c("apply").Enabled = (Left$(msg, 2) = "OK")
        Case "apply"
            If Len(lastPreview) = 0 Or RunJob(False, "") <> lastPreview Then Invalidate: GoTo cleanup
            If c("csv").value Then
                path = outputPath("csv")
                If Len(path) = 0 Then GoTo cleanup
            End If
            If MsgBox(U("786E 8BA4 5199 5165 5F53 524D 5DE5 7A0B 56FE FF1F") & vbCrLf & lastPreview, vbQuestion + vbYesNo + vbDefaultButton2, "F33") <> vbYes Then GoTo cleanup
            msg = RunJob(True, path)
            Invalidate
        Case Else
            If id = "system" Then ChooseSystem
            If id = "material" Then c("grade").value = current("Materials")(c("material").value)
            Invalidate
    End Select
    If Len(msg) Then
        c("report").value = Replace$(msg, "|", vbCrLf)
        c("status").Caption = Left$(msg, 88)
    End If
cleanup:
    busy = False
    Exit Sub
failed:
    msg = Err.Description: Invalidate: c("status").Caption = msg
    Resume cleanup
End Sub

Public Function SelfTest(ByVal path As String) As String
    Dim a As Object, b As Object, n As Long, i As Long, j As Long, pairs As Long
    busy = True: config = path: ReloadData
    For Each a In Me.Controls
        If a.Left < 0 Or a.Top < 0 Or a.Left + a.Width > Me.InsideWidth Or a.Top + a.Height > Me.InsideHeight Then Err.Raise 5, , "bounds " & a.name
        For Each b In Me.Controls
            If a.name <> b.name And a.Left < b.Left + b.Width And b.Left < a.Left + a.Width And a.Top < b.Top + b.Height And b.Top < a.Top + a.Height Then Err.Raise 5, , a.name & " overlaps " & b.name
        Next
    Next
    n = blocked: Dispatch "preview"
    If blocked <> n + 1 Then Err.Raise 5, , "busy"
    busy = False
    For i = 0 To db.Count - 1
        c("system").ListIndex = i
        If Not current Is db(SystemKey()) Then Err.Raise 5, , "system"
        For j = 0 To c("material").ListCount - 1
            c("material").ListIndex = j
            If c("grade").value <> current("Materials")(c("material").value) Then Err.Raise 5, , "grade"
            pairs = pairs + 1
        Next
    Next
    c("system").ListIndex = 0: c("material").ListIndex = 2
    c("ALL_SHEETS").value = True: Dispatch "preview"
    If Not c("apply").Enabled Or InStr(lastPreview, "|W=") = 0 Then Err.Raise 5, , "preview " & lastPreview
    SelfTest = "OK|controls=" & Me.Controls.Count & "|overlap=0|bounds=0|pairs=" & pairs & "|busy=blocked|" & lastPreview
    c("grade").ListIndex = 0
    If c("apply").Enabled Then Err.Raise 5, , "stale preview"
End Function

Public Sub Detach()
    Dim h As F33_TolEvents
    For Each h In handlers
        h.Detach
    Next
    Set handlers = Nothing
End Sub

Private Sub UserForm_QueryClose(Cancel As Integer, CloseMode As Integer)
    If CloseMode = 0 Then Cancel = True: Me.Hide
End Sub
