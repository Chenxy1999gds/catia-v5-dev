Attribute VB_Name = "F33_TolTables"
' F33 | v0.1
' Reference: Scibourne23/Vectia-CATIA-Macros
' Copyright (c) 2025 VikramKR232, MIT License (full notice in README.md).
Option Explicit

Public Function U(ByVal codes As String) As String
    Dim token As Variant
    For Each token In Split(codes, " ")
        U = U & ChrW(CLng("&H" & token))
    Next
End Function

Public Function Dict() As Object
    Set Dict = CreateObject("Scripting.Dictionary")
    Dict.CompareMode = vbTextCompare
End Function

Public Function Num(ByVal n As Double) As String
    Num = Replace$(CStr(n), Mid$(CStr(1.1), 2, 1), ".")
End Function

Private Function NewStandard(ByVal title As String, ByVal grades As String, ByVal def As String, ByVal mold As Boolean, ByVal minimum As Double) As Object
    Dim s As Object, g As Variant
    Set s = Dict()
    s.Add "Name", title: s.Add "NotePrefix", title: s.Add "Description", ""
    s.Add "DefaultGrade", def: s.Add "MoldSplit", mold: s.Add "Min", minimum: s.Add "Max", 0#
    s.Add "Grades", Dict(): s.Add "Materials", Dict(): s.Add "Tables", Dict()
    For Each g In Split(grades, ",")
        g = Trim$(g)
        If Len(g) = 0 Or InStr(g, ".") > 0 Then Err.Raise 5
        s("Grades").Add g, g
        s("Tables").Add "W." & g, Dict()
        If mold Then s("Tables").Add "NW." & g, Dict()
    Next
    If Not s("Grades").Exists(def) Then Err.Raise 5
    Set NewStandard = s
End Function

Private Sub AddBand(ByVal s As Object, ByVal limit As Double, ByVal values As String)
    Dim data As Variant, col As Variant, i As Long
    data = Split(values, ",")
    ' Data groups W columns first, then NW in matching grade order.
    For Each col In s("Grades").keys
        s("Tables")("W." & col).Add limit, data(i)
        If s("MoldSplit") Then s("Tables")("NW." & col).Add limit, data(i + s("Grades").Count)
        i = i + 1
    Next
    s("Max") = limit
End Sub

Private Sub Builtins(ByVal db As Object)
    Dim s As Object
    Set s = NewStandard("ISO 20457:2018", "TG4,TG5,TG6,TG7,TG8", "TG5", True, 0)
    s("Description") = U("5851 6599 6A21 5851 4EF6 FF0C 84DD 6807 6309 0020 004E 0057")
    s("Materials").Add "PEEK / PPSU / PEI  " & U("4F4E 6536 7F29 7279 79CD 5DE5 7A0B 5851 6599"), "TG4"
    s("Materials").Add "PC / PC+ABS / ABS / PMMA / PS  " & U("975E 6676 5851 6599"), "TG5"
    s("Materials").Add "PA66-GF / PBT-GF / POM / PA6  " & U("589E 5F3A 6216 7ED3 6676 5851 6599"), "TG6"
    s("Materials").Add "PP / PP+TD / PE / TPE  " & U("9AD8 6536 7F29 6216 5F39 6027 4F53"), "TG7"
    s("Materials").Add U("5927 5C3A 5BF8 7C97 653E 4EF6 0020 002F 0020 6EDA 5851 0020 002F 0020 975E 914D 5408 5916 89C2 4EF6"), "TG8"
    AddBand s, 1, "0.022,0.035,0.05,0.08,0.13,0.03,0.05,0.07,0.13,0.20"
    AddBand s, 3, "0.03,0.05,0.07,0.13,0.20,0.05,0.08,0.12,0.20,0.30"
    AddBand s, 6, "0.05,0.08,0.12,0.20,0.30,0.08,0.11,0.18,0.29,0.45"
    AddBand s, 10, "0.08,0.11,0.18,0.29,0.45,0.09,0.14,0.22,0.35,0.55"
    AddBand s, 18, "0.09,0.14,0.22,0.35,0.55,0.11,0.17,0.26,0.42,0.65"
    AddBand s, 30, "0.11,0.17,0.26,0.42,0.65,0.13,0.20,0.31,0.50,0.80"
    AddBand s, 50, "0.13,0.20,0.31,0.50,0.80,0.15,0.23,0.37,0.60,0.95"
    AddBand s, 80, "0.15,0.23,0.37,0.60,0.95,0.23,0.36,0.57,0.90,1.40"
    AddBand s, 120, "0.23,0.36,0.57,0.90,1.40,0.32,0.50,0.80,1.25,2.00"
    AddBand s, 180, "0.32,0.50,0.80,1.25,2.00,0.35,0.58,0.93,1.45,2.30"
    AddBand s, 250, "0.35,0.58,0.93,1.45,2.30,0.41,0.65,1.05,1.60,2.60"
    AddBand s, 315, "0.41,0.65,1.05,1.60,2.60,0.45,0.70,1.15,1.80,2.85"
    AddBand s, 400, "0.45,0.70,1.15,1.80,2.85,0.49,0.78,1.25,2.00,3.15"
    db.Add "ISO20457", s
    Set s = NewStandard("GB/T 1804-2000", "f,m,c,v", "m", False, 0.5)
    s("Description") = U("7EBF 6027 5C3A 5BF8 672A 6CE8 516C 5DEE")
    s("Materials").Add U("7CBE 5BC6 7EA7"), "f": s("Materials").Add U("4E2D 7B49 7EA7"), "m"
    s("Materials").Add U("7C97 7CD9 7EA7"), "c": s("Materials").Add U("6700 7C97 7EA7"), "v"
    AddBand s, 3, "0.05,0.1,0.2,NA"
    AddBand s, 6, "0.05,0.1,0.3,0.5"
    AddBand s, 30, "0.1,0.2,0.5,1.0"
    AddBand s, 120, "0.15,0.3,0.8,1.5"
    AddBand s, 400, "0.2,0.5,1.2,2.5"
    AddBand s, 1000, "0.3,0.8,2.0,4.0"
    AddBand s, 2000, "0.5,1.2,3.0,6.0"
    AddBand s, 4000, "NA,2.0,4.0,8.0"
    db.Add "GBT1804", s
End Sub

Public Function Describe(ByVal s As Object) As String
    Describe = s("Description") & "  |  " & IIf(s("MoldSplit"), U("533A 5206 0020 0057 002F 004E 0057"), U("672C 6807 51C6 4E0D 533A 5206 0020 0057 002F 004E 0057")) & "  |  " & Num(s("Min")) & IIf(s("Min") = 0, " < L <= ", " <= L <= ") & Num(s("Max")) & " mm"
End Function

Public Function LookupTol(ByVal s As Object, ByVal grade As String, ByVal mold As String, ByVal length As Double) As Double
    Dim table As Object, bound As Variant, best As Double, v As String
    If length <= 0 Or length < s("Min") Then Exit Function
    If Not s("MoldSplit") Then mold = "W"
    Set table = s("Tables")(mold & "." & grade)
    ' Numeric lower_bound, independent of INI rowText order.
    For Each bound In table.keys
        If length <= bound And (best = 0 Or bound < best) Then best = bound
    Next
    If best = 0 Then Exit Function
    v = table(best)
    If UCase$(v) <> "NA" Then LookupTol = Val(v)
End Function

' F79 byte validation rejects overlong UTF-8, surrogates and truncated sequences.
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

Private Function ReadIni(ByVal path As String, ByRef enc As String) As String
    Dim st As Object, buf As Variant, bom As Boolean
    Set st = CreateObject("ADODB.Stream")
    st.Type = 1: st.Open: st.LoadFromFile path
    If st.Size = 0 Then Err.Raise 5
    buf = st.Read
    If UBound(buf) >= 2 Then bom = (buf(0) = 239 And buf(1) = 187 And buf(2) = 191)
    st.Position = 0: st.Type = 2
    If ValidUTF8(buf) Then
        enc = IIf(bom, "UTF-8-BOM", "UTF-8"): st.Charset = "utf-8"
    Else
        If bom Then Err.Raise 5
        enc = "GBK": st.Charset = "gb2312"
    End If
    ReadIni = st.ReadText(-1): st.Close
    If Left$(ReadIni, 1) = ChrW(&HFEFF) Then ReadIni = Mid$(ReadIni, 2)
End Function

Public Sub WriteUtf(ByVal path As String, ByVal data As String, ByVal bom As Boolean)
    Dim st As Object, dst As Object
    Set st = CreateObject("ADODB.Stream")
    st.Type = 2: st.Charset = "utf-8": st.Open: st.WriteText data
    st.Position = 0: st.Type = 1
    If Not bom Then st.Position = 3
    Set dst = CreateObject("ADODB.Stream")
    dst.Type = 1: dst.Open: st.CopyTo dst
    dst.SaveToFile path, 2: dst.Close: st.Close
End Sub

Private Function ConfigFile(ByVal explicitPath As String) As String
    Dim fso As Object, p As Object, path As String
    If Len(explicitPath) Then ConfigFile = explicitPath: Exit Function
    ConfigFile = Environ$("F33_STD_CONFIG")
    If Len(ConfigFile) Then Exit Function
    On Error Resume Next
    Set fso = CreateObject("Scripting.FileSystemObject")
    Set p = CreateObject("MSAPC.Apc.7.1").ExecutingProject
    path = p.DisplayName
    If LCase$(Right$(path, 7)) <> ".catvba" Then path = p.Storage.Parent.name
    If LCase$(Right$(path, 7)) <> ".catvba" Or Len(fso.GetParentFolderName(path)) = 0 Then Exit Function
    path = fso.BuildPath(fso.GetParentFolderName(path), "F33_CustomStandards.ini")
    If fso.FileExists(path) Then ConfigFile = path
End Function

Private Sub Warn(ByRef warnings As String, ByVal detail As String)
    warnings = warnings & U("8B66 544A FF1A") & detail & " / "
End Sub

Private Function DecimalOK(ByVal token As String) As Boolean
    On Error GoTo bad
    If Len(token) = 0 Or token Like "*[!0-9.]*" Or token Like "*.*.*" Or token = "." Then Exit Function
    DecimalOK = (Val(token) >= 0)
bad:
End Function

Private Sub ParseSection(ByVal db As Object, ByVal sections As Object, ByVal id As String, ByRef warnings As String)
    Dim s As Object, meta As Object, m As Variant, col As Variant, key As String, g As Variant
    Dim tbl As Object, row As Variant, valText As String, cap As Double, minimum As Double
    On Error GoTo invalid
    If db.Exists(id) Then Warn warnings, U("6807 51C6 7F16 53F7 51B2 7A81 FF0C 5DF2 8DF3 8FC7 0020") & id: Exit Sub
    Set meta = sections("Standard." & id)
    If Len(id) = 0 Or Len(meta("Name")) = 0 Then GoTo invalid
    If LCase$(meta("MoldSplit")) <> "true" And LCase$(meta("MoldSplit")) <> "false" Then GoTo invalid
    If meta.Exists("MinNominal") Then
        If Not DecimalOK(meta("MinNominal")) Then GoTo invalid
        minimum = Val(meta("MinNominal"))
    End If
    Set s = NewStandard(meta("Name"), meta("Grades"), meta("DefaultGrade"), LCase$(meta("MoldSplit")) = "true", minimum)
    If Len(meta("NotePrefix")) Then s("NotePrefix") = meta("NotePrefix")
    s("Description") = CStr(meta("Description"))
    key = "Materials." & id
    If sections.Exists(key) Then
        For Each m In sections(key).keys
            g = sections(key)(m)
            If s("Grades").Exists(g) Then
                s("Materials").Add m, g
            Else
                Warn warnings, U("6750 6599 7B49 7EA7 65E0 6548 0020") & m
            End If
        Next
    End If
    If s("Materials").Count = 0 Then s("Materials").Add U("9ED8 8BA4 7528 9014"), s("DefaultGrade")
    For Each col In s("Tables").keys
        key = "Table." & id & "." & col
        If Not sections.Exists(key) Then GoTo invalid
        Set tbl = s("Tables")(col)
        For Each row In sections(key).keys
            valText = sections(key)(row)
            If Not DecimalOK(CStr(row)) Then GoTo badRow
            cap = Val(row)
            If cap <= 0 Or tbl.Exists(cap) Then GoTo badRow
            If UCase$(valText) <> "NA" Then
                If Not DecimalOK(valText) Then GoTo badRow
                If Val(valText) <= 0 Then GoTo badRow
            End If
            tbl.Add cap, valText
            If cap > s("Max") Then s("Max") = cap
            GoTo nextRow
badRow:
            Warn warnings, U("975E 6CD5 6216 91CD 590D 5206 6BB5 0020") & key & " " & row & "=" & valText
nextRow:
        Next
        If tbl.Count = 0 Then GoTo invalid
    Next
    db.Add id, s
    Exit Sub
invalid:
    Warn warnings, U("6807 51C6 5B9A 4E49 4E0D 5B8C 6574 FF0C 5DF2 8DF3 8FC7 0020") & id
End Sub

Public Function Standards(ByVal path As String, ByRef warnings As String, ByRef enc As String) As Object
    Dim db As Object, sections As Object, sec As Object, rowText As Variant, key As Variant
    Dim raw As String, pos As Long, value As String, n As Long
    Set db = Dict(): Builtins db: Set Standards = db
    On Error GoTo invalid
    path = ConfigFile(path)
    If Len(path) = 0 Then Exit Function
    raw = ReadIni(path, enc)
    Set sections = Dict()
    For Each rowText In Split(Replace$(Replace$(raw, vbCrLf, vbLf), vbCr, vbLf), vbLf)
        n = n + 1: rowText = Trim$(rowText)
        Select Case Left$(rowText, 1)
            Case "", ";", "#"
            Case "["
                Set sec = Nothing
                If Right$(rowText, 1) <> "]" Or Len(rowText) < 3 Then GoTo badLine
                key = Trim$(Mid$(rowText, 2, Len(rowText) - 2))
                If sections.Exists(key) Then GoTo badLine
                Set sec = Dict(): sections.Add key, sec
            Case Else
                pos = InStr(rowText, "=")
                If sec Is Nothing Or pos < 2 Then GoTo badLine
                key = Trim$(Left$(rowText, pos - 1)): value = Trim$(Mid$(rowText, pos + 1))
                If sec.Exists(key) Or Len(key) = 0 Then GoTo badLine
                sec.Add key, value
        End Select
        GoTo nextLine
badLine:
        Warn warnings, U("8DF3 8FC7 91CD 590D 6216 9519 8BEF 884C 0020") & n & " " & rowText
nextLine:
    Next
    For Each key In sections.keys
        If LCase$(Left$(key, 9)) = "standard." Then ParseSection db, sections, Mid$(key, 10), warnings
    Next
    Exit Function
invalid:
    Warn warnings, U("65E0 6CD5 8BFB 53D6 4F01 6807 0020") & path & " " & Err.Description
End Function

Public Function TemplateText() As String
    Dim s As String
    s = "; " & U("4F01 4E1A 6807 51C6 793A 4F8B FF0C 4EC5 4F9B 6F14 793A 3002 8BF7 6309 6279 51C6 7248 4F01 6807 3001 4E3B 673A 5382 89C4 8303 6216 5386 53F2 0020 0047 0042 002F 0054 0020 0031 0034 0034 0038 0036 0020 9010 9879 6838 5BF9 3002") & vbCrLf
    s = s & "; " & U("4E0A 9650 6BEB 7C73 003D 5BF9 79F0 504F 5DEE 6BEB 7C73 3002 4E0A 9650 542B 672C 6570 FF0C 004E 0041 0020 8868 793A 4E0D 9002 7528 3002 65E0 5206 6A21 65F6 53EA 9700 0020 0057 3002") & vbCrLf
    s = s & "[Standard.Q_ENT_PLASTIC]" & vbCrLf & "Name=" & U("4F01 4E1A 5851 6599 4EF6 793A 4F8B") & vbCrLf
    s = s & "Description=" & U("6F14 793A 7528 FF0C 7981 6B62 76F4 63A5 7528 4E8E 751F 4EA7") & vbCrLf & "MoldSplit=True" & vbCrLf
    s = s & "DefaultGrade=G1" & vbCrLf & "MinNominal=0" & vbCrLf & "Grades=G1,G2" & vbCrLf
    s = s & "NotePrefix=" & U("4F01 4E1A 6807 51C6 793A 4F8B") & vbCrLf & "[Materials.Q_ENT_PLASTIC]" & vbCrLf
    s = s & U("901A 7528 6CE8 5851 4EF6") & "=G1" & vbCrLf & U("975E 914D 5408 5916 89C2 4EF6") & "=G2" & vbCrLf
    s = s & "[Table.Q_ENT_PLASTIC.W.G1]" & vbCrLf & "3=0.05" & vbCrLf & "6=0.08" & vbCrLf & "50=0.16" & vbCrLf & "400=0.32" & vbCrLf & "1000=NA" & vbCrLf
    s = s & "[Table.Q_ENT_PLASTIC.NW.G1]" & vbCrLf & "3=0.08" & vbCrLf & "6=0.12" & vbCrLf & "50=0.24" & vbCrLf & "400=0.48" & vbCrLf & "1000=NA" & vbCrLf
    s = s & "[Table.Q_ENT_PLASTIC.W.G2]" & vbCrLf & "3=0.1" & vbCrLf & "6=0.15" & vbCrLf & "50=0.3" & vbCrLf & "400=0.6" & vbCrLf & "1000=NA" & vbCrLf
    s = s & "[Table.Q_ENT_PLASTIC.NW.G2]" & vbCrLf & "3=0.15" & vbCrLf & "6=0.22" & vbCrLf & "50=0.42" & vbCrLf & "400=0.84" & vbCrLf & "1000=NA" & vbCrLf
    TemplateText = s
End Function
