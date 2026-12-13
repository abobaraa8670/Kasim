#!/usr/bin/env bash
# تحديث pip
python -m pip install --upgrade pip
# تثبيت المتطلبات
pip install -r requirements.txt
# جمع الملفات الثابتة (التصاميم)
python manage.py collectstatic --no-input
# تطبيق تحديثات قاعدة البيانات
python manage.py migrate
python manage.py createsuperuser --noinput || true