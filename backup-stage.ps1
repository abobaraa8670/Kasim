param(
    [Parameter(Mandatory = $true)][string]$Tag,
    [string]$Message = "Stable checkpoint"
)

$ErrorActionPreference = "Stop"

git rev-parse --is-inside-work-tree | Out-Null

$status = git status --porcelain
if ($status) {
    throw "يوجد تعديلات غير مرفوعة أو ملفات غير متتبعة. ارفعها أولاً عبر git add / commit / push."
}

git tag -a $Tag -m $Message
git push origin $Tag

$backupDir = "C:\Backups"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null

$stamp = Get-Date -Format "yyyy-MM-dd_HHmm"
$zipPath = Join-Path $backupDir "Kasim_$stamp_$Tag.zip"
git archive --format=zip --output $zipPath HEAD

Write-Host "تم الحفظ بنجاح:" -ForegroundColor Green
Write-Host "  Tag : $Tag"
Write-Host "  ZIP : $zipPath"
