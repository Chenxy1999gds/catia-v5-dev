VERSION 5.00
Begin {C62A69F0-16DC-11CE-9E98-00AA00574A4F} F79_MenuView
   Caption         =   "F79"
   ClientHeight    =   3030
   ClientLeft      =   120
   ClientTop       =   450
   ClientWidth     =   4560
   OleObjectBlob   =   "F79_MenuView.frx":0000
   StartUpPosition =   1
End
Attribute VB_Name = "F79_MenuView"
Attribute VB_GlobalNameSpace = False
Attribute VB_Creatable = False
Attribute VB_PredeclaredId = True
Attribute VB_Exposed = False
' Inspired by kantoku-code/CATIA_V5_SimpleMacroMenu (Copyright (c) 2020 kantoku, MIT License)
Option Explicit
Private cat As Object, st As Object, tabs As MSForms.MultiPage
Private handlers As Collection, tools As F79_ToolEvent
Private requested As String, area As Single, tabH As Single
Private built As Boolean, matchCount As Long, needsFit As Boolean
Public CloseOnRun As Boolean
Public IsModal As Boolean

Private Function Make(ByVal kind As String, ByVal id As String, ByVal title As String, ByVal x As Single, ByVal y As Single, ByVal w As Single, ByVal h As Single) As Object
    Dim control As Object
    If built Then
        Set control = Me.Controls(id)
    Else
        Set control = Me.Controls.Add("Forms." & kind & ".1", id, True)
    End If
    control.Move x, y, w, h
    If Len(title) Then control.Caption = title
    control.Font.Name = "Microsoft YaHei UI"
    control.Font.Size = 9
    Set Make = control
End Function

Public Sub Build(ByVal configPath As String)
    Dim ctl As Object, y As Single
    requested = configPath
    Set cat = Catalog(requested, "", True): Set st = cat("Settings")
    If Not built Then IsModal = st("Modal")
    CloseOnRun = st("CloseOnRun")
    Me.Caption = st("Title") & "   " & SCRIPT_VERSION
    Me.BackColor = RGB(242, 246, 250)
    area = (st("ButtonWidth") + 6) * st("Columns") + 34
    If area < 406 Then area = 406
    tabH = 60 + (st("ButtonHeight") + 5) * st("MaxVisibleRows")
    If tabH > 465 Then tabH = 465
    Me.Width = area + 32: Me.Height = tabH + 148
    Set ctl = Make("Label", "lblSearch", U("5173 952E 8BCD 641C 7D22"), 12, 14, 61, 18)
    Set ctl = Make("TextBox", "txtSearch", "", 78, 10, area - 194, 22)
    Set ctl = Make("CommandButton", "cmdClear", U("6E05 7A7A"), area - 110, 10, 44, 22)
    Set ctl = Make("Label", "lblCount", "", area - 59, 14, 70, 17)
    Set tabs = Make("MultiPage", "mpGroups", "", 11, 41, area, tabH)
    y = 50 + tabH
    Set ctl = Make("CheckBox", "chkClose", U("6267 884C 540E 81EA 52A8 5173 95ED"), 11, y, 116, 22)
    ctl.value = CloseOnRun
    Set ctl = Make("CommandButton", "cmdRefresh", U("5237 65B0"), area - 251, y, 53, 23)
    Set ctl = Make("CommandButton", "cmdTemplate", U("751F 6210 914D 7F6E 6A21 677F"), area - 192, y, 95, 23)
    Set ctl = Make("CommandButton", "cmdOpen", U("6253 5F00 914D 7F6E 76EE 5F55"), area - 91, y, 102, 23)
    Set ctl = Make("Label", "lblStatus", "", 12, y + 30, area, 32)
    ctl.ForeColor = RGB(47, 69, 96): ctl.WordWrap = True
    Set ctl = Make("CommandButton", "cmdCancel", "", -36, 0, 8, 8)
    ctl.TabStop = False: ctl.Cancel = True
    If Not built Then
        Set tools = New F79_ToolEvent: tools.Bind Me
        built = True
    End If
    CreateButtons
    needsFit = True
    If Me.Visible Then FitViewport
    ApplyFilter CStr(Me.Controls("txtSearch").Text), True
End Sub

' Before Show, Forms reports its default page size even after MultiPage.Move.
' Re-measure once when the real viewport exists. No controls are recreated here.
Private Sub UserForm_Activate()
    On Error GoTo failed
    If Not built Or Not needsFit Then Exit Sub
    FitViewport
    ApplyFilter CStr(Me.Controls("txtSearch").Text)
    Exit Sub
failed:
    Me.Controls("lblStatus").Caption = U("5E03 5C40 66F4 65B0 5931 8D25") & " " & Err.Description
End Sub

Private Sub FitViewport()
    Dim delta As Single, target As Single, key As Variant
    needsFit = False
    target = 11 + (st("ButtonHeight") + 5) * st("MaxVisibleRows")
    delta = target - tabs.Pages(tabs.value).InsideHeight
    If tabs.Height + delta > 465 Then delta = 465 - tabs.Height
    If Abs(delta) < 0.75 Then Exit Sub
    tabs.Height = tabs.Height + delta
    Me.Height = Me.Height + delta
    For Each key In Array("chkClose", "cmdRefresh", "cmdTemplate", "cmdOpen", "lblStatus")
        Me.Controls(key).Top = Me.Controls(key).Top + delta
    Next
End Sub

Private Sub ReleaseButtons()
    Dim h As F79_ButtonEvent
    If Not handlers Is Nothing Then
        For Each h In handlers
            h.Detach
        Next
    End If
    Set handlers = New Collection
End Sub

Private Sub UserForm_QueryClose(Cancel As Integer, CloseMode As Integer)
    built = False
    ReleaseButtons
    If Not tools Is Nothing Then tools.Detach
    Set tools = Nothing: Set tabs = Nothing: Set cat = Nothing: Set st = Nothing
End Sub

Private Sub CreateButtons()
    Dim g As Variant, m As Object, pg As MSForms.Page, btn As MSForms.CommandButton
    Dim h As F79_ButtonEvent
    ReleaseButtons
    tabs.Pages.Clear
    For Each g In cat("Order")
        Set pg = tabs.Pages.Add("Pg_" & g, cat("Groups")(g))
    Next
    For Each m In cat("Items")
        Set pg = tabs.Pages("Pg_" & m("Group"))
        Set btn = pg.Controls.Add("Forms.CommandButton.1", "Btn_" & m("Group") & "_" & (pg.Controls.Count + 1), False)
        btn.Caption = m("Caption"): btn.Tag = m("ID")
        btn.ControlTipText = m("Tip")
        btn.Font.Name = "Microsoft YaHei UI": btn.Font.Size = 9
        btn.BackColor = m("BackColor"): btn.WordWrap = True
        If st("DisableIncompatible") Then
            If Left$(CheckMacroEligibility(m("DocTypes")), 5) = "DENY|" Then
                btn.Enabled = False
                btn.ControlTipText = btn.ControlTipText & " (" & U("5F53 524D 6587 6863 4E0D 9002 7528") & ")"
            End If
        End If
        Set h = New F79_ButtonEvent: h.Bind Me, btn, m: handlers.Add h
    Next
End Sub

Private Function LayoutPage(ByVal pg As MSForms.Page, ByVal keyword As String) As Long
    Dim btn As MSForms.CommandButton, m As Object, n As Long, showIt As Boolean
    Dim cols As Long, bh As Single, bw As Single, span As Single, required As Single
    Dim pos As Long, offset As Single, rowSize As Long, x As Single, y As Single
    Dim groupId As String, label As String
    For Each btn In pg.Controls
        Set m = cat("IDs")(btn.Tag)
        showIt = (InStr(1, m("Caption") & vbTab & m("Tip") & vbTab & m("ID"), keyword, vbTextCompare) > 0)
        If btn.Visible <> showIt Then btn.Visible = showIt
        If showIt Then n = n + 1
    Next
    groupId = Mid$(pg.Name, 4): label = cat("Groups")(groupId)
    If keyword <> "" Then label = label & " (" & n & ")"
    If pg.Caption <> label Then pg.Caption = label
    cols = st("Columns"): bh = st("ButtonHeight")
    required = 10 + ((n + cols - 1) \ cols) * (bh + 5)
    pg.ScrollTop = 0
    If required > pg.InsideHeight Then
        If pg.ScrollBars <> fmScrollBarsVertical Then pg.ScrollBars = fmScrollBarsVertical
        pg.ScrollHeight = required
    Else
        If pg.ScrollBars <> fmScrollBarsNone Then pg.ScrollBars = fmScrollBarsNone
        pg.ScrollHeight = 0
    End If
    ' Measure after the scrollbar has taken its space. Centre short final rows too.
    span = pg.InsideWidth
    bw = Int((span - 8 - (cols - 1) * 6) / cols)
    If bw > st("ButtonWidth") Then bw = st("ButtonWidth")
    If bw < 1 Then Err.Raise 5, , U("9875 7B7E 53EF 7528 5BBD 5EA6 4E0D 8DB3")
    For Each btn In pg.Controls
        If btn.Visible Then
            If pos Mod cols = 0 Then
                rowSize = n - pos
                If rowSize > cols Then rowSize = cols
                offset = (span - rowSize * bw - (rowSize - 1) * 6) / 2
            End If
            x = offset + (pos Mod cols) * (bw + 6)
            y = 7 + (pos \ cols) * (bh + 5)
            If btn.Left <> x Or btn.Top <> y Or btn.Width <> bw Or btn.Height <> bh Then btn.Move x, y, bw, bh
            pos = pos + 1
        End If
    Next
    LayoutPage = n
End Function

Public Sub ApplyFilter(ByVal keyword As String, Optional ByVal opening As Boolean = False)
    If Not built Then Exit Sub
    Dim pg As MSForms.Page, n As Long, first As Long, pick As Long, current As Long
    Dim wanted As String, keepCurrent As Boolean
    keyword = Trim$(keyword)
    current = tabs.value: first = -1: pick = -1: matchCount = 0
    If opening And keyword = "" And st("AutoSelectGroupByDoc") Then wanted = PreferredGroup()
    For Each pg In tabs.Pages
        n = LayoutPage(pg, keyword)
        matchCount = matchCount + n
        If n > 0 Then
            If first < 0 Then first = pg.Index
            If pg.Index = current Then keepCurrent = True
            If pg.Name = "Pg_" & wanted Then pick = pg.Index
        End If
    Next
    If pick < 0 Then
        If Not opening And keepCurrent Then pick = current Else pick = first
    End If
    If pick >= 0 And pick <> current Then tabs.value = pick
    UpdateStatus
End Sub

Public Sub UpdateStatus()
    If Not built Then Exit Sub
    Dim status As String
    Me.Controls("lblCount").Caption = matchCount & " / " & cat("Items").Count
    status = SCRIPT_VERSION & "   " & U("5DF2 52A0 8F7D") & " " & cat("Items").Count & "   " & U("53EF 89C1") & " " & matchCount
    If cat("Warnings") Then status = status & "   " & U("8B66 544A") & " " & cat("Warnings")
    If gBusy Then status = U("6B63 5728 6267 884C") & "...   " & status
    Me.Controls("lblStatus").Caption = status & vbCrLf & cat("Origin")
    Me.Controls("lblStatus").ControlTipText = cat("Origin") & cat("Log")
End Sub

' Snapshot holds references across all edits; counts alone cannot detect replacement.
Private Function AuditLayout(ByVal original As Collection, ByVal pageSizes As String) As String
    Dim pg As MSForms.Page, btn As MSForms.CommandButton, prior As Object, other As Object
    Dim numbers As String, captions As String, sizes As String, firstTitle As String, dims As String
    Dim n As Long, i As Long, total As Long, disabled As Long, seen As Collection
    Dim need As Single, scroll As Boolean, expected As Boolean, gap As Single, rightGap As Single
    Dim firstX As Single, cols As Long, errorX As Single, maxError As Single, rightEdge As Single
    Dim grey As String, actual As Boolean
    gap = 10000: cols = st("Columns")
    For Each pg In tabs.Pages
        sizes = sizes & "," & pg.Controls.Count
        captions = captions & "," & pg.Caption
        n = 0: Set seen = New Collection
        For Each btn In pg.Controls
            i = i + 1
            Set prior = original(i)
            If Not prior Is btn Then Err.Raise 5, , "Control changed: " & btn.Name
            If Not btn.Enabled Then
                disabled = disabled + 1: grey = grey & "," & btn.Tag
                If InStr(btn.ControlTipText, U("5F53 524D 6587 6863 4E0D 9002 7528")) = 0 Then Err.Raise 5, , "Missing hint"
            End If
            If btn.Visible Then
                If pg.Index = 0 And n = 0 Then firstTitle = btn.Caption
                rightGap = pg.InsideWidth - btn.Left - btn.Width
                If rightGap < gap Then gap = rightGap
                If btn.Left < gap Then gap = btn.Left
                If btn.Width <= 0 Or btn.Top < 0 Or btn.Width > pg.InsideWidth - 7.9 Or gap < 3.9 Then Err.Raise 5, , "Bounds: " & btn.Name & " " & gap
                For Each other In seen
                    If btn.Left < other.Left + other.Width And other.Left < btn.Left + btn.Width And btn.Top < other.Top + other.Height And other.Top < btn.Top + btn.Height Then Err.Raise 5, , "Overlap: " & btn.Name
                Next
                If (n Mod cols) = 0 Then firstX = btn.Left
                seen.Add btn
                n = n + 1: total = total + 1
                If n Mod cols = 0 Then
                    errorX = Abs(firstX - rightGap)
                    If errorX > maxError Then maxError = errorX
                End If
                rightEdge = rightGap
            End If
        Next
        If n Mod cols <> 0 Then
            errorX = Abs(firstX - rightEdge)
            If errorX > maxError Then maxError = errorX
        End If
        numbers = numbers & "," & n
        need = 10 + ((n + cols - 1) \ cols) * (st("ButtonHeight") + 5)
        expected = (need > pg.InsideHeight)
        actual = (pg.ScrollBars = fmScrollBarsVertical And pg.ScrollHeight > pg.InsideHeight)
        If expected <> actual Or (Not expected And pg.ScrollBars <> fmScrollBarsNone) Then Err.Raise 5, , "Scroll: " & pg.Name
        If actual Then
            If Abs(pg.ScrollHeight - need) > 0.8 Then Err.Raise 5, , "ScrollHeight: " & pg.Name
            scroll = True: dims = dims & pg.Name & "=" & pg.ScrollHeight & ">" & pg.InsideHeight & " "
        End If
    Next
    If maxError > 1 Then Err.Raise 5, , "Off centre: " & maxError
    If i <> original.Count Or sizes <> pageSizes Or total <> matchCount Then Err.Raise 5, , "Count mismatch"
    If total = 0 Then gap = 0
    AuditLayout = "|Visible=" & total & "|First=" & firstTitle & "|Counts=" & Mid$(numbers, 2) & "|Scroll=" & scroll & "|Heights=" & dims & "|Tabs=" & Mid$(captions, 2) & _
        "|Controls=" & Mid$(sizes, 2) & "|Active=" & Mid$(tabs.Pages(tabs.value).Name, 4) & "|Disabled=" & disabled & "|GreyIDs=" & Mid$(grey, 2) & _
        "|MinGap=" & gap & "|CenterError=" & maxError & "|Overlap=0|Overflow=0"
End Function

Private Function GuardProbe() As String
    Dim h As F79_ButtonEvent, saved As String, blocked As Boolean, shown As Boolean
    GuardProbe = "Skipped"
    If handlers.Count = 0 Or gBusy Then Exit Function
    Set h = handlers(1)
    saved = Me.Controls("lblStatus").Caption
    If Not h.BeginModelessRun() Then Err.Raise 5, , "Guard start"
    On Error GoTo cleanup
    shown = (InStr(Me.Controls("lblStatus").Caption, U("6B63 5728 6267 884C") & "...") > 0)
    blocked = Not h.BeginModelessRun()
cleanup:
    h.EndModelessRun
    On Error GoTo 0
    If Not shown Or Not blocked Or gBusy Or saved <> Me.Controls("lblStatus").Caption Then Err.Raise 5, , "Guard cleanup"
    GuardProbe = "BlockedAndReset"
End Function

Public Function Snapshot(ByVal keyword As String) As String
    Dim original As New Collection, pg As MSForms.Page, btn As Object, search As MSForms.TextBox
    Dim sizes As String, state As String, cleared As String, startGroup As String
    Dim interim As String, initialTabs As String, results As String
    Set search = Me.Controls("txtSearch")
    For Each pg In tabs.Pages
        sizes = sizes & "," & pg.Controls.Count
        initialTabs = initialTabs & "," & pg.Caption
        For Each btn In pg.Controls
            original.Add btn
        Next
    Next
    startGroup = Mid$(tabs.Pages(tabs.value).Name, 4)
    interim = AuditLayout(original, sizes)
    search.Text = keyword
    state = AuditLayout(original, sizes)
    search.Text = "F79_search_no_match__"
    interim = AuditLayout(original, sizes)
    search.Text = U("6807 8BB0")
    interim = AuditLayout(original, sizes)
    search.Text = ""
    cleared = AuditLayout(original, sizes)
    If InStr(cleared, "|Tabs=" & Mid$(initialTabs, 2) & "|") = 0 Or matchCount <> original.Count Then Err.Raise 5, , "Clear mismatch"
    search.Text = keyword
    interim = AuditLayout(original, sizes)
    results = "OK|Pages=" & tabs.Pages.Count & "|Total=" & original.Count & state & "|Start=" & startGroup
    results = results & "|Reused=True|Checks=6|ClearTabs=" & Mid$(initialTabs, 2) & "|ClearVisible=" & original.Count
    results = results & "|ClearCounts=" & Mid$(sizes, 2) & "|ClearScroll=" & CStr(InStr(cleared, "|Scroll=True|") > 0)
    results = results & "|Guard=" & GuardProbe()
    results = results & "|Warnings=" & cat("Warnings") & "|TipLog=" & CStr(InStr(Me.Controls("lblStatus").ControlTipText, cat("Log")) > 0)
    Set original = Nothing
    ' Explicit refresh is separate from the six same-instance layout checks.
    Build requested
    If InStr(state, "|Visible=" & matchCount & "|") = 0 Then Err.Raise 5, , "Filter/refresh mismatch"
    Snapshot = results & "|Refresh=True"
End Function

Public Sub ToolAction(ByVal action As String)
    On Error GoTo failed
    Dim path As String, dirPath As String, answer As String
    If gBusy Then Exit Sub
    dirPath = cat("Base")
    Select Case action
        Case "open"
            If Not FS().FolderExists(dirPath) Then Err.Raise 5, , U("914D 7F6E 76EE 5F55 4E0D 5B58 5728")
            Shell "explorer.exe """ & dirPath & """", vbNormalFocus
        Case "template"
            If cat("Self") = "" Then Err.Raise 5, , U("65E0 6CD5 5B9A 4F4D 5DE5 7A0B 76EE 5F55")
            path = FS().BuildPath(FS().GetParentFolderName(cat("Self")), "F79_MacroMenu.ini")
            If FS().FileExists(path) Then
                If MsgBox(U("914D 7F6E 5DF2 5B58 5728 FF0C 662F 5426 8986 76D6 FF1F") & vbCrLf & path, vbYesNo + vbQuestion + vbDefaultButton2, "F79") <> vbYes Then Exit Sub
            End If
            answer = ExportTemplateConfigSilent(path)
            If Left$(answer, 3) = "OK|" Then
                MsgBox U("5DF2 751F 6210 6A21 677F FF0C 8BF7 5237 65B0 83DC 5355") & vbCrLf & path, vbInformation, "F79"
            Else
                MsgBox answer, vbExclamation, "F79"
            End If
        Case "refresh"
            ' Keep the live event source and search box while replacing the pages.
            Build requested
    End Select
    Exit Sub
failed:
    MsgBox U("64CD 4F5C 5931 8D25") & " " & Err.Description, vbExclamation, "F79"
End Sub
