VERSION 1.0 CLASS
BEGIN
  MultiUse = -1
END
Attribute VB_Name = "F33_TolEvents"
Attribute VB_GlobalNameSpace = False
Attribute VB_Creatable = False
Attribute VB_PredeclaredId = False
Attribute VB_Exposed = False
' F33 | v0.1
' Reference: Scibourne23/Vectia-CATIA-Macros
' Copyright (c) 2025 VikramKR232, MIT License (full notice in README.md).
Option Explicit
Private WithEvents btn As MSForms.CommandButton
Private WithEvents combo As MSForms.ComboBox
Private WithEvents tick As MSForms.CheckBox
Private WithEvents opt As MSForms.OptionButton
Private owner As F33_TolView
Private id As String

Public Sub Bind(ByVal parentForm As F33_TolView, ByVal ctl As Object, ByVal kind As String)
    Set owner = parentForm: id = ctl.name
    Select Case kind
        Case "CommandButton": Set btn = ctl
        Case "ComboBox": Set combo = ctl
        Case "CheckBox": Set tick = ctl
        Case "OptionButton": Set opt = ctl
    End Select
End Sub

Public Sub Detach()
    Set owner = Nothing: Set btn = Nothing: Set combo = Nothing
    Set tick = Nothing: Set opt = Nothing
End Sub

Private Sub btn_Click()
    owner.Dispatch id
End Sub

Private Sub combo_Change()
    owner.Dispatch id
End Sub

Private Sub tick_Click()
    owner.Dispatch id
End Sub

Private Sub opt_Click()
    owner.Dispatch id
End Sub
