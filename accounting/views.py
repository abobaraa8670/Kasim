Get-Clipboard -Raw | Set-Content -Path accounting\views.py -Encoding utf8
Select-String -Path accounting\views.py -Pattern "def dashboard"
git status -s
git add accounting/views.py
git commit -m "Restore complete accounting views including dashboard"
git push origin main
