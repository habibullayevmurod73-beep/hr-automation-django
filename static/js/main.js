// HR Yordamchisi - Asosiy JavaScript

document.addEventListener('DOMContentLoaded', function() {
    // 1. Bootstrap Tooltiplarni faollashtirish
    const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.map(function (tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl);
    });

    // 2. Tasdiqlash talab qiluvchi tugmalar (data-confirm)
    document.querySelectorAll('[data-confirm]').forEach(function(element) {
        element.addEventListener('click', function(e) {
            const message = this.getAttribute('data-confirm') || "Ushbu amalni tasdiqlaysizmi?";
            if (!confirm(message)) {
                e.preventDefault();
                return false;
            }
        });
    });

    // 3. Xabarnomalarni (Alerts) avtomatik yashirish (5 soniyadan so'ng)
    setTimeout(function() {
        const alerts = document.querySelectorAll('.alert-dismissible');
        alerts.forEach(function(alert) {
            const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
            if (bsAlert) {
                bsAlert.close();
            }
        });
    }, 5000);
});
