Attribute VB_Name = "F79_MenuModel"
' Inspired by kantoku-code/CATIA_V5_SimpleMacroMenu (Copyright (c) 2020 kantoku, MIT License)
Option Explicit
Public Const SCRIPT_VERSION As String = "v0.1"
Public gBusy As Boolean
Private Const PROJECT_NAME As String = "F79_MacroMenu"
Private Const INI_NAME As String = "F79_MacroMenu.ini"

Public Function U(ByVal hexWords As String) As String
    Dim part As Variant
    For Each part In Split(hexWords, " ")
        If Len(part) Then U = U & ChrW(CLng("&H" & part))
    Next
End Function

Public Function ProbeVersion() As String
    ProbeVersion = SCRIPT_VERSION
End Function

Public Sub CATMain()
    On Error GoTo failed
    Dim win As F79_MenuView
    If gBusy Then Exit Sub
    Set win = PrepareMenu("")
    If win.IsModal Then
        win.Show vbModal
    Else
        win.Show vbModeless
    End If
    Exit Sub
failed:
    MsgBox U("65E0 6CD5 6253 5F00 83DC 5355") & " " & Err.Description, vbExclamation, "F79"
End Sub

Private Function PrepareMenu(ByVal configPath As String) As F79_MenuView
    On Error GoTo failed
    Dim win As F79_MenuView, reason As String, code As Long
    CloseMenuInstances
    Set win = New F79_MenuView
    win.Build configPath
    Set PrepareMenu = win
    Exit Function
failed:
    code = Err.Number: reason = Err.Description
    On Error Resume Next
    If Not win Is Nothing Then Unload win
    On Error GoTo 0
    Err.Raise code, "PrepareMenu", reason
End Function

' Unload in reverse order because QueryClose removes its own entry.
Private Sub CloseMenuInstances()
    Dim i As Long, uf As Object
    For i = UserForms.Count - 1 To 0 Step -1
        Set uf = UserForms(i)
        If TypeName(uf) = "F79_MenuView" Then Unload uf
    Next
End Sub

Public Function PreferredGroup() As String
    On Error GoTo noDoc
    PreferredGroup = "51"
    If CATIA.Documents.Count = 0 Then Exit Function
    Select Case TypeName(CATIA.ActiveDocument)
        Case "PartDocument": PreferredGroup = "1"
        Case "ProductDocument": PreferredGroup = "11"
        Case "DrawingDocument": PreferredGroup = "21"
        Case Else: PreferredGroup = ""
    End Select
noDoc:
End Function

Private Function Dict() As Object
    Set Dict = CreateObject("Scripting.Dictionary")
    Dict.CompareMode = vbTextCompare
End Function

Public Function FS() As Object
    Set FS = CreateObject("Scripting.FileSystemObject")
End Function

Private Function Field(ByVal d As Object, ByVal key As String, Optional ByVal fallback As String = "") As String
    Field = fallback
    If d.Exists(key) Then
        If Len(d(key)) Then Field = CStr(d(key))
    End If
End Function

Private Sub Warn(ByVal cat As Object, ByVal reason As String)
    cat("Warnings") = cat("Warnings") + 1
    cat("Log") = cat("Log") & vbLf & "WARN|" & reason
End Sub

Private Function NumberIn(ByVal value As String, ByVal fallback As Long, ByVal lo As Long, ByVal hi As Long) As Long
    On Error GoTo invalid
    NumberIn = fallback
    If Not IsNumeric(value) Then Exit Function
    Dim n As Long
    n = CLng(value)
    If n >= lo And n <= hi Then NumberIn = n
invalid:
End Function

Private Function SettingDefaults() As Object
    Dim d As Object
    Set d = Dict()
    d("ShowMode") = "Modeless": d("CloseOnRun") = True: d("IncludeInternalVBA") = True
    d("AutoSelectGroupByDoc") = True: d("DisableIncompatible") = False
    d("Columns") = 1: d("ButtonWidth") = 190: d("ButtonHeight") = 24
    d("MaxVisibleRows") = 10: d("ScanDepth") = 1
    Set SettingDefaults = d
End Function

Private Sub ParseSetting(ByVal cat As Object, ByVal key As String, ByVal value As String)
    Dim st As Object, lo As Long, hi As Long, n As Long
    Set st = cat("Settings")
    Select Case LCase$(key)
        Case "showmode"
            Select Case LCase$(value)
                Case "modal": st(key) = "Modal"
                Case "modeless": st(key) = "Modeless"
                Case Else: GoTo invalid
            End Select
            Exit Sub
        Case "closeonrun", "includeinternalvba", "autoselectgroupbydoc", "disableincompatible"
            Select Case LCase$(value)
                Case "true", "yes", "on", "1": st(key) = True
                Case "false", "no", "off", "0": st(key) = False
                Case Else: GoTo invalid
            End Select
            Exit Sub
        Case "columns": lo = 1: hi = 2
        Case "buttonwidth": lo = 60: hi = 420
        Case "buttonheight": lo = 16: hi = 72
        Case "maxvisiblerows": lo = 1: hi = 30
        Case "scandepth": lo = 0: hi = 3
        Case Else
            st(key) = value
            Exit Sub
    End Select
    If value = "" Or value Like "*[!0-9]*" Then GoTo invalid
    n = NumberIn(value, -1, lo, hi)
    If n < 0 Then GoTo invalid
    st(key) = n
    Exit Sub
invalid:
    st(key) = SettingDefaults().Item(key)
    Warn cat, U("8BBE 7F6E 503C 65E0 6548") & " " & key & "=" & value & " " & U("5DF2 6062 590D 9ED8 8BA4 503C") & " " & CStr(st(key))
End Sub

Private Function Absolute(ByVal base As String, ByVal raw As String) As String
    Dim f As Object
    Set f = FS()
    raw = Replace(Trim$(raw), "/", "\")
    If Len(raw) = 0 Then Exit Function
    If Left$(raw, 2) <> "\\" And Mid$(raw, 2, 1) <> ":" Then raw = f.BuildPath(base, raw)
    Absolute = f.GetAbsolutePathName(raw)
End Function

Private Function ProjectPath(ByVal p As Object) As String
    On Error Resume Next
    ProjectPath = p.DisplayName
    If LCase$(Right$(ProjectPath, 7)) <> ".catvba" Then ProjectPath = p.Storage.Parent.Name
    If LCase$(Right$(ProjectPath, 7)) <> ".catvba" Then ProjectPath = p.Storage.Name
    If LCase$(Right$(ProjectPath, 7)) <> ".catvba" Then ProjectPath = ""
End Function

Private Function FindProject() As Object
    On Error Resume Next
    Dim ap As Object, p As Object, match As Object
    Set ap = CreateObject("MSAPC.Apc.7.1")
    If ap Is Nothing Then Exit Function
    Set p = ap.ExecutingProject
    If Not p Is Nothing Then
        If StrComp(p.Name, PROJECT_NAME, vbTextCompare) = 0 Or LCase$(FS().GetFileName(ProjectPath(p))) = "f79_macromenu.catvba" Then
            Set FindProject = p
            Exit Function
        End If
    End If
    For Each p In ap.Projects
        If StrComp(p.Name, PROJECT_NAME, vbTextCompare) = 0 Or LCase$(FS().GetFileName(ProjectPath(p))) = "f79_macromenu.catvba" Then
            If Not match Is Nothing Then Exit Function
            Set match = p
        End If
    Next
    Set FindProject = match
End Function

' Reject overlong sequences, surrogates, truncation and values beyond U+10FFFF.
Private Function ValidUTF8(ByRef b As Variant) As Boolean
    Dim i As Long, last As Long, n As Long, v As Long, lo As Long, hi As Long
    last = UBound(b)
    Do While i <= last
        v = b(i): i = i + 1: lo = 128: hi = 191
        Select Case v
            Case 0 To 127: n = 0
            Case 194 To 223: n = 1
            Case 224 To 239
                n = 2
                If v = 224 Then lo = 160
                If v = 237 Then hi = 159
            Case 240 To 244
                n = 3
                If v = 240 Then lo = 144
                If v = 244 Then hi = 143
            Case Else: Exit Function
        End Select
        If i + n - 1 > last Then Exit Function
        Do While n > 0
            If b(i) < lo Or b(i) > hi Then Exit Function
            i = i + 1: n = n - 1: lo = 128: hi = 191
        Loop
    Loop
    ValidUTF8 = True
End Function

' A binary read bounds header I/O as well as the UTF-8 validation work.
Private Function FileBytes(ByVal path As String, ByVal header As Boolean) As Variant
    On Error GoTo failed
    Dim fd As Integer, opened As Boolean, size As Long, take As Long, b() As Byte
    Dim i As Long, lastLF As Long, lines As Long, lead As Long, needed As Long
    Dim code As Long, reason As String
    If Not FS().FileExists(path) Then Err.Raise 53
    fd = FreeFile
    Open path For Binary Access Read Shared As #fd
    opened = True
    size = LOF(fd): take = size
    If header And take > 65536 Then take = 65536
    If take > 0 Then
        ReDim b(0 To take - 1)
        Get #fd, , b
    End If
    Close #fd
    opened = False
    If take = 0 Then Exit Function
    If header Then
        For i = 0 To take - 1
            If b(i) = 10 Then
                lines = lines + 1: lastLF = i + 1
                If lines = 40 Then Exit For
            End If
        Next
        If lines = 40 Or (size > take And lastLF > 0) Then
            take = lastLF
        ElseIf size > take Then
            ' One very long line. Keep complete characters, including complete trailing UTF-8.
            lead = take - 1
            Do While lead >= 0
                If b(lead) < 128 Or b(lead) > 191 Then Exit Do
                lead = lead - 1
            Loop
            If lead >= 0 Then
                Select Case b(lead)
                    Case 194 To 223: needed = 2
                    Case 224 To 239: needed = 3
                    Case 240 To 244: needed = 4
                End Select
                If needed > take - lead Then take = lead
            End If
        End If
        If take = 0 Then Exit Function
        If take <= UBound(b) Then ReDim Preserve b(0 To take - 1)
    End If
    FileBytes = b
    Exit Function
failed:
    code = Err.Number: reason = Err.Description
    On Error Resume Next
    If opened Then Close #fd
    On Error GoTo 0
    Err.Raise code, "FileBytes", reason
End Function

Private Function TryDecode(ByRef buf As Variant, ByVal charset As String, ByRef result As String) As Boolean
    On Error GoTo cleanup
    Dim st As Object
    Set st = CreateObject("ADODB.Stream")
    st.Type = 1: st.Open: st.Write buf
    st.Position = 0: st.Type = 2: st.Charset = charset
    result = st.ReadText(-1)
    TryDecode = True
cleanup:
    On Error Resume Next
    If Not st Is Nothing Then st.Close
End Function

Private Function ReadText(ByVal path As String, ByRef encoding As String, Optional ByVal header As Boolean = False) As String
    Dim buf As Variant, bom As Boolean, result As String
    encoding = "UTF-8"
    buf = FileBytes(path, header)
    If IsEmpty(buf) Then Exit Function
    If UBound(buf) >= 2 Then bom = (buf(0) = 239 And buf(1) = 187 And buf(2) = 191)
    If bom Then encoding = "UTF-8-BOM"
    If bom Or ValidUTF8(buf) Then
        If TryDecode(buf, "utf-8", result) Then GoTo decoded
    End If
    encoding = "GBK"
    If TryDecode(buf, "gbk", result) Then GoTo decoded
    If TryDecode(buf, "gb2312", result) Then GoTo decoded
    encoding = "ANSI": result = StrConv(buf, vbUnicode)
decoded:
    If Left$(result, 1) = ChrW(&HFEFF) Then result = Mid$(result, 2)
    ReadText = result
End Function

Private Sub WriteUTF8(ByVal path As String, ByVal body As String)
    On Error GoTo failed
    Dim st As Object, dest As Object, code As Long, reason As String
    Set st = CreateObject("ADODB.Stream")
    Set dest = CreateObject("ADODB.Stream")
    st.Type = 2: st.Open: st.Charset = "utf-8": st.WriteText body
    st.Position = 0: st.Type = 1: st.Position = 3
    dest.Type = 1: dest.Open
    st.CopyTo dest
    dest.SaveToFile path, 2
cleanup:
    On Error Resume Next
    If Not dest Is Nothing Then dest.Close
    If Not st Is Nothing Then st.Close
    On Error GoTo 0
    If code <> 0 Then Err.Raise code, "WriteUTF8", reason
    Exit Sub
failed:
    code = Err.Number: reason = Err.Description
    Resume cleanup
End Sub

Private Function DecodeTag(ByVal s As String) As String
    Dim i As Long, h As String
    i = 1
    Do While i <= Len(s)
        If Mid$(s, i, 2) = "\u" And i + 5 <= Len(s) Then
            h = Mid$(s, i + 2, 4)
            If Not h Like "*[!0-9A-Fa-f]*" Then
                DecodeTag = DecodeTag & U(h): i = i + 6
                GoTo more
            End If
        End If
        DecodeTag = DecodeTag & Mid$(s, i, 1): i = i + 1
more:
    Loop
End Function

Private Function Tags(ByVal body As String) As Object
    Dim re As Object, m As Object, d As Object, ln As Variant, key As String
    Set d = Dict(): Set re = CreateObject("VBScript.RegExp")
    re.Global = True: re.IgnoreCase = True
    re.Pattern = "\{\s*(Gp|Ep|Caption|ControlTipText|DocTypes|BackColor|Order)\s*:\s*([^}]*)\}"
    For Each ln In Split(Replace(body, vbCr, ""), vbLf)
        If Left$(Trim$(ln), 1) = "'" Or LCase$(Left$(Trim$(ln), 4)) = "rem " Then
            For Each m In re.Execute(ln)
                key = LCase$(m.SubMatches(0))
                Select Case key
                    Case "gp": key = "Group"
                    Case "ep": key = "Entry"
                    Case "controltiptext": key = "Tip"
                End Select
                d(key) = DecodeTag(Trim$(m.SubMatches(1)))
            Next
        End If
    Next
    Set Tags = d
End Function

Private Function ButtonColor(ByVal raw As String) As Long
    On Error GoTo invalid
    ButtonColor = RGB(230, 239, 248)
    If Len(raw) = 7 And Left$(raw, 1) = "#" Then
        ButtonColor = RGB(CLng("&H" & Mid$(raw, 2, 2)), CLng("&H" & Mid$(raw, 4, 2)), CLng("&H" & Right$(raw, 2)))
    ElseIf IsNumeric(raw) Then
        ButtonColor = CLng(raw)
    End If
invalid:
End Function

Private Sub AddItem(ByVal cat As Object, ByVal item As Object, ByVal source As String)
    On Error GoTo bad
    Dim kind As String, ep As String, target As String, moduleName As String, id As String
    Dim key As String, group As String, old As Object, seq As Long, list As Collection
    id = Trim$(Field(item, "ID"))
    kind = UCase$(Field(item, "Type", FS().GetExtensionName(Field(item, "Path"))))
    moduleName = Field(item, "Module"): ep = Field(item, "Entry", "CATMain")
    target = Field(item, "Path")
    If kind = "CATVBA" Then
        If Len(moduleName) = 0 Then GoTo bad
        If target = "" Then target = cat("Self")
    ElseIf kind = "CATSCRIPT" Or kind = "CATVBS" Then
        moduleName = ""
    Else
        GoTo bad
    End If
    If Len(target) = 0 Or Len(id) = 0 Then GoTo bad
    target = Absolute(cat("Base"), target)
    key = target & "|" & moduleName & "|" & ep
    If cat("Keys").Exists(key) Then
        cat("Duplicates") = cat("Duplicates") + 1
        Exit Sub
    End If
    If cat("IDs").Exists(id) Then
        If source = "INI" Then GoTo bad
        Dim baseId As String, candidate As String, suffix As Long
        baseId = id: candidate = baseId: suffix = 1
        Do While cat("IDs").Exists(candidate)
            suffix = suffix + 1
            candidate = baseId & "_" & CStr(suffix)
        Loop
        id = candidate
    End If
    group = CStr(NumberIn(Field(item, "Group"), 51, 0, 999999))
    If Not cat("Groups").Exists(group) Then cat("Groups")(group) = U("5206 7EC4") & " " & group
    item("Source") = source: item("ID") = id: item("Type") = kind
    item("Path") = target: item("Module") = moduleName: item("Entry") = ep
    item("Group") = group: item("Caption") = Field(item, "Caption", id)
    item("Tip") = Field(item, "Tip", id): item("DocTypes") = Field(item, "DocTypes", "All")
    item("BackColor") = ButtonColor(Field(item, "BackColor"))
    item("Order") = NumberIn(Field(item, "Order"), 100, -1000000000, 1000000000)
    Set list = cat("Items")
    seq = 1
    For Each old In list
        If CLng(old("Group")) > CLng(group) Then Exit For
        If old("Group") = group Then
            If old("Order") > item("Order") Then Exit For
            If old("Order") = item("Order") And StrComp(old("ID"), id, vbTextCompare) > 0 Then Exit For
        End If
        seq = seq + 1
    Next
    If seq <= list.Count Then
        list.Add item, , seq
    Else
        list.Add item
    End If
    cat("Keys").Add key, True
    cat("IDs").Add id, item
    cat(source) = cat(source) + 1
    Exit Sub
bad:
    Warn cat, U("5B8F 5B9A 4E49 65E0 6548 6216 7F16 53F7 91CD 590D") & " " & id & " " & Err.Description
End Sub

Private Sub ParseINI(ByVal cat As Object, ByVal body As String)
    Dim ln As Variant, s As String, section As String, m As Object, n As Long
    Dim k As String, value As String, pos As Long, groupId As Long
    For Each ln In Split(Replace(body, vbCr, ""), vbLf)
        n = n + 1: s = Trim$(ln)
        If s = "" Or Left$(s, 1) = ";" Or Left$(s, 1) = "#" Then GoTo nextLine
        If Left$(s, 1) = "[" Then
            If Not m Is Nothing Then AddItem cat, m, "INI"
            Set m = Nothing: section = ""
            If Right$(s, 1) <> "]" Then GoTo malformed
            section = Trim$(Mid$(s, 2, Len(s) - 2))
            If LCase$(Left$(section, 6)) = "macro." Then
                Set m = Dict(): m("ID") = Mid$(section, 7)
            ElseIf LCase$(section) <> "settings" And LCase$(section) <> "groups" Then
                GoTo malformed
            End If
            GoTo nextLine
        End If
        pos = InStr(s, "=")
        If pos <= 1 Then GoTo malformed
        k = Trim$(Left$(s, pos - 1)): value = Trim$(Mid$(s, pos + 1))
        If Not m Is Nothing Then
            If LCase$(k) <> "id" Then m(k) = value
        ElseIf LCase$(section) = "settings" Then
            ParseSetting cat, k, value
        ElseIf LCase$(section) = "groups" Then
            groupId = NumberIn(k, -1, 0, 999999)
            If groupId < 0 Or value = "" Then GoTo malformed
            cat("Groups")(CStr(groupId)) = value
        Else
            GoTo malformed
        End If
        GoTo nextLine
malformed:
        Warn cat, U("914D 7F6E 884C 65E0 6548 FF0C 5DF2 8DF3 8FC7") & " " & n & " " & Left$(s, 80)
nextLine:
    Next
    If Not m Is Nothing Then AddItem cat, m, "INI"
End Sub

Private Function HasProc(ByVal cm As Object, ByVal ep As String) As Boolean
    On Error Resume Next
    HasProc = (cm.ProcBodyLine(ep, 0) > 0)
End Function

Private Sub InternalItems(ByVal cat As Object, ByVal project As Object)
    On Error GoTo failed
    Dim comp As Object, cm As Object, m As Object, ep As String
    For Each comp In project.ProjectItems.VBComponents
        If comp.Type = 1 Then
            Set cm = comp.CodeModule
            If cm.CountOfDeclarationLines > 0 Then
                Set m = Tags(cm.Lines(1, cm.CountOfDeclarationLines))
                If m.Exists("Group") Then
                    ep = Field(m, "Entry", "CATMain")
                    If Not HasProc(cm, ep) Then ep = "CATMain"
                    If HasProc(cm, ep) Then
                        m("ID") = comp.Name: m("Entry") = ep
                        m("Type") = "CATVBA": m("Module") = comp.Name
                        AddItem cat, m, "VBA"
                    Else
                        Warn cat, U("627E 4E0D 5230 6A21 5757 5165 53E3") & " " & comp.Name
                    End If
                End If
            End If
        End If
    Next
    Exit Sub
failed:
    Warn cat, U("5185 90E8 6A21 5757 626B 63CF 5931 8D25") & " " & Err.Description
End Sub

Private Sub ScanFile(ByVal cat As Object, ByVal file As Object)
    On Error GoTo failed
    Dim m As Object, ext As String, enc As String, stem As String
    Dim header As String, ep As String, parent As String, re As Object, hits As Object
    If StrComp(file.Path, cat("Self"), vbTextCompare) = 0 Or LCase$(file.Name) = "f79_macromenu.catvba" Then Exit Sub
    ext = LCase$(FS().GetExtensionName(file.Name))
    stem = FS().GetBaseName(file.Name)
    Select Case ext
        Case "catscript", "catvbs"
            header = ReadText(file.Path, enc, True)
            Set m = Tags(header)
            ep = Field(m, "Entry", "CATMain")
            If Not ScriptEntry(file.Path, ep) Then
                Warn cat, U("8DF3 8FC7 811A 672C FF0C 627E 4E0D 5230 516C 6709 5165 53E3") & " " & ep & " " & file.Path
                Exit Sub
            End If
        Case "catvba"
            Set m = Dict(): m("Module") = stem
        Case Else: Exit Sub
    End Select
    Set re = CreateObject("VBScript.RegExp")
    re.IgnoreCase = True: re.MultiLine = True
    If Field(m, "Caption") = "" Then
        parent = file.ParentFolder.Name
        re.Pattern = "^F[0-9]+_.+$"
        If re.Test(parent) Then m("Caption") = parent
    End If
    If Field(m, "Tip") = "" And Len(header) > 0 Then
        re.Pattern = "^[ \t]*(?:(?:Public|Private)[ \t]+)?Const[ \t]+SCRIPT_VERSION[ \t]*=[ \t]*""(v[^""\r\n]+)"""
        Set hits = re.Execute(header)
        If hits.Count > 0 Then m("Tip") = stem & " " & hits(0).SubMatches(0)
    End If
    m("ID") = stem: m("Caption") = Field(m, "Caption", stem)
    m("Path") = file.Path: m("Type") = ext
    AddItem cat, m, "SCAN"
    Exit Sub
failed:
    Warn cat, U("811A 672C 8BFB 53D6 5931 8D25") & " " & file.Name & " " & Err.Description
End Sub

Private Sub ScanFolder(ByVal cat As Object, ByVal path As String, ByVal depth As Long)
    On Error GoTo failed
    Dim folder As Object, child As Object, file As Object
    Set folder = FS().GetFolder(path)
    Select Case LCase$(folder.Name)
        Case "vba_src", U("9A8C 6536 8BB0 5F55"), U("6D4B 8BD5 6837 4EF6"): Exit Sub
    End Select
    If (folder.Attributes And (2 Or 1024)) <> 0 Then Exit Sub
    For Each file In folder.Files
        If (file.Attributes And 2) = 0 Then ScanFile cat, file
    Next
    If depth > 0 Then
        For Each child In folder.SubFolders
            ScanFolder cat, child.Path, depth - 1
        Next
    End If
    Exit Sub
failed:
    Warn cat, U("76EE 5F55 65E0 6CD5 8BBF 95EE") & " " & path & " " & Err.Description
End Sub

Private Function GroupOrder(ByVal groups As Object) As Variant
    Dim a As Variant, i As Long, j As Long, tmp As Variant
    a = groups.Keys
    For i = 1 To UBound(a)
        tmp = a(i): j = i
        Do While j > 0
            If CLng(a(j - 1)) <= CLng(tmp) Then Exit Do
            a(j) = a(j - 1): j = j - 1
        Loop
        a(j) = tmp
    Next
    GroupOrder = a
End Function

Public Function Catalog(ByVal configPath As String, ByVal scanDir As String, ByVal includeVBA As Boolean) As Object
    Dim cat As Object, st As Object, groups As Object, p As Object, f As Object, list As New Collection
    Dim enc As String, body As String, raw As Variant, own As String, base As String
    Set f = FS(): Set cat = Dict(): Set st = SettingDefaults(): Set groups = Dict()
    cat.Add "IDs", Dict(): cat.Add "Keys", Dict(): cat.Add "Groups", groups
    cat.Add "Items", list: cat.Add "Settings", st
    cat("INI") = 0: cat("SCAN") = 0: cat("VBA") = 0: cat("Duplicates") = 0
    cat("Warnings") = 0: cat("Log") = ""
    groups("1") = U("96F6 4EF6 4E0E 51E0 4F55"): groups("11") = U("88C5 914D 4F53")
    groups("21") = U("5DE5 7A0B 56FE"): groups("51") = U("901A 7528 5DE5 5177")
    Set p = FindProject()
    If Not p Is Nothing Then own = ProjectPath(p)
    cat("Self") = own
    If own = "" Then Warn cat, U("65E0 6CD5 5B9A 4F4D 5F53 524D 5DE5 7A0B FF0C 5DF2 8DF3 8FC7 5185 90E8 626B 63CF")
    If configPath = "" Then configPath = Environ$("F79_MENU_CONFIG")
    If configPath = "" And own <> "" Then configPath = f.BuildPath(f.GetParentFolderName(own), INI_NAME)
    If configPath <> "" Then configPath = f.GetAbsolutePathName(configPath)
    base = f.GetParentFolderName(configPath)
    cat("Base") = base: cat("Config") = configPath
    If f.FileExists(configPath) Then
        body = ReadText(configPath, enc)
        ParseINI cat, body
        cat("Origin") = configPath
    Else
        enc = "NONE": cat("Origin") = U("65E0 914D 7F6E FF0C 81EA 52A8 53D1 73B0")
        If base <> "" Then st("AutoScanDir") = "..\"
    End If
    cat("Encoding") = enc
    st("Title") = Field(st, "Title", U("5B8F 542F 52A8 83DC 5355"))
    st("Modal") = (st("ShowMode") = "Modal")
    If scanDir = "" Then scanDir = Field(st, "AutoScanDir")
    For Each raw In Split(scanDir, ";")
        If Trim$(raw) <> "" Then ScanFolder cat, Absolute(base, CStr(raw)), st("ScanDepth")
    Next
    If includeVBA And st("IncludeInternalVBA") And own <> "" Then InternalItems cat, p
    cat("Order") = GroupOrder(groups)
    Set Catalog = cat
End Function

Public Function LoadMenuCatalogSilent(ByVal configPath As String, ByVal scanDir As String, ByVal includeInternalVba As Boolean) As String
    On Error GoTo failed
    Dim cat As Object, m As Object, g As Variant, s As String
    Set cat = Catalog(configPath, scanDir, includeInternalVba)
    s = "OK|Encoding=" & cat("Encoding") & "|Count=" & cat("Items").Count & "|INI=" & cat("INI") & "|SCAN=" & cat("SCAN") & "|VBA=" & cat("VBA")
    s = s & "|Dup=" & cat("Duplicates") & "|Warnings=" & cat("Warnings") & "|Config=" & cat("Config") & "|Origin=" & cat("Origin")
    Dim k As Variant
    s = s & vbLf & "SETTINGS"
    For Each k In SettingDefaults().Keys
        s = s & "|" & k & "=" & CStr(cat("Settings")(k))
    Next
    For Each g In cat("Order")
        s = s & vbLf & "GROUP|" & g & "|" & cat("Groups")(g)
    Next
    For Each m In cat("Items")
        s = s & vbLf & "ITEM|" & m("ID") & "|" & m("Source") & "|" & m("Group") & "|" & m("Caption") & "|" & m("Tip") & "|" & m("Type") & "|" & m("Path") & "|" & m("Module") & "|" & m("Entry") & "|" & m("DocTypes") & "|" & m("BackColor") & "|" & m("Order")
    Next
    LoadMenuCatalogSilent = s & cat("Log")
    Exit Function
failed:
    LoadMenuCatalogSilent = "ERR|" & U("52A0 8F7D 83DC 5355 5931 8D25") & " " & Err.Description
End Function

Private Function DocKind(ByVal kind As String) As String
    Select Case LCase$(Trim$(kind))
        Case "catpart", "part", "partdocument": DocKind = "partdocument"
        Case "catproduct", "product", "productdocument": DocKind = "productdocument"
        Case "catdrawing", "drawing", "drawingdocument": DocKind = "drawingdocument"
        Case Else: DocKind = LCase$(Trim$(kind))
    End Select
End Function

Public Function CheckMacroEligibility(ByVal docTypesSpec As String) As String
    On Error GoTo noDoc
    Dim doc As Object, token As Variant, current As String
    docTypesSpec = Trim$(docTypesSpec)
    If docTypesSpec = "" Or LCase$(docTypesSpec) = "all" Then CheckMacroEligibility = "OK|All": Exit Function
    If CATIA.Documents.Count < 1 Then GoTo noDoc
    Set doc = CATIA.ActiveDocument
    If doc Is Nothing Then GoTo noDoc
    current = TypeName(doc)
    For Each token In Split(docTypesSpec, ",")
        If DocKind(CStr(token)) = DocKind(current) Then CheckMacroEligibility = "OK|" & current: Exit Function
    Next
    CheckMacroEligibility = "DENY|" & U("5F53 524D 6587 6863 7C7B 578B 4E0D 5339 914D") & " " & current & " / " & U("9700 8981") & " " & docTypesSpec
    Exit Function
noDoc:
    CheckMacroEligibility = "DENY|" & U("5F53 524D 6CA1 6709 6D3B 52A8 6587 6863 FF0C 8BF7 5148 6253 5F00") & " " & docTypesSpec
End Function

Public Function CheckMacroEligibilitySilent(ByVal docTypesSpec As String) As String
    CheckMacroEligibilitySilent = CheckMacroEligibility(docTypesSpec)
End Function

' Check the declaration before calling CATIA: a missing VBScript procedure can prompt the host.
Private Function ScriptEntry(ByVal path As String, ByVal ep As String) As Boolean
    Dim re As Object, body As String, enc As String, m As Object, buf As Variant
    Set re = CreateObject("VBScript.RegExp")
    re.IgnoreCase = True: re.MultiLine = True: re.Global = True
    re.Pattern = "^[ \t]*(?:Public[ \t]+)?(?:Default[ \t]+)?(?:Function|Sub)[ \t]+([^(\s:]+)"
    If ep Like "*[! -~]*" Then
        body = ReadText(path, enc)
    Else
        ' Native single-byte conversion preserves ASCII declarations in GBK and UTF-8.
        buf = FileBytes(path, False)
        If IsEmpty(buf) Then Exit Function
        body = StrConv(buf, vbUnicode, 1033)
        If UBound(buf) >= 2 Then
            If buf(0) = 239 And buf(1) = 187 And buf(2) = 191 Then body = Mid$(body, 4)
        End If
    End If
    For Each m In re.Execute(body)
        If StrComp(m.SubMatches(0), ep, vbTextCompare) = 0 Then ScriptEntry = True: Exit Function
    Next
End Function

Public Function ExecuteMenuItemCore(ByVal kind As String, ByVal path As String, ByVal moduleName As String, ByVal ep As String, ByVal docs As String) As String
    On Error GoTo failed
    Dim gate As String, svc As Object, answer As Variant, lib As String, libType As Long, args As Variant
    gate = CheckMacroEligibility(docs)
    If Left$(gate, 5) = "DENY|" Then ExecuteMenuItemCore = "ERR|" & gate: Exit Function
    If Not FS().FileExists(path) Then ExecuteMenuItemCore = "ERR|" & U("811A 672C 6587 4EF6 4E0D 5B58 5728") & " " & path: Exit Function
    If kind = "CATVBA" Then
        libType = 2: lib = path
    Else
        If Not ScriptEntry(path, ep) Then ExecuteMenuItemCore = "ERR|" & U("627E 4E0D 5230 811A 672C 5165 53E3") & " " & ep: Exit Function
        libType = 1: lib = FS().GetParentFolderName(path): moduleName = FS().GetFileName(path)
    End If
    Set svc = CATIA.SystemService
    args = Array()
    answer = svc.ExecuteScript(lib, libType, moduleName, ep, args)
    If IsEmpty(answer) Or IsNull(answer) Then answer = ""
    If Left$(CStr(answer), 4) = "ERR|" Then
        ExecuteMenuItemCore = CStr(answer)
    Else
        ExecuteMenuItemCore = "OK|" & CStr(answer)
    End If
    Exit Function
failed:
    ExecuteMenuItemCore = "ERR|" & U("6267 884C 5931 8D25") & " " & moduleName & "." & ep & " " & Err.Number & " " & Err.Description
End Function

Public Function ExecuteMenuItemSilent(ByVal configPath As String, ByVal itemId As String) As String
    On Error GoTo failed
    Dim cat As Object, m As Object, ep As String
    Set cat = Catalog(configPath, "", True)
    If Not cat("IDs").Exists(itemId) Then ExecuteMenuItemSilent = "ERR|" & U("627E 4E0D 5230 5B8F 7F16 53F7") & " " & itemId: Exit Function
    Set m = cat("IDs")(itemId): ep = m("Entry")
    If StrComp(m("Path"), cat("Self"), vbTextCompare) = 0 And LCase$(m("Module")) = "f79_tool_docinfo" And LCase$(ep) = "catmain" Then ep = "GetDocInfoSilent"
    If LCase$(ep) = "catmain" Then ExecuteMenuItemSilent = "ERR|" & U("9759 9ED8 6A21 5F0F 8BF7 6307 5B9A 65E0 5F39 7A97 5165 53E3"): Exit Function
    ExecuteMenuItemSilent = ExecuteMenuItemCore(m("Type"), m("Path"), m("Module"), ep, m("DocTypes"))
    Exit Function
failed:
    ExecuteMenuItemSilent = "ERR|" & U("8C03 5EA6 5931 8D25") & " " & Err.Description
End Function

Public Function VerifyFormBuildSilent(ByVal configPath As String, ByVal filterKeyword As String) As String
    On Error GoTo failed
    Dim win As F79_MenuView, s As String, before As Long
    Dim earlier As F79_MenuView, singleState As String
    before = UserForms.Count
    If before = 0 Then
        Set earlier = PrepareMenu(configPath)
        Set win = PrepareMenu(configPath)
        If UserForms.Count <> 1 Then Err.Raise 5, , "Multiple menu forms"
        Set earlier = Nothing
        singleState = "1"
    Else
        ' Never unload an interactive form during a diagnostic call.
        Set win = New F79_MenuView
        win.Build configPath
        singleState = "Skipped"
    End If
    s = win.Snapshot(filterKeyword) & "|SingleInstance=" & singleState
cleanup:
    On Error Resume Next
    If Not win Is Nothing Then Unload win
    If Not earlier Is Nothing Then Unload earlier
    Set earlier = Nothing: Set win = Nothing
    VerifyFormBuildSilent = s & "|FormsDelta=" & (UserForms.Count - before)
    Exit Function
failed:
    s = "ERR|" & U("6784 5EFA 7A97 4F53 5931 8D25") & " " & Err.Number & " " & Err.Description
    Resume cleanup
End Function

Public Function ExportTemplateConfigSilent(ByVal outputPath As String) As String
    On Error GoTo failed
    Dim s As String
    s = "; F79 " & SCRIPT_VERSION & " " & U("5B8F 542F 52A8 83DC 5355 914D 7F6E FF0C 4FDD 5B58 4E3A 65E0 7B7E 540D 7684") & " UTF-8" & vbCrLf
    s = s & "; " & U("663E 793A 6A21 5F0F") & " Modeless / Modal" & U("FF0C 5217 6570 4E3A 4E00 6216 4E8C 3002 5BBD 9AD8 4EE5 78C5 4E3A 5355 4F4D 3002") & vbCrLf
    s = s & "; " & U("591A 76EE 5F55 7528 5206 53F7 5206 9694 FF0C 76F8 5BF9 672C 6587 4EF6 3002 626B 63CF 6DF1 5EA6 4E3A 96F6 81F3 4E09 FF0C 96F6 8868 793A 4EC5 5F53 524D 5C42 3002") & vbCrLf
    s = s & "; " & U("6309 6587 6863 9009 62E9 9875 7B7E 9ED8 8BA4 5F00 542F 3002 7F6E 7070 9ED8 8BA4 5173 95ED FF0C 5207 6362 6587 6863 540E 8BF7 5237 65B0 3002") & vbCrLf
    s = s & "[Settings]" & vbCrLf & "Title=" & U("5B8F 542F 52A8 83DC 5355") & vbCrLf & "ShowMode=Modeless" & vbCrLf & "CloseOnRun=True" & vbCrLf
    s = s & "Columns=1" & vbCrLf & "ButtonWidth=190" & vbCrLf & "ButtonHeight=24" & vbCrLf & "MaxVisibleRows=10" & vbCrLf
    s = s & "AutoSelectGroupByDoc=True" & vbCrLf & "DisableIncompatible=False" & vbCrLf & "ScanDepth=1" & vbCrLf
    s = s & "IncludeInternalVBA=True" & vbCrLf & "AutoScanDir=..\" & vbCrLf & vbCrLf
    s = s & "; " & U("5206 7EC4 6309 6570 5B57 5347 5E8F 6392 5217 FF0C 53EF 589E 52A0 6216 91CD 547D 540D 3002") & vbCrLf & "[Groups]" & vbCrLf
    s = s & "1=" & U("96F6 4EF6 4E0E 51E0 4F55") & vbCrLf & "11=" & U("88C5 914D 4F53") & vbCrLf & "21=" & U("5DE5 7A0B 56FE") & vbCrLf & "51=" & U("901A 7528 5DE5 5177") & vbCrLf & vbCrLf
    s = s & "; " & U("5C06 4E0B 65B9 793A 4F8B 6539 4E3A 73B0 6709 811A 672C 5E76 53BB 6389 884C 9996 5206 53F7 3002 7F16 53F7 987B 552F 4E00 3002") & vbCrLf
    s = s & "; " & U("652F 6301 7EDD 5BF9 3001 5171 4EAB 548C 76F8 5BF9 8DEF 5F84 3002 5916 90E8") & " CATVBA " & U("5FC5 987B 586B 5199 6A21 5757 540D FF0C 5185 90E8 6A21 5757 8DEF 5F84 7559 7A7A 3002") & vbCrLf
    s = s & "; " & U("6587 6863 7C7B 578B 7528 9017 53F7 5206 9694 FF0C 4E0D 9650 65F6 586B") & " All" & U("3002 989C 8272 7528 5341 516D 8FDB 5236 6216 957F 6574 6570 FF0C 6392 5E8F 503C 8D8A 5C0F 8D8A 9760 524D 3002") & vbCrLf
    s = s & ";[Macro.Example]" & vbCrLf & ";Group=1" & vbCrLf & ";Caption=" & U("96F6 4EF6 793A 4F8B") & vbCrLf & ";Tip=" & U("5728 5F53 524D 96F6 4EF6 4E0A 8FD0 884C") & vbCrLf
    s = s & ";Type=CATScript" & vbCrLf & ";Path=..\Example\Example.CATScript" & vbCrLf & ";Module=" & vbCrLf
    s = s & ";Entry=CATMain" & vbCrLf & ";DocTypes=PartDocument" & vbCrLf & ";BackColor=#DAEBFF" & vbCrLf & ";Order=100" & vbCrLf
    WriteUTF8 outputPath, s
    ExportTemplateConfigSilent = "OK|" & outputPath
    Exit Function
failed:
    ExportTemplateConfigSilent = "ERR|" & U("5199 5165 6A21 677F 5931 8D25") & " " & Err.Description
End Function
