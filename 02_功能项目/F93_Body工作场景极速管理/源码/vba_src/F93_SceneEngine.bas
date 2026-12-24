Attribute VB_Name = "F93_SceneEngine"
Option Explicit
Public Const SCRIPT_VERSION As String = "v0.1"
Private Const PARAM As String = "BodyScenes_Catalog_v1"
Private Const SETS_ID As String = "CATIAVBSelectionSetsImpl"
Private Const SHOWN As String = "CATPrtSearch.BodyFeature&Visibility=Shown,all"
Private Const HIDDEN As String = "CATPrtSearch.BodyFeature&Visibility=Hidden,all"
Private Const BOOLEANS As String = "CATPrtSearch.Add+CATPrtSearch.Remove+CATPrtSearch.Assemble+CATPrtSearch.Intersect+CATPrtSearch.Trim,all"
Private Const LIMIT As Long = 20
Private Declare PtrSafe Function QueryPerformanceCounter Lib "kernel32" (ByRef sample As Currency) As Long
Private Declare PtrSafe Function QueryPerformanceFrequency Lib "kernel32" (ByRef rate As Currency) As Long
Private sessions As Collection
Private busy As Boolean
Private writes As Long, reads As Long, loops As Long, copied As Long, adds As Long, searches As Long
Private phase As String

Public Function U(ByVal words As String) As String
    Dim w As Variant
    For Each w In Split(words)
        If Len(w) Then U = U & ChrW(CLng("&H" & w))
    Next
End Function

Private Function ClockMs() As Double
    Dim stamp As Currency
    Static hz As Currency
    If hz = 0 Then QueryPerformanceFrequency hz
    QueryPerformanceCounter stamp
    ClockMs = CDbl(stamp) * 1000# / CDbl(hz)
End Function

Public Function ProbeVersion() As String
    ProbeVersion = SCRIPT_VERSION
End Function

Public Function IsPartActive(ByVal doc As Object) As Boolean
    On Error Resume Next
    If CATIA.Documents.Count = 0 Then Exit Function
    If TypeName(doc) <> "PartDocument" Then Exit Function
    Dim current As Object
    Set current = CATIA.ActiveDocument
    If TypeName(current) <> "PartDocument" Then Exit Function
    IsPartActive = (doc Is current) Or (doc.Part Is current.Part)
End Function

Public Sub CATMain()
    Dim doc As Object, panel As F93_ScenePanel, uf As Object, failedShow As Boolean
    On Error GoTo failed
    If busy Then Exit Sub
    If CATIA.Documents.Count Then Set doc = CATIA.ActiveDocument
    If Not IsPartActive(doc) Then
        MsgBox U("8BF7 5148 6253 5F00 5E76 6FC0 6D3B 8981 7BA1 7406 7684 0020 0043 0041 0054 0050 0061 0072 0074 3002"), vbExclamation, "F93"
        Exit Sub
    End If
    For Each uf In UserForms
        If TypeName(uf) = "F93_ScenePanel" Then Set panel = uf
    Next
    If panel Is Nothing Then Set panel = New F93_ScenePanel
    panel.Bind doc
    If panel.Visible Then panel.Hide
    On Error Resume Next
    Err.Clear
    panel.Show vbModeless
    failedShow = (Err.Number <> 0)
    Err.Clear
    On Error GoTo failed
    If failedShow Then panel.Show vbModal
    Exit Sub
failed:
    MsgBox U("65E0 6CD5 6253 5F00 573A 666F 9762 677F 3002") & Err.Description, vbExclamation, "F93"
End Sub

Public Function ProbePanelSilent(ByVal doc As Object, ByVal keyword As String) As String
    Dim win As F93_ScenePanel
    On Error GoTo failed
    Set win = New F93_ScenePanel
    win.Bind doc
    ProbePanelSilent = win.Probe(keyword)
done:
    On Error Resume Next
    If Not win Is Nothing Then Unload win
    Exit Function
failed:
    ProbePanelSilent = "ERR|code=FORM|msg=" & Err.Description
    Resume done
End Function

Private Sub Reject(ByVal code As String, ByVal detail As String)
    Err.Raise vbObjectError + 930, "F93." & code, detail
End Sub

Private Function Failure(ByVal src As String, ByVal detail As String) As String
    If Left$(src, 4) = "F93." Then
        src = Mid$(src, 5)
    Else
        src = "CATIA_" & phase
    End If
    Failure = "ERR|code=" & src & "|msg=" & Replace(detail, "|", "/")
End Function

Private Function Attr(ByVal node As Object, ByVal field As String) As String
    Dim v As Variant
    v = node.getAttribute(field)
    If Not IsNull(v) Then Attr = CStr(v)
End Function

Private Function Catalog(ByVal doc As Object, ByRef rec As Object) As Object
    Dim model As Object, root As Object, raw As String
    If Not IsPartActive(doc) Then Reject "DOCUMENT", U("8BF7 6FC0 6D3B 539F 6765 7684 0020 0043 0041 0054 0050 0061 0072 0074 FF0C 6216 5237 65B0 9762 677F 3002")
    Set model = CreateObject("Msxml2.DOMDocument.6.0")
    model.async = False
    model.resolveExternals = False
    model.setProperty "ProhibitDTD", True
    Dim cached As Object
    Set rec = Nothing
    If Not sessions Is Nothing Then
        For Each cached In sessions
            If cached("part") Is doc.Part Then
                If cached.Exists("record") Then
                    On Error Resume Next
                    Err.Clear
                    Set rec = cached("record")
                    If Right$("\" & rec.Name, Len(PARAM) + 1) <> "\" & PARAM Then Set rec = Nothing
                    If Err.Number <> 0 Then Set rec = Nothing
                    Err.Clear
                    On Error GoTo 0
                End If
                Exit For
            End If
        Next
    End If
    If rec Is Nothing Then
        On Error Resume Next
        Set rec = doc.Part.Parameters.Item(PARAM)
        Err.Clear
        On Error GoTo 0
    End If
    If rec Is Nothing Then
        raw = "<BodyScenes version='1' active='' backup='' previous=''/>"
    Else
        raw = rec.Value
    End If
    If Not model.loadXML(raw) Then Reject "XML", U("65E0 6CD5 8BFB 53D6 6587 6863 5185 7684 573A 666F 76EE 5F55 3002")
    Set root = model.documentElement
    If root.nodeName <> "BodyScenes" Or Attr(root, "version") <> "1" Then Reject "VERSION", U("573A 666F 53C2 6570 51B2 7A81 6216 7248 672C 4E0D 5339 914D 3002")
    Set Catalog = root
End Function

Private Function SessionFor(ByVal doc As Object, ByVal root As Object) As Object
    Dim st As Object, openDoc As Object, i As Long, alive As Boolean, history As Collection
    If sessions Is Nothing Then Set sessions = New Collection
    For i = sessions.Count To 1 Step -1
        Set st = sessions(i)
        If st("part") Is doc.Part Then
            Set SessionFor = st
        Else
            alive = False
            For Each openDoc In CATIA.Documents
                If TypeName(openDoc) = "PartDocument" Then
                    If st("part") Is openDoc.Part Then alive = True: Exit For
                End If
            Next
            If Not alive Then sessions.Remove i
        End If
    Next
    If Not SessionFor Is Nothing Then Exit Function
    Set st = CreateObject("Scripting.Dictionary")
    Set history = New Collection
    st.Add "part", doc.Part
    st.Add "history", history
    st.Add "active", Attr(root, "active")
    st.Add "legacy", (Len(Attr(root, "backup")) > 0)
    st.Add "lastMs", -1
    st.Add "lastAction", ""
    sessions.Add st
    Set SessionFor = st
End Function

Private Function FindScene(ByVal root As Object, ByVal ident As String) As Object
    Dim n As Object
    If Len(ident) = 0 Then Exit Function
    For Each n In root.selectNodes("scene")
        If Attr(n, "key") = ident Then Set FindScene = n: Exit Function
        If StrComp(Attr(n, "name"), ident, vbTextCompare) = 0 Then Set FindScene = n
    Next
End Function

Public Function ListScenesSilent(ByVal doc As Object) As String
    Dim rec As Object, root As Object, st As Object, raw As Long, history As Collection
    On Error GoTo failed
    Set root = Catalog(doc, rec)
    Set st = SessionFor(doc, root)
    If Not rec Is Nothing Then Set st("record") = rec
    Set history = st("history")
    raw = doc.Part.Bodies.Count
    ' Derived fields live only in this private DOM. Opening a panel never loads a selection set.
    root.setAttribute "document", doc.Name
    root.setAttribute "bodyCount", CStr(raw)
    If Attr(root, "rawCount") <> CStr(raw) Then root.setAttribute "topCount", "?"
    root.setAttribute "sceneCount", CStr(root.selectNodes("scene").Length)
    root.setAttribute "undoDepth", CStr(history.Count)
    root.setAttribute "canLegacy", CStr(st("legacy"))
    root.setAttribute "active", CStr(st("active"))
    root.setAttribute "elapsedMs", CStr(st("lastMs"))
    root.setAttribute "lastAction", CStr(st("lastAction"))
    ListScenesSilent = root.XML
    Exit Function
failed:
    ListScenesSilent = Failure(Err.source, Err.Description)
End Function

Private Function FreshKey() As String
    FreshKey = "BodyScene_" & Replace(CreateObject("Scripting.FileSystemObject").GetTempName, ".", "_")
End Function

Private Function HasSet(ByVal sets As Object, ByVal key As String) As Boolean
    ' B33 returns success for a missing key. Give CATIA an initialized SAFEARRAY.
    Dim names() As Variant, v As Variant
    If Len(key) = 0 Then Exit Function
    ReDim names(0)
    sets.GetListOfSelectionSet names
    For Each v In names
        If CStr(v) = key Then HasSet = True: Exit Function
    Next
End Function

Private Function ProbeSet(ByVal sel As Object, ByVal sets As Object, ByVal key As String) As Long
    phase = "PREFLIGHT"
    sel.Clear
    If Not HasSet(sets, key) Then Reject "SET_MISSING", U("627E 4E0D 5230 573A 666F 9009 62E9 96C6 FF0C 663E 9690 672A 66F4 6539 3002") & key
    sets.PutSelectionSetIntoCSO key
    ' An existing singleton after a deletion can be invisible to the HSO buffer.
    If sel.Count2 = 0 And Not CATIA.HSOSynchronized Then
        CATIA.HSOSynchronized = True
        sel.Clear
        sets.PutSelectionSetIntoCSO key
        CATIA.HSOSynchronized = False
    End If
    ProbeSet = sel.Count2
    sel.Clear
End Function

Private Sub Query(ByVal sel As Object, ByVal expr As String)
    sel.Clear
    searches = searches + 1
    sel.Search expr
End Sub

Private Sub Paint(ByVal sel As Object, ByVal flag As Long)
    If sel.Count2 = 0 Then Exit Sub
    writes = writes + 1
    sel.VisProperties.SetShow flag
End Sub

Private Sub PaintSet(ByVal sel As Object, ByVal sets As Object, ByVal key As String, ByVal expected As Long)
    phase = "TARGET"
    sel.Clear
    sets.PutSelectionSetIntoCSO key
    If sel.Count2 <> expected Then
        CATIA.HSOSynchronized = True
        sel.Clear
        sets.PutSelectionSetIntoCSO key
        CATIA.HSOSynchronized = False
    End If
    If sel.Count2 <> expected Then Reject "SET_CHANGED", U("573A 666F 6210 5458 5DF2 53D8 5316 FF0C 8BF7 5237 65B0 3002")
    Paint sel, 0
End Sub

Private Function Snapshot(ByVal sel As Object, ByVal total As Long, ByVal active As String) As Object
    Dim snap As Object, n As Long, mode As String, members As New Collection, i As Long
    Set snap = CreateObject("Scripting.Dictionary")
    n = sel.Count2
    If n = 0 Then
        mode = "ALL_HIDDEN"
    ElseIf n = total Then
        mode = "ALL_SHOWN"
    Else
        If n > total Then Reject "SCOPE", U("641C 7D22 8303 56F4 8D85 51FA 5F53 524D 96F6 4EF6 FF0C 5DF2 505C 6B62 3002")
        mode = "SHOW_LIST"
        If n > total - n Then
            mode = "HIDE_LIST"
            Query sel, HIDDEN
            If sel.Count2 <> total - n Then Reject "SCOPE", U("663E 9690 6570 91CF 4E0D 4E00 81F4 FF0C 5DF2 505C 6B62 3002")
        End If
        For i = 1 To sel.Count2
            members.Add sel.Item2(i).Value
            copied = copied + 1
        Next
        If mode = "HIDE_LIST" Then Query sel, SHOWN
    End If
    snap.Add "mode", mode
    snap.Add "items", members
    snap.Add "active", active
    snap.Add "count", n
    snap.Add "total", total
    Set Snapshot = snap
End Function

Private Sub Fill(ByVal sel As Object, ByVal items As Collection)
    Dim item As Object
    sel.Clear
    For Each item In items
        sel.Add item
        adds = adds + 1
    Next
End Sub

Private Sub Restore(ByVal sel As Object, ByVal snap As Object, ByVal total As Long)
    Dim items As Collection, invert As Boolean
    If total <> snap("total") Then Reject "STALE", U("5B9E 4F53 6570 91CF 5DF2 53D8 66F4 FF0C 8BF7 91CD 65B0 5207 6362 573A 666F 6216 6E05 7A7A 56DE 9000 8BB0 5F55 3002")
    Set items = snap("items")
    invert = (snap("mode") = "ALL_SHOWN" Or snap("mode") = "HIDE_LIST")
    If invert Then
        Query sel, HIDDEN
        Paint sel, 0
    Else
        Query sel, SHOWN
        Paint sel, 1
    End If
    If items.Count Then
        Fill sel, items
        Paint sel, IIf(invert, 1, 0)
    End If
End Sub

Private Function OwnerBody(ByVal item As Object) As Object
    On Error GoTo done
    Dim i As Long
    For i = 1 To 32
        Select Case TypeName(item)
            Case "Body": Set OwnerBody = item: Exit Function
            Case "Part", "PartDocument", "Application", "Product": Exit Function
        End Select
        Set item = item.Parent
    Next
done:
End Function

Private Function SelectedBodies(ByVal sel As Object) As Collection
    Dim result As New Collection, i As Long, b As Object, op As Object, child As Object
    Dim seen As Object, parents As Object, j As Long, candidates As New Collection, nested As Boolean
    Set seen = CreateObject("Scripting.Dictionary")
    For i = 1 To sel.Count2
        Set b = OwnerBody(sel.Item2(i).Value)
        If Not b Is Nothing Then
            candidates.Add b
            If b.InBooleanOperation Then nested = True
        End If
    Next
    ' The COM parent of an absorbed Body is Bodies, not its Boolean feature.
    If nested Then
        Set parents = CreateObject("Scripting.Dictionary")
        Query sel, BOOLEANS
        For j = 1 To sel.Count2
            Set op = sel.Item2(j).Value
            Set child = op.Body
            If Not parents.Exists(child) Then parents.Add child, OwnerBody(op)
        Next
    End If
    For Each b In candidates
        For j = 1 To 64
            If Not b.InBooleanOperation Then Exit For
            If Not parents.Exists(b) Then Reject "OWNER", U("627E 4E0D 5230 5E03 5C14 7236 5B9E 4F53 FF0C 8BF7 76F4 63A5 9009 62E9 9876 5C42 0020 0042 006F 0064 0079 3002")
            Set b = parents(b)
        Next
        If b.InBooleanOperation Then Reject "OWNER", U("65E0 6CD5 8BC6 522B 9876 5C42 0020 0042 006F 0064 0079 3002")
        If Not seen.Exists(b) Then
            seen.Add b, True
            result.Add b
        End If
    Next
    If result.Count = 0 Then Reject "NO_BODY", U("8BF7 5148 5728 5F53 524D 96F6 4EF6 4E2D 9009 62E9 0020 0042 006F 0064 0079 0020 6216 5176 5185 90E8 7279 5F81 3002")
    Set SelectedBodies = result
End Function

Private Function CaptureSet(ByVal sel As Object, ByVal sets As Object, ByVal root As Object, _
                            ByVal raw As Long, ByRef fresh As String) As Long
    Dim i As Long, name As String
    phase = "CAPTURE"
    Query sel, SHOWN
    For i = sel.Count2 To 1 Step -1
        If sel.Item2(i).Value.InBooleanOperation Then sel.Remove2 i
    Next
    CaptureSet = sel.Count2
    ' Synchronize the edited Selection buffer once before the persistent CSO transfer.
    CATIA.HSOSynchronized = True
    name = FreshKey()
    sets.CreateSelectionSet name
    fresh = name
    If sel.Count2 > 0 Then sets.AddCSOIntoSelectionSet name
    sel.Clear
    CATIA.HSOSynchronized = False
    If ProbeSet(sel, sets, name) <> CaptureSet Then Reject "CAPTURE", U("9009 62E9 96C6 5199 5165 540E 6570 91CF 4E0D 4E00 81F4 3002")
    ' Count operation nodes, never walk bodies. The read-only panel consumes this cache.
    Query sel, BOOLEANS
    root.setAttribute "rawCount", CStr(raw)
    root.setAttribute "topCount", CStr(raw - sel.Count2)
    sel.Clear
End Function

Private Sub EditCatalog(ByVal doc As Object, ByVal root As Object, ByVal rec As Object, _
        ByVal st As Object, ByVal scene As Object, ByVal action As String, ByVal label As String, _
        ByVal sel As Object, ByVal sets As Object, ByRef key As String, ByRef n As Long)
    Dim item As Object, fresh As String, obsolete As String, active As String, oldXml As String
    Dim committed As Boolean, src As String, msg As String, xml As String, attempted As Boolean
    On Error GoTo failed
    active = st("active")
    If Not rec Is Nothing Then oldXml = rec.Value
    If action = "new" Or action = "rename" Then
        label = Trim$(label)
        If Len(label) = 0 Then Reject "NAME", U("8BF7 8F93 5165 573A 666F 540D 79F0 3002")
        For Each item In root.selectNodes("scene")
            If Attr(item, "key") <> key And StrComp(Attr(item, "name"), label, vbTextCompare) = 0 Then _
                Reject "DUPLICATE", U("8FD9 4E2A 573A 666F 540D 79F0 5DF2 88AB 4F7F 7528 3002")
        Next
    End If
    Select Case action
        Case "new", "update"
            n = CaptureSet(sel, sets, root, doc.Part.Bodies.Count, fresh)
            If action = "new" Then
                Set scene = root.ownerDocument.createElement("scene")
                key = FreshKey()
                scene.setAttribute "key", key
                scene.setAttribute "name", label
                root.appendChild scene
            Else
                obsolete = Attr(scene, "set")
            End If
            scene.setAttribute "set", fresh
            scene.setAttribute "count", CStr(n)
            active = key
        Case "rename"
            scene.setAttribute "name", label
        Case "delete"
            obsolete = Attr(scene, "set")
            root.removeChild scene
            If active = key Then active = ""
            If Attr(root, "previous") = key Then root.setAttribute "previous", ""
    End Select
    phase = "PERSIST"
    root.setAttribute "active", active
    xml = root.ownerDocument.XML
    If Not IsPartActive(doc) Then Reject "DOCUMENT", U("6D3B 52A8 96F6 4EF6 5DF2 6539 53D8 3002")
    attempted = True
    If rec Is Nothing Then
        Set rec = doc.Part.Parameters.CreateString(PARAM, xml)
    Else
        rec.Value = xml
    End If
    If rec.Value <> xml Then Reject "PERSIST", U("76EE 5F55 56DE 8BFB 4E0D 4E00 81F4 3002")
    committed = True
    Set st("record") = rec
    st("active") = active
    If obsolete <> "" And obsolete <> Attr(root, "backup") Then
        For Each item In root.selectNodes("scene")
            If Attr(item, "set") = obsolete Then Exit Sub
        Next
        If HasSet(sets, obsolete) Then sets.DeleteSelectionSet obsolete
    End If
    Exit Sub
failed:
    src = Err.source: msg = Err.Description
    On Error Resume Next
    Err.Clear
    If committed Then
        msg = U("76EE 5F55 5DF2 4FDD 5B58 FF0C 6E05 7406 65E7 9009 62E9 96C6 5931 8D25 3002") & obsolete & " " & msg
    Else
        If attempted And Not rec Is Nothing Then
            If oldXml <> "" Then
                rec.Value = oldXml
            Else
                doc.Part.Parameters.Remove PARAM
            End If
        End If
        If Err.Number = 0 And Len(fresh) Then sets.DeleteSelectionSet fresh
        If Err.Number <> 0 Then msg = msg & U("0020 8BF7 6838 67E5 53C2 6570 548C 9009 62E9 96C6 3002") & fresh
    End If
    On Error GoTo 0
    Err.Raise vbObjectError + 931, src, msg
End Sub

Public Function RunSceneActionSilent(ByVal doc As Object, ByVal action As String, ByVal keyOrName As String, ByVal label As String) As String
    Dim start As Double, rec As Object, root As Object, st As Object, scene As Object, sel As Object, sets As Object
    Dim history As Collection, picked As Collection, snap As Object, n As Long, total As Long, key As String, target As String
    Dim hso As Boolean, redraw As Boolean, locked As Boolean, changing As Boolean, touched As Boolean, legacy As Boolean
    Dim ans As String, updateView As Boolean, ms As Long, mode As String, cleanup As String, view As Object
    If busy Then RunSceneActionSilent = "ERR|code=BUSY|msg=" & U("6B63 5728 64CD 4F5C FF0C 8BF7 7A0D 540E 91CD 8BD5 3002"): Exit Function
    On Error GoTo failed
    busy = True
    start = ClockMs()
    loops = 0: reads = 0: writes = 0: copied = 0: adds = 0: searches = 0
    phase = "INIT": n = -1
    action = LCase$(Trim$(action))
    Set root = Catalog(doc, rec)
    Set st = SessionFor(doc, root)
    If Not rec Is Nothing Then Set st("record") = rec
    Set history = st("history")
    total = doc.Part.Bodies.Count
    Set sel = doc.Selection
    hso = CATIA.HSOSynchronized
    redraw = CATIA.RefreshDisplay
    locked = True
    CATIA.HSOSynchronized = False
    CATIA.RefreshDisplay = False
    Select Case action
        Case "switch", "rename", "delete", "update"
            Set scene = FindScene(root, keyOrName)
            If scene Is Nothing Then Reject "SCENE", U("8BF7 5148 9009 62E9 5DF2 6709 573A 666F 3002")
            key = Attr(scene, "key")
        Case "new"
            If label = "" Then label = keyOrName
        Case "back", "isolate_selected", "show_all", "hide_all", "verify_locks", "reset_undo"
        Case Else: Reject "ACTION", U("672A 77E5 64CD 4F5C 3002")
    End Select
    Select Case action
        Case "new", "update", "rename", "delete"
            Set sets = doc.Product.GetItem(SETS_ID)
            touched = (action = "new" Or action = "update")
            EditCatalog doc, root, rec, st, scene, action, label, sel, sets, key, n
        Case "switch", "back"
            touched = True
            updateView = True
            If action = "back" And history.Count > 0 Then
                Set snap = history(history.Count)
                mode = snap("mode")
                Restore sel, snap, total
                n = snap("count")
                If mode = "ALL_SHOWN" And Attr(root, "rawCount") = CStr(total) Then n = CLng(Attr(root, "topCount"))
                key = snap("active")
                history.Remove history.Count
            Else
                legacy = (action = "back")
                If legacy Then
                    If Not st("legacy") Then Reject "NO_UNDO", U("5F53 524D 96F6 4EF6 6CA1 6709 53EF 56DE 9000 7684 8BB0 5F55 3002")
                    target = Attr(root, "backup")
                    key = Attr(root, "previous")
                Else
                    target = Attr(scene, "set")
                End If
                Set sets = doc.Product.GetItem(SETS_ID)
                n = ProbeSet(sel, sets, target)
                phase = "SNAPSHOT"
                Query sel, SHOWN
                Set snap = Snapshot(sel, total, st("active"))
                mode = snap("mode")
                changing = True
                Paint sel, 1
                PaintSet sel, sets, target, n
                changing = False
                If legacy Then
                    st("legacy") = False
                Else
                    history.Add snap
                    If history.Count > LIMIT Then history.Remove 1
                End If
            End If
            st("active") = key
        Case "show_all", "hide_all", "isolate_selected"
            If action = "isolate_selected" Then Set picked = SelectedBodies(sel)
            touched = True: updateView = True
            If action = "show_all" Then
                Query sel, HIDDEN
                Paint sel, 0
                n = total
                If Attr(root, "rawCount") = CStr(total) Then n = CLng(Attr(root, "topCount"))
            Else
                Query sel, SHOWN
                Paint sel, 1
                n = 0
                If action = "isolate_selected" Then
                    Fill sel, picked
                    n = sel.Count2
                    Paint sel, 0
                End If
            End If
        Case "reset_undo"
            Set history = New Collection
            Set st("history") = history
            st("legacy") = False
        Case "verify_locks"
            If CATIA.HSOSynchronized Or CATIA.RefreshDisplay Then Reject "LOCK", U("65E0 6CD5 5173 95ED 5237 65B0 3002")
    End Select
    ans = "OK|action=" & action & "|key=" & key & "|undoDepth=" & history.Count & "|snapshot=" & mode
finish:
    On Error Resume Next
    Err.Clear
    If touched Then sel.Clear
    If Err.Number Then cleanup = Err.Description: Err.Clear
    If locked Then
        CATIA.HSOSynchronized = hso
        If Err.Number Then cleanup = cleanup & Err.Description: Err.Clear
        CATIA.RefreshDisplay = redraw
        If Err.Number Then cleanup = cleanup & Err.Description: Err.Clear
        If CATIA.HSOSynchronized <> hso Or CATIA.RefreshDisplay <> redraw Then cleanup = cleanup & U("5237 65B0 72B6 6001 672A 6062 590D 3002")
    End If
    If updateView And writes > 0 Then
        If CATIA.Windows.Count > 0 Then
            Set view = CATIA.ActiveWindow.ActiveViewer
            view.Update
        End If
    End If
    If Err.Number Then cleanup = cleanup & Err.Description: Err.Clear
    If Len(cleanup) Then ans = "ERR|code=CLEANUP|msg=" & cleanup & "|result=" & ans
    ms = CLng(ClockMs() - start)
    If Left$(ans, 3) = "OK|" Then
        st("lastMs") = ms
        st("lastAction") = action
    End If
    RunSceneActionSilent = ans & "|elapsedMs=" & ms & "|partBodyLoops=" & loops & "|getShowCalls=" & reads & _
        "|setShowCalls=" & writes & "|shownCount=" & n & "|snapshotItems=" & copied & "|selAdds=" & adds & "|searches=" & searches
    busy = False
    Exit Function
failed:
    ans = Failure(Err.source, Err.Description)
    If changing Then
        On Error Resume Next
        Err.Clear
        Restore sel, snap, total
        If Err.Number Then
            ans = ans & "|rollback=FAILED|" & Err.Description
        Else
            ans = ans & "|rollback=OK"
        End If
    End If
    Resume finish
End Function

' Reference implementation and independent readback for the TEMP-only benchmark.
' This section is never called by the UI or production action dispatcher.
Private Function BaselineStep(ByVal doc As Object, ByVal sets As Object, ByVal target As String, ByRef backup As String) As String
    Dim sel As Object, bodies As Object, b As Object, member As Object, i As Long, flag As Long
    Dim visible As New Collection, members As New Collection, old As String, found As Boolean, nextKey As String
    Set sel = doc.Selection: Set bodies = doc.Part.Bodies
    For i = 1 To bodies.Count
        loops = loops + 1
        Set b = bodies.Item(i)
        sel.Clear
        sel.Add b
        reads = reads + 1
        If sel.VisProperties.GetShow(flag) <> 0 Then Reject "READ", b.Name
        If flag = 0 Then visible.Add b
    Next
    sel.Clear
    nextKey = FreshKey()
    sets.CreateSelectionSet nextKey
    old = backup: backup = nextKey
    For Each b In visible
        sel.Add b
    Next
    If visible.Count Then sets.AddCSOIntoSelectionSet backup
    sel.Clear
    sets.PutSelectionSetIntoCSO target
    For i = 1 To sel.Count2
        Set member = sel.Item2(i).Value
        If TypeName(member) = "Body" Then members.Add member
    Next
    sel.Clear
    For i = 1 To bodies.Count
        loops = loops + 1
        Set b = bodies.Item(i)
        found = False
        For Each member In members
            If member Is b Then found = True: Exit For
        Next
        sel.Add b
        writes = writes + 1
        If found Then
            sel.VisProperties.SetShow 0
        Else
            sel.VisProperties.SetShow 1
        End If
        sel.Clear
    Next
    If old <> "" Then sets.DeleteSelectionSet old
    BaselineStep = CStr(members.Count)
End Function

Private Function ReadFlags(ByVal doc As Object) As String
    Dim b As Object, sel As Object, flag As Long
    Set sel = doc.Selection
    sel.Clear
    For Each b In doc.Part.Bodies
        sel.Add b
        reads = reads + 1
        If sel.VisProperties.GetShow(flag) <> 0 Then Reject "READ", b.Name
        ReadFlags = ReadFlags & CStr(flag)
        sel.Clear
    Next
End Function

Private Function DecimalMs(ByVal value As Double) As String
    DecimalMs = Replace(Format$(value, "0.000"), ",", ".")
End Function

Public Function BenchmarkCompareSilent(ByVal doc As Object, ByVal keyA As String, ByVal keyB As String, ByVal rounds As Long) As String
    Dim root As Object, rec As Object, sets As Object, sel As Object, node As Object, keys(1) As String, targets(1) As String
    Dim i As Long, j As Long, side As Long, start As Double, spent As Double, sums(1) As Double, times(1) As String
    Dim masks() As String, old As String, result As String, ans As String, allowed As String, guard As Boolean
    Dim hso As Boolean, redraw As Boolean, fs As Object
    On Error GoTo failed
    Set root = Catalog(doc, rec)
    Set fs = CreateObject("Scripting.FileSystemObject")
    allowed = LCase$(fs.GetAbsolutePathName(Environ$("TEMP")) & "\")
    If Left$(LCase$(doc.FullName), Len(allowed)) <> allowed Then Reject "TEMP", U("4EC5 5141 8BB8 5728 4E34 65F6 76EE 5F55 7684 6D4B 8BD5 526F 672C 4E0A 538B 6D4B 3002")
    If rounds < 1 Or rounds > 100 Then Reject "ROUNDS", "1..100"
    Set sets = doc.Product.GetItem(SETS_ID)
    Set sel = doc.Selection
    keys(0) = keyA: keys(1) = keyB
    For i = 0 To 1
        Set node = FindScene(root, keys(i))
        If node Is Nothing Then Reject "SCENE", keys(i)
        targets(i) = Attr(node, "set")
        ProbeSet sel, sets, targets(i)
    Next
    hso = CATIA.HSOSynchronized: redraw = CATIA.RefreshDisplay: guard = True
    CATIA.HSOSynchronized = True: CATIA.RefreshDisplay = True
    ReDim masks(1 To rounds * 2)
    For j = 0 To 1
        result = RunSceneActionSilent(doc, "switch", keyA, "")
        If Left$(result, 3) <> "OK|" Then Reject "WARMUP", result
        If j = 0 Then
            ' Seed a disposable previous backup so every timed legacy step deletes one.
            sel.Clear
            sets.PutSelectionSetIntoCSO targets(0)
            old = FreshKey()
            sets.CreateSelectionSet old
            If sel.Count2 Then sets.AddCSOIntoSelectionSet old
            sel.Clear
        End If
        For i = 1 To rounds * 2
            loops = 0: reads = 0: writes = 0
            side = i Mod 2
            start = ClockMs()
            If j = 0 Then
                result = BaselineStep(doc, sets, targets(side), old)
            Else
                result = RunSceneActionSilent(doc, "switch", keys(side), "")
            End If
            spent = ClockMs() - start
            If j = 0 Then
                If reads <> doc.Part.Bodies.Count Or writes <> reads Or loops <> 2 * reads Then Reject "BASELINE", "counter"
            ElseIf reads <> 0 Or loops <> 0 Or writes > 2 Or adds <> 0 Then
                Reject "FAST_PATH", "counter"
            End If
            If Left$(result, 4) = "ERR|" Then Reject "BENCH", result
            sums(j) = sums(j) + spent
            If i > 1 Then times(j) = times(j) & ","
            times(j) = times(j) & DecimalMs(spent)
            CATIA.HSOSynchronized = False
            CATIA.RefreshDisplay = False
            If j = 0 Then
                masks(i) = ReadFlags(doc)
            ElseIf ReadFlags(doc) <> masks(i) Then
                Reject "MISMATCH", CStr(i)
            End If
            CATIA.HSOSynchronized = True
            CATIA.RefreshDisplay = True
        Next
        If old <> "" Then sets.DeleteSelectionSet old: old = ""
    Next
    ans = "OK|rounds=" & rounds & "|legacyMs=" & DecimalMs(sums(0)) & "|f93Ms=" & DecimalMs(sums(1)) & _
          "|speedup=" & DecimalMs(sums(0) / sums(1)) & "|legacySteps=" & times(0) & "|f93Steps=" & times(1) & _
          "|matched=" & rounds * 2 & "|checkedPerStep=" & Len(masks(1))
finish:
    On Error Resume Next
    If old <> "" Then sets.DeleteSelectionSet old
    If guard Then
        sel.Clear
        CATIA.HSOSynchronized = hso
        CATIA.RefreshDisplay = redraw
    End If
    BenchmarkCompareSilent = ans
    Exit Function
failed:
    ans = Failure(Err.source, Err.Description)
    Resume finish
End Function
