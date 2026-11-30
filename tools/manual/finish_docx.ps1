# Opens the manuals in Microsoft Word (hidden), fills the table of contents and saves them.
#   powershell -ExecutionPolicy Bypass -File tools\manual\finish_docx.ps1 docs\manual\*.docx
# Tip: work on a copy outside cloud-synced folders (OneDrive/Google Drive may hold the file while uploading),
# then copy it back. PDF export is optional (-PdfDir); on some machines Word blocks on it.
[CmdletBinding(PositionalBinding = $false)]   # positional arguments are files, never -PdfDir
param(
    [string]$PdfDir = '',
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Files
)
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    foreach ($pattern in $Files) {
        foreach ($f in (Resolve-Path $pattern)) {
            # ConfirmConversions=false, ReadOnly=false, AddToRecentFiles=false
            $doc = $word.Documents.Open([string]$f.Path, $false, $false, $false)
            if ($doc.ReadOnly) { Write-Warning "salt okunur açıldı (dosya kilitli?): $($f.Path)" }
            for ($i = 1; $i -le $doc.TablesOfContents.Count; $i++) { $doc.TablesOfContents.Item($i).Update() }
            $doc.Save()
            Write-Host "güncellendi: $($f.Path)"
            if ($PdfDir) {
                New-Item -ItemType Directory -Force $PdfDir | Out-Null
                $doc.ExportAsFixedFormat((Join-Path $PdfDir ([IO.Path]::GetFileNameWithoutExtension($f.Path) + '.pdf')), 17)
            }
            $doc.Close(0)
        }
    }
} finally {
    $word.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word)
}
