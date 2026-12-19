from django.contrib.auth.decorators import login_required, user_passes_test


def _is_admin_user(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.is_staff))


@login_required
@user_passes_test(_is_admin_user)
def users_list(request):
    q = (request.GET.get('q') or '').strip()
    users_qs = User.objects.all().order_by('id')
    if q:
        users_qs = users_qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
        )
    return render(request, 'accounting/users_list.html', {
        'users': users_qs,
        'q': q,
    })


@login_required
@user_passes_test(_is_admin_user)
def add_user(request):
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password') or ''
        first_name = (request.POST.get('first_name') or '').strip()
        last_name = (request.POST.get('last_name') or '').strip()
        is_staff = bool(request.POST.get('is_staff'))

        if not username or not password:
            messages.error(request, 'يرجى إدخال اسم المستخدم وكلمة المرور.')
        elif User.objects.filter(username=username).exists():
            messages.error(request, 'اسم المستخدم موجود مسبقاً.')
        else:
            User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                is_staff=is_staff,
            )
            messages.success(request, 'تمت إضافة المستخدم بنجاح.')
            return redirect('users_list')

    return render(request, 'accounting/add_user.html')


@login_required
@user_passes_test(_is_admin_user)
def delete_user(request, user_id):
    target_user = get_object_or_404(User, pk=user_id)
    if request.method == 'POST':
        if target_user.pk == request.user.pk:
            messages.error(request, 'لا يمكنك حذف حسابك الحالي أثناء تسجيل الدخول.')
            return redirect('users_list')
        if target_user.is_superuser and User.objects.filter(is_superuser=True).count() <= 1:
            messages.error(request, 'لا يمكن حذف آخر مدير نظام في البرنامج.')
            return redirect('users_list')
        target_user.delete()
        messages.success(request, 'تم حذف المستخدم بنجاح.')
    return redirect('users_list')