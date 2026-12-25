Attribute VB_Name = "F33_TolCore"
' F33 | v0.1
' Reference: Scibourne23/Vectia-CATIA-Macros
' Copyright (c) 2025 VikramKR232, MIT License (full notice in README.md).
Option Explicit
Public Const SCRIPT_VERSION As String = "v0.1"
Private Const NOTE_ID As String = "F33_GeneralTolNote"
Private panelOpen As Boolean, running As Boolean

Public Function ProbeVersion() As String
    ProbeVersion = SCRIPT_VERSION
End Function

Public Function LoadStandardsSilent(ByVal customConfigPath As String) As String
    Dim db As Object, msg As String, enc As String, k As Variant
    On Error GoTo failed
    Set db = Standards(customConfigPath, msg, enc)
    LoadStandardsSilent = "OK|encoding=" & enc & "|count=" & db.Count
    For Each k In db.keys
        LoadStandardsSilent = LoadStandardsSilent & "|" & k & "=" & db(k)("Name") & "," & Join(db(k)("Grades").keys, ",")
    Next
    LoadStandardsSilent = LoadStandardsSilent & "|warnings=" & msg
    Exit Function
failed:
    LoadStandardsSilent = "ERR|code=CONFIG_FAILED|" & Err.Description
End Function

Public Function ExportStandardTemplateSilent(ByVal outputPath As String) As String
    On Error GoTo failed
    If LCase$(Right$(outputPath, 4)) <> ".ini" Then Err.Raise 5
    WriteUtf outputPath, TemplateText(), False
    ExportStandardTemplateSilent = "OK|" & outputPath
    Exit Function
failed:
    ExportStandardTemplateSilent = "ERR|code=TEMPLATE_FAILED|" & Err.Description
End Function

Private Function Drawing() As Object
    On Error Resume Next
    If CATIA.Documents.Count = 0 Then Exit Function
    If TypeName(CATIA.ActiveDocument) = "DrawingDocument" Then Set Drawing = CATIA.ActiveDocument
End Function

Private Function SelectionCopy(ByVal doc As Object) As Collection
    Dim result As New Collection, i As Long, sel As Object
    Set sel = doc.Selection
    For i = 1 To sel.Count2
        result.Add sel.Item2(i).value
    Next
    Set SelectionCopy = result
End Function

Public Function HasSelection() As Boolean
    Dim obj As Object, doc As Object
    Set doc = Drawing()
    If doc Is Nothing Then Exit Function
    For Each obj In SelectionCopy(doc)
        If TypeName(obj) = "DrawingDimension" Then HasSelection = True: Exit Function
    Next
End Function

Private Sub RestoreSelection(ByVal sel As Object, ByVal original As Collection)
    On Error Resume Next
    Dim obj As Object
    sel.Clear
    For Each obj In original
        sel.Add obj
    Next
End Sub

Private Function Entry(ByVal sh As Object, ByVal vw As Object, ByVal obj As Object) As Object
    Dim r As Object
    Set r = Dict()
    r.Add "sheet", sh.name: r.Add "view", vw.name: r.Add "obj", obj
    r.Add "name", obj.name: r.Add "type", CLng(obj.DimType)
    r.Add "id", sh.name & "/" & vw.name & "/" & obj.name
    Set Entry = r
End Function

Private Function Targets(ByVal doc As Object, ByVal scope As String, ByVal original As Collection, ByRef code As String) As Collection
    Dim sh As Object, vw As Object, obj As Object, cur As Object, active As Object, pick As Object
    Dim pool As New Collection, result As New Collection, r As Object, i As Long, j As Long, k As Long
    Set cur = doc.Sheets.ActiveSheet: Set active = cur.Views.ActiveView
    Select Case scope
        Case "SELECTION", "ALL_SHEETS", "ACTIVE_SHEET"
        Case "ACTIVE_VIEW"
            If active Is cur.Views.item(2) Then code = "BACKGROUND_VIEW_FORBIDDEN": Exit Function
        Case Else
            code = "INVALID_SCOPE": Exit Function
    End Select
    For i = 1 To doc.Sheets.Count
        Set sh = doc.Sheets.item(i)
        If scope = "ALL_SHEETS" Or scope = "SELECTION" Or sh Is cur Then
            For j = 1 To sh.Views.Count
                If j <> 2 Then
                    Set vw = sh.Views.item(j)
                    If scope <> "ACTIVE_VIEW" Or vw Is active Then
                        For k = 1 To vw.Dimensions.Count
                            Set obj = vw.Dimensions.item(k)
                            pool.Add Entry(sh, vw, obj)
                        Next
                    End If
                End If
            Next
        End If
    Next
    If scope <> "SELECTION" Then Set Targets = pool: Exit Function
    For Each pick In original
        If TypeName(pick) = "DrawingDimension" Then
            For Each r In pool
                If r("obj") Is pick Then
                    If Not r.Exists("selected") Then result.Add r: r.Add "selected", True
                    Exit For
                End If
            Next
        End If
    Next
    If result.Count = 0 Then code = "EMPTY_SELECTION"
    Set Targets = result
End Function

Private Function ReadColor(ByVal sel As Object, ByVal obj As Object) As Variant
    Dim vp As Object, red As Long, green As Long, blue As Long, inherited As Long
    sel.Clear: sel.Add obj: Set vp = sel.VisProperties
    If vp.GetRealColor(red, green, blue) <> 0 Then Err.Raise 5, , "RGB unavailable"
    ' B33 DrawingDimension: RGB is defined, inheritance is usually catVisPropertyUnDefined.
    If vp.GetRealInheritance(2, inherited) <> 0 Then inherited = 0
    ReadColor = Array(red, green, blue, inherited)
End Function

Private Sub Paint(ByVal sel As Object, ByVal obj As Object, ByVal c As Variant)
    sel.Clear: sel.Add obj
    sel.VisProperties.SetRealColor CLng(c(0)), CLng(c(1)), CLng(c(2)), CLng(c(3))
End Sub

Private Function Tolerance(ByVal obj As Object) As Variant
    Dim t As Long, style As String, hi As String, lo As String, up As Double, down As Double, mode As Long
    obj.GetTolerances t, style, hi, lo, up, down, mode
    Tolerance = Array(t, style, hi, lo, up, down, mode)
End Function

Private Sub SetTol(ByVal obj As Object, ByVal a As Variant)
    If a(0) = 0 Then
        obj.SetTolerances 0, "", "", "", 0#, 0#, 0
    Else
        obj.SetTolerances CLng(a(0)), CStr(a(1)), CStr(a(2)), CStr(a(3)), CDbl(a(4)), CDbl(a(5)), CLng(a(6))
    End If
End Sub

Private Function SameTol(ByVal a As Variant, ByVal b As Variant, ByVal full As Boolean) As Boolean
    If a(0) <> b(0) Then Exit Function
    If a(0) = 0 And Not full Then SameTol = True: Exit Function
    If Trim$(a(1)) <> Trim$(b(1)) Or a(6) <> b(6) Then Exit Function
    If Abs(a(4) - b(4)) >= 0.000001 Or Abs(a(5) - b(5)) >= 0.000001 Then Exit Function
    If full And (a(2) <> b(2) Or a(3) <> b(3)) Then Exit Function
    SameTol = True
End Function

Private Function RgbText(ByVal c As Variant) As String
    RgbText = c(0) & "," & c(1) & "," & c(2)
End Function

Private Function Reason(ByVal r As Object, ByVal op As String, ByVal radius As Boolean, ByVal overwrite As Boolean) As String
    Dim obj As Object, v As Object, pre As String, post As String, above As String, below As String
    Dim ch As Variant, old As Variant
    Set obj = r("obj"): old = r("old")
    Select Case r("type")
        Case 0 To 3, 9 To 13, 16, 18, 20
        Case 5 To 8, 17, 19
            If Not radius Then Reason = "SKIP_RADIUS_EXCLUDED": Exit Function
        Case Else
            Reason = "SKIP_NON_LINEAR": Exit Function
    End Select
    If op = "MARK" Then Exit Function
    If RgbText(r("color")) = "0,255,0" Then Reason = "SKIP_PRESERVED_GREEN": Exit Function
    If obj.ValueFrame <> 0 Then Reason = "SKIP_BASIC_FRAME": Exit Function
    Set v = obj.GetValue
    v.GetBaultText 1, pre, post, above, below
    For Each ch In Array("(", ")", ChrW(&HFF08), ChrW(&HFF09))
        If InStr(pre & post, ch) Then Reason = "SKIP_REFERENCE": Exit Function
    Next
    If op = "CLEAR" Then
        If old(0) = 0 Then Reason = "SKIP_NO_TOL"
    ElseIf old(0) <> 0 And Not overwrite Then
        Reason = "SKIP_EXISTING_TOL"
    End If
End Function

Private Function Rounded(ByVal tol As Double, ByVal mode As String) As Double
    Rounded = tol
    If mode = "NONE" Then Exit Function
    Rounded = Round(tol / Val(mode), 0) * Val(mode)
    If Rounded <= 0 Then Rounded = tol
End Function

Private Function CsvValid(ByVal path As String) As Boolean
    On Error GoTo bad
    Dim fs As Object, name As String
    Set fs = CreateObject("Scripting.FileSystemObject")
    If LCase$(Right$(path, 4)) <> ".csv" Or Not fs.FolderExists(fs.GetParentFolderName(path)) Then Exit Function
    name = fs.GetFileName(path)
    If Len(name) <= 4 Or name Like "*[<>:""/\|?*]*" Or fs.FolderExists(path) Then Exit Function
    If fs.FileExists(path) Then
        If (fs.GetFile(path).Attributes And 1) <> 0 Then Exit Function
    End If
    CsvValid = True
bad:
End Function

Private Function CsvRow(ByVal r As Object) As String
    Dim a As Variant, b As Variant, cols As Variant, i As Long
    a = r("old"): b = r("new")
    cols = Array(r("sheet"), r("view"), r("name"), r("type"), Num(r("mm")), r("mold"), a(0), Trim$(a(1)), Num(a(4)), Num(a(5)), Trim$(b(1)), Num(b(4)), Num(b(5)), RgbText(r("color")), RgbText(r("paint")), IIf(r("why") = "", "APPLY", "SKIP"), r("why"))
    For i = 0 To UBound(cols)
        cols(i) = """" & Replace$(CStr(cols(i)), """", """""") & """"
    Next
    CsvRow = Join(cols, ",") & vbCrLf
End Function

Private Function UndoOne(ByVal sel As Object, ByVal r As Object, ByVal op As String, ByVal recolor As Boolean) As Boolean
    On Error Resume Next
    Dim obj As Object, ok As Boolean, colorOK As Boolean
    Set obj = r("obj")
    If op <> "MARK" Then SetTol obj, r("old")
    If recolor Then Paint sel, obj, r("color")
    Err.Clear
    ok = SameTol(Tolerance(obj), r("old"), True)
    colorOK = (Join(ReadColor(sel, obj), ",") = Join(r("color"), ","))
    UndoOne = ok And colorOK And Err.Number = 0
End Function

Private Function SaveChanges(ByVal doc As Object, ByVal jobs As Collection, ByVal op As String, ByVal recolor As Boolean, ByVal note As String, ByVal csv As String, ByVal path As String) As String
    Dim sel As Object, r As Object, obj As Object, done As Long, i As Long, restored As Long
    Dim texts As Object, txt As Object, item As Object, oldText As String, created As Boolean, changed As Boolean
    Dim failed As String, detail As String, check As String, modified As String, pending As String, rollback As String
    On Error GoTo fault
    Set sel = doc.Selection
    If Len(note) Then
        failed = NOTE_ID
        Set texts = doc.Sheets.ActiveSheet.Views.item(1).texts
        For Each item In texts
            If item.name = NOTE_ID Then Set txt = item: oldText = txt.Text: Exit For
        Next
    End If
    For Each r In jobs
        failed = r("id"): Set obj = r("obj")
        done = done + 1
        modified = modified & failed & "[" & Join(r("old"), ",") & "/" & Join(r("color"), ",") & "];"
        If op <> "MARK" Then SetTol obj, r("new")
        If recolor Then Paint sel, obj, r("paint")
        If Not SameTol(Tolerance(obj), r("new"), op = "MARK") Then Err.Raise 513, , "Tolerance readback"
        If Join(ReadColor(sel, obj), ",") <> Join(r("paint"), ",") Then Err.Raise 513, , "Color readback"
        ' M6_INJECT_AFTER_WRITE
    Next
    If Len(note) Then
        failed = NOTE_ID
        If txt Is Nothing Then
            Set txt = texts.Add(note, 19#, 20#)
            created = True: txt.name = NOTE_ID: txt.SetFontName 0, 0, "Microsoft YaHei": txt.SetFontSize 0, 0, 3.5
        Else
            changed = True: txt.Text = note
        End If
        If txt.Text <> note Then Err.Raise 513, , "Note readback"
    End If
    failed = path
    If Len(path) Then WriteUtf path, csv, True
    SaveChanges = "OK|modified=" & done
    Exit Function
fault:
    detail = Err.Number & " " & Err.Description
    On Error Resume Next
    Err.Clear
    If created Then
        sel.Clear: sel.Add txt: sel.Delete
    ElseIf changed Then
        txt.Text = oldText
        If txt.Text <> oldText Then check = NOTE_ID
    End If
    If Err.Number <> 0 Then check = NOTE_ID
    For i = done To 1 Step -1
        Set r = jobs(i)
        If UndoOne(sel, r, op, recolor) Then
            restored = restored + 1
            rollback = rollback & r("id") & ";"
        Else
            check = check & ";" & r("id")
        End If
    Next
    For i = done + 1 To jobs.Count
        pending = pending & jobs(i)("id") & ";"
    Next
    SaveChanges = "ERR|code=WRITE_FAILED|modified=" & done & "|restored=" & restored & "/" & done & "|failed=" & failed & "|unprocessed=" & (jobs.Count - done) & "|detail=" & detail & "|check=" & check & "|originals=" & modified & "|rollback=" & rollback & "|pending=" & pending
End Function

Private Function Engine(ByVal op As String, ByVal commit As Boolean, ByVal std As String, ByVal grade As String, ByVal scope As String, ByVal radius As Boolean, ByVal overwrite As Boolean, ByVal style As String, ByVal rounding As String, ByVal resetBlack As Boolean, ByVal addNote As Boolean, ByVal path As String, ByVal config As String) As String
    Dim doc As Object, sel As Object, db As Object, s As Object, r As Object, obj As Object, counts As Object
    Dim original As Collection, pool As Collection, jobs As New Collection
    Dim enc As String, warnings As String, code As String, why As String, mold As String, tol As Double
    Dim detail As String, summary As String, sample As String, csv As String, note As String, color As Variant
    Dim w As Long, nw As Long, k As Variant, touched As Boolean, sync As Boolean, syncSaved As Boolean
    If running Then Engine = "ERR|code=BUSY": Exit Function
    running = True
    On Error GoTo failed
    Set doc = Drawing()
    If doc Is Nothing Then code = "INVALID_DOC": GoTo reject
    If op = "APPLY" Then
        Set db = Standards(config, warnings, enc)
        If Not db.Exists(std) Then code = "INVALID_STANDARD": GoTo reject
        Set s = db(std)
        If Not s("Grades").Exists(grade) Then code = "INVALID_GRADE": GoTo reject
        Select Case style
            Case "TOL_NUM2", "ANS_NUM2", "DIN_NUM2", "TOL_1.0"
            Case Else: code = "INVALID_STYLE": GoTo reject
        End Select
        Select Case rounding
            Case "NONE", "0.05", "0.01"
            Case Else: code = "INVALID_ROUND": GoTo reject
        End Select
        If Len(path) Then
            If Not CsvValid(path) Then code = "INVALID_CSV_PATH": GoTo reject
        End If
        detail = "|" & Describe(s)
        If addNote Then
            note = U("4E00 822C 516C 5DEE FF1A") & s("NotePrefix") & " - " & grade
            If s("MoldSplit") Then note = note & U("FF08 84DD 6807 002F 6D3B 52A8 6A21 6309 0020 004E 0057 0020 6267 884C FF09")
        End If
    ElseIf op = "MARK" Then
        Select Case style
            Case "NW": color = Array(0, 0, 255, 0)
            Case "PRESERVE": color = Array(0, 255, 0, 0)
            Case "DEFAULT": color = Array(0, 0, 0, 0)
            Case Else: code = "INVALID_MARK": GoTo reject
        End Select
    End If
    Set sel = doc.Selection: Set original = SelectionCopy(doc)
    Set pool = Targets(doc, scope, original, code)
    If Len(code) Then GoTo reject
    sync = CATIA.HSOSynchronized: syncSaved = True: CATIA.HSOSynchronized = False
    Set counts = Dict()
    csv = "Sheet,View,DimName,DimType,NominalMm,MoldClass,OldTolType,OldTolName,OldUp,OldLow,NewTolStyle,NewUp,NewLow,OldRGB,NewRGB,Action,Reason" & vbCrLf
    For Each r In pool
        Set obj = r("obj"): touched = True
        r.Add "color", ReadColor(sel, obj): r.Add "old", Tolerance(obj)
        r.Add "paint", r("color"): r.Add "new", r("old")
        ' Drawing coordinates may drift a few picometres at exact band boundaries.
        r.Add "mm", Round(CDbl(obj.GetValue.value), 9)
        why = Reason(r, op, radius, overwrite)
        mold = "W"
        If op = "APPLY" Then
            If s("MoldSplit") And RgbText(r("color")) = "0,0,255" Then mold = "NW"
            If why = "" Then
                tol = Rounded(LookupTol(s, grade, mold, r("mm")), rounding)
                If tol <= 0 Then why = "SKIP_OUT_OF_RANGE"
            End If
        End If
        r.Add "why", why: r.Add "mold", mold
        If Len(why) Then
            counts(why) = CLng(counts(why)) + 1
            If why = "SKIP_OUT_OF_RANGE" Then detail = detail & "|" & U("8D85 9650 6216 4E0D 9002 7528 0020") & r("id") & " " & Num(r("mm")) & " mm"
        Else
            If mold = "NW" Then nw = nw + 1 Else w = w + 1
            If resetBlack Then r("paint") = Array(0, 0, 0, 0)
            Select Case op
                Case "APPLY": r("new") = Array(1, style, "", "", tol, -tol, 0)
                Case "CLEAR": r("new") = Array(0, "", "", "", 0#, 0#, 0)
                Case "MARK": r("paint") = color
            End Select
            jobs.Add r
            If jobs.Count <= 5 Then
                sample = sample & "|" & r("name") & " " & Num(r("mm")) & " mm " & mold
                If op = "APPLY" Then sample = sample & " " & ChrW(177) & Num(tol)
            End If
        End If
        If Len(path) Then csv = csv & CsvRow(r)
    Next
    summary = "|scope=" & scope & "|targets=" & jobs.Count & "|W=" & w & "|NW=" & nw & "|skipped=" & pool.Count - jobs.Count
    For Each k In counts.keys
        summary = summary & "|" & k & "=" & counts(k)
    Next
    If commit Then
        Engine = SaveChanges(doc, jobs, op, resetBlack Or op = "MARK", note, csv, path)
    Else
        Engine = "OK|preview=" & op
    End If
    Engine = Engine & summary & detail & sample & "|warnings=" & warnings
    GoTo cleanup
failed:
    code = "READ_FAILED|" & Err.Number & " " & Err.Description
reject:
    Engine = "ERR|code=" & code & "|warnings=" & warnings
cleanup:
    On Error Resume Next
    If touched Then RestoreSelection sel, original
    If syncSaved Then CATIA.HSOSynchronized = sync
    running = False
End Function

Public Function PreviewTolerancesSilent(ByVal stdId As String, ByVal gradeId As String, ByVal scopeMode As String, ByVal includeRadius As Boolean, ByVal overwriteExisting As Boolean, ByVal tolStyle As String, ByVal roundMode As String, ByVal resetColor As Boolean, ByVal addNote As Boolean, ByVal customConfigPath As String) As String
    PreviewTolerancesSilent = Engine("APPLY", False, stdId, gradeId, scopeMode, includeRadius, overwriteExisting, tolStyle, roundMode, resetColor, addNote, "", customConfigPath)
End Function

Public Function ApplyTolerancesSilent(ByVal stdId As String, ByVal gradeId As String, ByVal scopeMode As String, ByVal includeRadius As Boolean, ByVal overwriteExisting As Boolean, ByVal tolStyle As String, ByVal roundMode As String, ByVal resetColor As Boolean, ByVal addNote As Boolean, ByVal csvOutputPath As String, ByVal customConfigPath As String) As String
    ApplyTolerancesSilent = Engine("APPLY", True, stdId, gradeId, scopeMode, includeRadius, overwriteExisting, tolStyle, roundMode, resetColor, addNote, csvOutputPath, customConfigPath)
End Function

Public Function ClearTolerancesSilent(ByVal scopeMode As String, ByVal includeRadius As Boolean, ByVal resetColor As Boolean) As String
    ClearTolerancesSilent = Engine("CLEAR", True, "", "", scopeMode, includeRadius, True, "", "", resetColor, False, "", "")
End Function

Public Function MarkDimensionsSilent(ByVal markType As String) As String
    MarkDimensionsSilent = Engine("MARK", True, "", "", "SELECTION", True, True, markType, "", False, False, "", "")
End Function

Public Function Maintenance(ByVal action As String, ByVal scope As String, ByVal radius As Boolean, ByVal resetBlack As Boolean) As String
    Dim msg As String, title As String
    If action = "CLEAR" Then
        title = U("6E05 9664 8303 56F4 5185 5168 90E8 5408 683C 5C3A 5BF8 7684 663E 5F0F 516C 5DEE FF0C 542B 624B 5DE5 516C 5DEE")
        msg = Engine("CLEAR", False, "", "", scope, radius, True, "", "", resetBlack, False, "", "")
    Else
        title = IIf(action = "NW", U("9009 533A 6807 84DD FF0C 8986 76D6 539F 8272"), U("9009 533A 6807 7EFF FF0C 8986 76D6 539F 8272"))
        msg = Engine("MARK", False, "", "", "SELECTION", True, True, action, "", False, False, "", "")
    End If
    Maintenance = msg
    If Left$(msg, 2) <> "OK" Then Exit Function
    If MsgBox(title & vbCrLf & msg, vbYesNo + vbDefaultButton2 + vbQuestion, "F33") <> vbYes Then Maintenance = U("5DF2 53D6 6D88"): Exit Function
    If action = "CLEAR" Then
        Maintenance = ClearTolerancesSilent(scope, radius, resetBlack)
    Else
        Maintenance = MarkDimensionsSilent(action)
    End If
End Function

Public Sub MarkSelectedAsNW()
    MsgBox Maintenance("NW", "", True, False), vbInformation, "F33"
End Sub

Public Sub MarkSelectedAsPreserved()
    MsgBox Maintenance("PRESERVE", "", True, False), vbInformation, "F33"
End Sub

Public Sub CATMain()
    Dim f As F33_TolView
    If panelOpen Then Exit Sub
    If Drawing() Is Nothing Then MsgBox U("8BF7 5148 6253 5F00 5DE5 7A0B 56FE"), vbExclamation, "F33": Exit Sub
    On Error GoTo failed
    panelOpen = True
    Set f = New F33_TolView
    f.Show vbModal
cleanup:
    On Error Resume Next
    f.Detach: Unload f: Set f = Nothing: panelOpen = False
    Exit Sub
failed:
    MsgBox Err.Description, vbExclamation, "F33"
    Resume cleanup
End Sub

Public Function VerifyFormBuildSilent(ByVal customConfigPath As String) As String
    Dim f As F33_TolView, n As Long, report As String
    On Error GoTo failed
    n = VBA.UserForms.Count
    Set f = New F33_TolView
    report = f.SelfTest(customConfigPath)
cleanup:
    On Error Resume Next
    f.Detach: Unload f: Set f = Nothing
    VerifyFormBuildSilent = report & "|FormsDelta=" & VBA.UserForms.Count - n
    Exit Function
failed:
    report = "ERR|code=FORM_FAILED|" & Err.Number & " " & Err.Description
    Resume cleanup
End Function
