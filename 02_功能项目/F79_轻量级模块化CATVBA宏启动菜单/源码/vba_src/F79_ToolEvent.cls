VERSION 1.0 CLASS
BEGIN
  MultiUse = -1
END
Attribute VB_Name = "F79_ToolEvent"
Attribute VB_GlobalNameSpace = False
Attribute VB_Creatable = False
Attribute VB_PredeclaredId = False
Attribute VB_Exposed = False
' Inspired by kantoku-code/CATIA_V5_SimpleMacroMenu (Copyright (c) 2020 kantoku, MIT License)
Option Explicit
Private host As F79_MenuView
Private WithEvents search As MSForms.TextBox
Private WithEvents autoClose As MSForms.CheckBox
Private WithEvents refreshBtn As MSForms.CommandButton
Private WithEvents templateBtn As MSForms.CommandButton
Private WithEvents openBtn As MSForms.CommandButton
Private WithEvents clearBtn As MSForms.CommandButton
Private WithEvents cancelBtn As MSForms.CommandButton

Public Sub Bind(ByVal owner As F79_MenuView)
    Set host = owner
    Set search = owner.Controls("txtSearch")
    Set autoClose = owner.Controls("chkClose")
    Set refreshBtn = owner.Controls("cmdRefresh")
    Set templateBtn = owner.Controls("cmdTemplate")
    Set openBtn = owner.Controls("cmdOpen")
    Set clearBtn = owner.Controls("cmdClear")
    Set cancelBtn = owner.Controls("cmdCancel")
End Sub

Public Sub Detach()
    Set host = Nothing: Set search = Nothing: Set autoClose = Nothing
    Set refreshBtn = Nothing: Set templateBtn = Nothing: Set openBtn = Nothing
    Set clearBtn = Nothing: Set cancelBtn = Nothing
End Sub

Private Sub search_Change()
    host.ApplyFilter CStr(search.Text)
End Sub

Private Sub autoClose_Click()
    host.CloseOnRun = CBool(autoClose.value)
End Sub

Private Sub clearBtn_Click()
    search.Text = ""
    search.SetFocus
End Sub

Private Sub cancelBtn_Click()
    Unload host
End Sub

Private Sub refreshBtn_Click()
    host.ToolAction "refresh"
End Sub

Private Sub templateBtn_Click()
    host.ToolAction "template"
End Sub

Private Sub openBtn_Click()
    host.ToolAction "open"
End Sub
