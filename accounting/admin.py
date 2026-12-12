from django.contrib import admin
from .models import Account, JournalEntry, JournalEntryLine

# هذا الكود يجعل تفاصيل القيد تظهر داخل صفحة القيد نفسها
class JournalEntryLineInline(admin.TabularInline):
    model = JournalEntryLine
    extra = 2 # يعرض سطرين فارغين للإدخال

@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    inlines = [JournalEntryLineInline]

admin.site.register(Account)
# سجلنا تفاصيل القيد بشكل منفصل أيضاً لمتابعة كل الحركات
admin.site.register(JournalEntryLine)