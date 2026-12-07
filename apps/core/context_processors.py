def company_context(request):
    """Barcha shablonlar uchun tashkilot konteksti (Sozlamalar sahifasidagi CompanySettings'dan)."""
    from apps.core.models import CompanySettings
    cs = CompanySettings.get_settings()
    return {
        'ORG_NAME': cs.org_name,
        'ORG_LEADER_TITLE': cs.org_leader_title,
        'ORG_LOGO_URL': cs.logo.url if cs.logo else '',
    }
