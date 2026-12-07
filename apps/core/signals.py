"""Audit loglarini avtomatik yozib borish signallari."""

import json
from decimal import Decimal
from django.db.models.signals import post_save, post_delete, pre_save
from django.dispatch import receiver
from django.core.serializers.json import DjangoJSONEncoder
from .models import AuditLog
from .middleware import get_current_user, get_current_ip

# Audit qilinadigan modellar ro'yxati
AUDIT_MODELS = [
    'Employee', 'Employment', 'Department', 'Position', 
    'StaffUnit', 'Order', 'Contract', 'JobDescription', 'DocumentTemplate'
]

def model_to_dict_safe(instance):
    """Model maydonlarini xavfsiz JSON-mos lug'atga o'tkazish."""
    data = {}
    for field in instance._meta.concrete_fields:
        val = getattr(instance, field.name, None)
        if hasattr(val, 'pk'):
            data[field.name] = str(val.pk)
        elif isinstance(val, bool):
            data[field.name] = val
        elif isinstance(val, (int, float)):
            data[field.name] = val
        elif isinstance(val, Decimal):
            data[field.name] = str(val)
        elif val is not None:
            data[field.name] = str(val)
        else:
            data[field.name] = None
    return data

@receiver(pre_save)
def track_pre_save(sender, instance, **kwargs):
    """O'zgarishdan oldingi holatni saqlab turish."""
    model_name = sender.__name__
    if model_name in AUDIT_MODELS and instance.pk:
        try:
            old_instance = sender.all_objects.filter(pk=instance.pk).first() if hasattr(sender, 'all_objects') else sender.objects.filter(pk=instance.pk).first()
            if old_instance:
                instance._pre_save_state = model_to_dict_safe(old_instance)
        except Exception:
            instance._pre_save_state = {}

@receiver(post_save)
def audit_post_save(sender, instance, created, **kwargs):
    """Yaratilganda yoki tahrirlanganda audit logga yozish."""
    model_name = sender.__name__
    if model_name not in AUDIT_MODELS:
        return

    user = get_current_user()
    if user and not getattr(user, 'is_authenticated', False):
        user = None
    elif user and getattr(user, 'pk', None):
        from django.contrib.auth import get_user_model
        UserModel = get_user_model()
        if not UserModel.objects.filter(pk=user.pk).exists():
            user = None
    else:
        user = None

    ip_address = get_current_ip()
    new_state = model_to_dict_safe(instance)

    if created:
        action = 'CREATE'
        changes = {'new': new_state}
    else:
        # Soft delete tekshiruvi
        if getattr(instance, 'is_deleted', False) and not getattr(instance, '_pre_save_state', {}).get('is_deleted', False):
            action = 'DELETE'
        elif not getattr(instance, 'is_deleted', False) and getattr(instance, '_pre_save_state', {}).get('is_deleted', False):
            action = 'RESTORE'
        else:
            action = 'UPDATE'

        old_state = getattr(instance, '_pre_save_state', {})
        diff = {}
        for k, v in new_state.items():
            if k in ['updated_at']:
                continue
            old_v = old_state.get(k)
            if old_v != v:
                diff[k] = {'old': old_v, 'new': v}
        changes = diff

    try:
        AuditLog.objects.create(
            user=user,
            action=action,
            model_name=model_name,
            object_id=str(instance.pk),
            object_repr=str(instance)[:255],
            changes=changes,
            ip_address=ip_address
        )
    except Exception as e:
        # Audit logdagi xatolik asosiy operatsiyani to'xtatib qo'ymasligi kerak
        pass
