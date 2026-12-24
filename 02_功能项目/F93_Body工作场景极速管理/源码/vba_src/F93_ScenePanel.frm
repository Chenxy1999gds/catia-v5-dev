VERSION 5.00
Begin {C62A69F0-16DC-11CE-9E98-00AA00574A4F} F93_ScenePanel
   Caption = "F93"
   StartUpPosition = 1
End
Attribute VB_Name = "F93_ScenePanel"
Attribute VB_PredeclaredId = True
Option Explicit
Private WithEvents filterBox As MSForms.TextBox
Private WithEvents scenes As MSForms.ListBox
Private WithEvents btnSwitch As MSForms.CommandButton
Private WithEvents btnBack As MSForms.CommandButton
Private WithEvents btnNew As MSForms.CommandButton
Private WithEvents btnUpdate As MSForms.CommandButton
Private WithEvents btnRename As MSForms.CommandButton
Private WithEvents btnDelete As MSForms.CommandButton
Private WithEvents btnShow As MSForms.CommandButton
Private WithEvents btnHide As MSForms.CommandButton
Private WithEvents btnOnly As MSForms.CommandButton
Private WithEvents btnRefresh As MSForms.CommandButton
Private WithEvents btnEsc As MSForms.CommandButton
Private bound As Object, model As Object, info As Object, activeLine As Object, status As Object
Private ready As Boolean, rebuilding As Boolean, running As Boolean

Private Function Make(ByVal kind As String, ByVal id As String, ByVal title As String, _
                      ByVal x As Single, ByVal y As Single, ByVal w As Single, ByVal h As Single) As Object
    Dim c As Object
    Set c = Me.Controls.Add("Forms." & kind & ".1", id, True)
    c.Move x, y, w, h
    c.Font.Name = "Microsoft YaHei UI"
    c.Font.Size = 9
    c.ForeColor = RGB(26, 51, 73)
    If Len(title) Then c.Caption = title
    If kind = "Label" Then c.BackStyle = 0: c.WordWrap = False
    If kind = "CommandButton" Then c.BackColor = RGB(231, 238, 244)
    Set Make = c
End Function

Private Function Button(ByVal id As String, ByVal title As String, ByVal x As Single, ByVal y As Single, ByVal w As Single) As MSForms.CommandButton
    Set Button = Make("CommandButton", id, title, x, y, w, 24)
End Function

Private Sub Layout()
    Dim c As Object
    Me.Caption = U("0042 006F 0064 0079 0020 5DE5 4F5C 573A 666F") & "   " & SCRIPT_VERSION
    Me.BackColor = RGB(247, 250, 252)
    Me.Width = 344 + (Me.Width - Me.InsideWidth)
    Me.Height = 370 + (Me.Height - Me.InsideHeight)
    Set info = Make("Label", "docInfo", "", 12, 10, 320, 18)
    info.Font.Bold = True: info.Font.Size = 10
    Set activeLine = Make("Label", "lastScene", "", 12, 32, 320, 16)
    activeLine.ForeColor = RGB(0, 105, 100)
    Set c = Make("Label", "filterLabel", U("7B5B 9009 573A 666F"), 12, 56, 56, 17)
    Set filterBox = Make("TextBox", "keyword", "", 70, 52, 262, 21)
    Set scenes = Make("ListBox", "sceneList", "", 12, 81, 320, 142)
    scenes.IntegralHeight = False: scenes.Height = 142
    scenes.ColumnCount = 3: scenes.ColumnWidths = "299 pt;0 pt;0 pt"
    scenes.Font.Size = 10
    Set btnSwitch = Button("goScene", U("5207 6362 5230 6240 9009 573A 666F"), 12, 232, 170)
    btnSwitch.BackColor = RGB(0, 104, 102): btnSwitch.ForeColor = vbWhite: btnSwitch.Font.Bold = True
    Set btnBack = Button("backScene", U("8FD4 56DE 5207 6362 524D"), 188, 232, 144)
    Set btnNew = Button("saveScene", U("53E6 5B58 4E3A 65B0 573A 666F"), 12, 263, 96)
    Set btnUpdate = Button("changeScene", U("66F4 65B0 6240 9009 573A 666F"), 114, 263, 95)
    Set btnRename = Button("nameScene", U("91CD 547D 540D"), 215, 263, 58)
    Set btnDelete = Button("removeScene", U("5220 9664"), 279, 263, 53)
    btnDelete.ForeColor = RGB(160, 42, 42)
    Set btnShow = Button("showBodies", U("5168 663E 0020 0042 006F 0064 0079"), 12, 300, 77)
    Set btnHide = Button("hideBodies", U("5168 9690 0020 0042 006F 0064 0079"), 94, 300, 77)
    Set btnOnly = Button("onlyBodies", U("4EC5 663E 6240 9009"), 176, 300, 82)
    Set btnRefresh = Button("reload", U("5237 65B0"), 263, 300, 69)
    Set status = Make("Label", "statusText", "", 12, 334, 320, 32)
    status.WordWrap = True: status.ForeColor = RGB(65, 86, 108)
    Set btnEsc = Button("escapeKey", "", -50, 0, 8)
    btnEsc.Cancel = True: btnEsc.TabStop = False
    ready = True
End Sub

Public Sub Bind(ByVal doc As Object)
    If Not ready Then Layout
    If Not bound Is doc Then filterBox.Text = ""
    Set bound = doc
    Reload ""
End Sub

Private Sub Reload(ByVal prefer As String)
    Dim xml As String, root As Object, node As Object, title As String, count As String, depth As Long, last As String
    xml = ListScenesSilent(bound)
    Set model = CreateObject("Msxml2.DOMDocument.6.0")
    If Not model.loadXML(xml) Then Err.Raise 5, , xml
    Set root = model.documentElement
    count = root.getAttribute("topCount")
    If count = "?" Then
        count = root.getAttribute("bodyCount") & U("0020 4E2A 0020 0042 006F 0064 0079 FF08 542B 5E03 5C14 5B50 4F53 FF09")
    Else
        count = count & U("0020 4E2A 9876 5C42 0020 0042 006F 0064 0079")
    End If
    info.Caption = count & "    " & root.getAttribute("document")
    info.ControlTipText = info.Caption
    title = U("672A 5173 8054")
    For Each node In root.selectNodes("scene")
        If node.getAttribute("key") = root.getAttribute("active") Then title = node.getAttribute("name")
    Next
    If root.getAttribute("elapsedMs") <> "-1" Then
        last = U("4E0A 6B21 64CD 4F5C")
        If root.getAttribute("lastAction") = "switch" Then last = U("4E0A 6B21 5207 6362")
        last = last & " " & root.getAttribute("elapsedMs") & " ms     "
    End If
    activeLine.Caption = last & U("6700 8FD1 6FC0 6D3B 0020 0020") & title
    activeLine.ControlTipText = activeLine.Caption
    depth = CLng(root.getAttribute("undoDepth"))
    btnBack.Enabled = (depth > 0 Or root.getAttribute("canLegacy") = "True")
    btnBack.Caption = U("8FD4 56DE 5207 6362 524D") & " (" & depth & ")"
    If depth = 0 And btnBack.Enabled Then btnBack.Caption = U("8FD4 56DE 5207 6362 524D FF08 65E7 5907 4EFD FF09")
    If prefer = "" Then prefer = root.getAttribute("active")
    FilterList prefer
    status.Caption = U("53CC 51FB 5207 6362 FF0C 0045 0073 0063 0020 5173 95ED 3002 624B 52A8 8C03 6574 540E 53EF 53E6 5B58 6216 66F4 65B0 3002")
End Sub

Private Sub FilterList(ByVal prefer As String)
    Dim node As Object, pick As Long, i As Long, name As String, key As String, count As String
    If model Is Nothing Then Exit Sub
    rebuilding = True
    scenes.Clear
    For Each node In model.selectNodes("/BodyScenes/scene")
        name = node.getAttribute("name")
        If InStr(1, name, Trim$(filterBox.Text), vbTextCompare) > 0 Then
            key = node.getAttribute("key")
            count = "?"
            If Not IsNull(node.getAttribute("count")) Then count = node.getAttribute("count")
            scenes.AddItem name & "  (" & count & U("0020 4E2A 0020 0042 006F 0064 0079") & ")"
            scenes.List(i, 1) = key: scenes.List(i, 2) = name
            If key = prefer Then pick = i
            i = i + 1
        End If
    Next
    If i > 0 Then scenes.ListIndex = pick
    btnSwitch.Enabled = (i > 0): btnUpdate.Enabled = (i > 0)
    btnRename.Enabled = (i > 0): btnDelete.Enabled = (i > 0)
    rebuilding = False
End Sub

Public Function Probe(ByVal keyword As String) As String
    filterBox.Text = keyword
    Probe = "OK|controls=" & Me.Controls.Count & "|matches=" & scenes.ListCount & "|header=" & info.Caption & "|back=" & btnBack.Caption
    If scenes.ListCount Then Probe = Probe & "|first=" & scenes.List(0, 0)
End Function

Private Sub Act(ByVal action As String)
    Dim key As String, name As String, label As String, ans As String, doc As Object, question As String
    If running Or rebuilding Then Exit Sub
    On Error GoTo failed
    running = True
    If Not IsPartActive(bound) Then
        If CATIA.Documents.Count Then Set doc = CATIA.ActiveDocument
        If IsPartActive(doc) Then
            Bind doc
            status.Caption = U("5DF2 5207 6362 96F6 4EF6 5E76 5237 65B0 FF0C 8BF7 91CD 65B0 9009 62E9 64CD 4F5C 3002")
        Else
            status.Caption = U("8BF7 5148 6FC0 6D3B 0020 0043 0041 0054 0050 0061 0072 0074 3002")
        End If
        GoTo done
    End If
    If action = "refresh" Then Reload "": GoTo done
    Select Case action
        Case "switch", "rename", "delete", "update"
            If scenes.ListIndex < 0 Then GoTo done
            key = scenes.List(scenes.ListIndex, 1)
            name = scenes.List(scenes.ListIndex, 2)
    End Select
    Select Case action
        Case "new", "rename"
            label = Trim$(InputBox(U("8F93 5165 573A 666F 540D 79F0"), Me.Caption, name))
            If label = "" Then GoTo done
        Case "delete", "update"
            question = U("5220 9664 573A 666F 8BB0 5F55 300C") & name & U("300D FF1F")
            If action = "update" Then question = U("7528 5F53 524D 663E 793A 7684 0020 0042 006F 0064 0079 0020 66F4 65B0 300C") & name & U("300D FF1F")
            If MsgBox(question, vbOKCancel Or vbQuestion Or vbDefaultButton2, Me.Caption) <> vbOK Then GoTo done
    End Select
    If Not IsPartActive(bound) Then status.Caption = U("6D3B 52A8 6587 6863 5DF2 53D8 5316 FF0C 8BF7 5237 65B0 3002"): GoTo done
    ans = RunSceneActionSilent(bound, action, key, label)
    If Left$(ans, 3) = "OK|" Then
        If action = "new" Or action = "rename" Then filterBox.Text = ""
        Reload key
    Else
        status.Caption = Split(Split(ans, "|msg=")(1), "|")(0)
        status.ControlTipText = ans
    End If
done:
    running = False
    Exit Sub
failed:
    status.Caption = Err.Description
    Resume done
End Sub

Private Sub filterBox_Change()
    If ready And Not running Then FilterList ""
End Sub
Private Sub scenes_DblClick(ByVal Cancel As MSForms.ReturnBoolean)
    Act "switch"
End Sub
Private Sub btnSwitch_Click()
    Act "switch"
End Sub
Private Sub btnBack_Click()
    Act "back"
End Sub
Private Sub btnNew_Click()
    Act "new"
End Sub
Private Sub btnUpdate_Click()
    Act "update"
End Sub
Private Sub btnRename_Click()
    Act "rename"
End Sub
Private Sub btnDelete_Click()
    Act "delete"
End Sub
Private Sub btnShow_Click()
    Act "show_all"
End Sub
Private Sub btnHide_Click()
    Act "hide_all"
End Sub
Private Sub btnOnly_Click()
    Act "isolate_selected"
End Sub
Private Sub btnRefresh_Click()
    Act "refresh"
End Sub
Private Sub btnEsc_Click()
    Unload Me
End Sub
Private Sub UserForm_QueryClose(Cancel As Integer, CloseMode As Integer)
    Cancel = CInt(running)
    If Not running Then Set bound = Nothing: Set model = Nothing
End Sub
