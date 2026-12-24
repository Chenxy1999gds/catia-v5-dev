Attribute VB_Name = "F79_Tool_DocInfo"
' Inspired by kantoku-code/CATIA_V5_SimpleMacroMenu (Copyright (c) 2020 kantoku, MIT License)
' {Gp:51} {Ep:CATMain} {Caption:\u6587\u6863\u4E0E\u73AF\u5883\u8BCA\u65AD}
' {ControlTipText:\u67E5\u770B\u5F53\u524D CATIA \u6587\u6863\u7C7B\u578B\u3001\u8DEF\u5F84\u4E0E\u7ED3\u6784\u7EDF\u8BA1}
' {DocTypes:All} {BackColor:#D2F2E9} {Order:10}
Option Explicit

Public Sub CATMain()
    MsgBox Replace(GetDocInfoSilent(), "|", vbCrLf), vbInformation, U("6587 6863 4E0E 73AF 5883 8BCA 65AD")
End Sub

Public Function GetDocInfoSilent() As String
    On Error GoTo failed
    Dim doc As Object, s As String
    s = "CATIA V5 B" & CATIA.SystemConfiguration.Release & " SP" & CATIA.SystemConfiguration.ServicePack
    If CATIA.Documents.Count = 0 Then GetDocInfoSilent = s & "|" & U("5F53 524D 6CA1 6709 6D3B 52A8 6587 6863"): Exit Function
    Set doc = CATIA.ActiveDocument
    s = s & "|" & U("540D 79F0") & "=" & doc.Name & "|" & U("7C7B 578B") & "=" & TypeName(doc) & "|" & U("8DEF 5F84") & "=" & doc.FullName
    Select Case TypeName(doc)
        Case "PartDocument"
            s = s & "|" & U("4E3B 5B9E 4F53 7279 5F81") & "=" & doc.Part.MainBody.Shapes.Count & "|" & U("51E0 4F55 96C6") & "=" & doc.Part.HybridBodies.Count
        Case "ProductDocument"
            s = s & "|" & U("76F4 63A5 5B50 9879") & "=" & doc.Product.Products.Count
        Case "DrawingDocument"
            s = s & "|" & U("56FE 7EB8 9875 6570") & "=" & doc.Sheets.Count
    End Select
    GetDocInfoSilent = s
    Exit Function
failed:
    GetDocInfoSilent = "ERR|" & U("8BFB 53D6 6587 6863 5931 8D25") & " " & Err.Description
End Function
