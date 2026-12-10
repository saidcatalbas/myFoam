# Opens the manuals in Microsoft Word (hidden), fills the table of contents, saves them and, with -Pdf, writes a
# PDF next to each document.
#   powershell -ExecutionPolicy Bypass -File tools\manual\finish_docx.ps1 -Pdf docs\manual\*.docx
# Word works on a copy in %TEMP% (cloud-synced folders such as OneDrive or Google Drive can hold a fresh file while
# uploading, and Word then saves silently read-only); the results are copied back. One Word instance per document:
# on some machines a second document in the same instance keeps the old table of contents.
[CmdletBinding(PositionalBinding = $false)]   # positional arguments are files, never a switch
param(
    [switch]$Pdf,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Files
)
$ErrorActionPreference = 'Stop'
$work = Join-Path ([IO.Path]::GetTempPath()) ('myfoam-manual-' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $work | Out-Null
try {
    foreach ($pattern in $Files) {
        foreach ($f in (Resolve-Path $pattern)) {
            $src = [string]$f.Path
            $tmp = Join-Path $work ([IO.Path]::GetFileName($src))
            Copy-Item -LiteralPath $src -Destination $tmp -Force
            $tmpPdf = [IO.Path]::ChangeExtension($tmp, '.pdf')
            $word = New-Object -ComObject Word.Application
            $word.Visible = $false
            $word.DisplayAlerts = 0
            try {
                # ConfirmConversions=false, ReadOnly=false, AddToRecentFiles=false
                $doc = $word.Documents.Open($tmp, $false, $false, $false)
                if ($doc.ReadOnly) { throw "read-only: $tmp" }
                for ($i = 1; $i -le $doc.TablesOfContents.Count; $i++) { $doc.TablesOfContents.Item($i).Update() }
                $doc.Fields.Update() | Out-Null
                for ($i = 1; $i -le $doc.TablesOfContents.Count; $i++) { $doc.TablesOfContents.Item($i).UpdatePageNumbers() }
                $doc.Save()
                Write-Host "updated: $src"
                if ($Pdf) {
                    # OutputFileName, ExportFormat=17 (PDF), OpenAfterExport, OptimizeFor=0 (print), Range=0 (all), From, To,
                    # Item=0 (content), IncludeDocProps, KeepIRM, CreateBookmarks=1 (headings), DocStructureTags,
                    # BitmapMissingFonts, UseISO19005_1
                    $doc.ExportAsFixedFormat($tmpPdf, 17, $false, 0, 0, 1, 1, 0, $true, $true, 1, $true, $true, $false)
                    Write-Host "pdf: $tmpPdf"
                }
                $doc.Close(0)
            } finally {
                $word.Quit()
                [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word)
            }
            Copy-Item -LiteralPath $tmp -Destination $src -Force
            if ($Pdf) { Copy-Item -LiteralPath $tmpPdf -Destination ([IO.Path]::ChangeExtension($src, '.pdf')) -Force }
        }
    }
} finally {
    Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
}
