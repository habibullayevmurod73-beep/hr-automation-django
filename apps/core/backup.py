"""Ma'lumotlar bazasi va fayllarni (media) zaxiralash va tiklash.

Zaxira — bitta .zip fayl: `db.sqlite3` (bazaning izchil nusxasi), `media/` (yuklangan shablonlar va yaratilgan hujjatlar),
`manifest.json` (sana, tur, yozuvlar soni). Har kuni avtomatik olinadi; tashqaridan yuklangan zaxira orqali ma'lumotlar
to'liq tiklanadi (joriy holat tiklashdan oldin alohida «pre-restore» zaxiraga saqlanadi)."""

import io
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

MANIFEST = 'manifest.json'
DB_NAME_IN_ZIP = 'db.sqlite3'
NAME_RE = re.compile(r'^hr_backup_(auto|manual|pre-restore)_\d{8}_\d{6}\.zip$')
KEEP_AUTO = 30
_lock = threading.Lock()


class BackupError(Exception):
    pass


def backup_dir() -> Path:
    d = Path(getattr(settings, 'BACKUP_DIR', Path(settings.BASE_DIR) / 'backups' / 'auto'))
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    db = settings.DATABASES['default']
    if 'sqlite3' not in db['ENGINE']:
        raise BackupError("Avtomatik zaxira hozircha faqat SQLite uchun ishlaydi (PostgreSQL uchun pg_dump ishlating).")
    return Path(db['NAME'])


def _count_rows(conn, table):
    try:
        return conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    except sqlite3.Error:
        return None


def create_backup(kind: str = 'manual', dest_dir=None) -> Path:
    """Zaxira .zip faylini yaratadi va yo'lini qaytaradi."""
    assert kind in ('auto', 'manual', 'pre-restore')
    dest = Path(dest_dir) if dest_dir else backup_dir()
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    final = dest / f'hr_backup_{kind}_{stamp}.zip'
    with _lock, tempfile.TemporaryDirectory() as tmp:
        tmp_db = Path(tmp) / DB_NAME_IN_ZIP
        src = sqlite3.connect(str(db_path()))
        try:
            dst = sqlite3.connect(str(tmp_db))
            try:
                src.backup(dst)                       # ishlab turgan baza uchun ham izchil nusxa
            finally:
                dst.close()
            conn = sqlite3.connect(str(tmp_db))
            counts = {t: _count_rows(conn, t) for t in ('employees_employee', 'orders_order', 'orders_contract')}
            conn.close()
        finally:
            src.close()
        manifest = {
            'app': 'hr-yordamchisi', 'created': datetime.now().isoformat(timespec='seconds'), 'kind': kind,
            'engine': 'sqlite3', 'counts': counts,
        }
        part = final.with_suffix('.zip.part')
        with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, DB_NAME_IN_ZIP)
            zf.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
            media = Path(settings.MEDIA_ROOT)
            if media.exists():
                for root, _dirs, files in os.walk(media):
                    for f in files:
                        full = Path(root) / f
                        zf.write(full, 'media/' + full.relative_to(media).as_posix())
        part.replace(final)
    if kind == 'auto':
        prune()
    logger.info("Zaxira nusxa yaratildi: %s", final)
    return final


def list_backups():
    """Zaxiralar ro'yxati (yangisi birinchi): [{'name','kind','size','created','path'}]."""
    items = []
    for p in backup_dir().glob('hr_backup_*.zip'):
        m = NAME_RE.match(p.name)
        if not m:
            continue
        st = p.stat()
        items.append({'name': p.name, 'kind': m.group(1), 'size': st.st_size,
                      'created': datetime.fromtimestamp(st.st_mtime), 'path': p})
    return sorted(items, key=lambda x: x['created'], reverse=True)


def prune(keep: int = KEEP_AUTO):
    """Avtomatik zaxiralardan eng so'nggi `keep` tasini qoldiradi (qo'lda olinganlarga tegmaydi)."""
    autos = [b for b in list_backups() if b['kind'] == 'auto']
    for old in autos[keep:]:
        try:
            old['path'].unlink()
        except OSError:
            logger.warning("Eski zaxirani o'chirib bo'lmadi: %s", old['path'])


def has_backup_today() -> bool:
    today = datetime.now().strftime('%Y%m%d')
    return any(b['kind'] == 'auto' and b['name'].split('_')[3] == today for b in list_backups())


def ensure_daily_backup() -> bool:
    """Bugun avtomatik zaxira olinmagan bo'lsa — oladi. Olingan bo'lsa True."""
    try:
        if has_backup_today():
            return False
        create_backup('auto')
        return True
    except Exception:
        logger.exception("Kunlik avtomatik zaxira olinmadi")
        return False


def _validate_zip(zf: zipfile.ZipFile):
    names = zf.namelist()
    if DB_NAME_IN_ZIP not in names or MANIFEST not in names:
        raise BackupError("Bu HR Yordamchisi zaxira fayli emas (db.sqlite3 yoki manifest.json topilmadi).")
    for n in names:
        if n.startswith('/') or '..' in Path(n).parts or ':' in n:
            raise BackupError("Zaxira faylida xavfli fayl yo'li bor — tiklash to'xtatildi.")
    try:
        manifest = json.loads(zf.read(MANIFEST).decode('utf-8'))
    except ValueError:
        raise BackupError("manifest.json o'qilmadi.")
    if manifest.get('app') != 'hr-yordamchisi':
        raise BackupError("Bu boshqa dastur zaxirasi.")
    return manifest


def restore_backup(zip_source) -> dict:
    """Zaxira .zip faylidan bazani va fayllarni tiklaydi. `zip_source` — yo'l yoki fayl obyekti.
    Joriy holat avval 'pre-restore' zaxiraga saqlanadi. Natija haqida qisqa ma'lumot qaytaradi."""
    from django.core.management import call_command
    from django.db import connections

    with zipfile.ZipFile(zip_source) as zf:
        manifest = _validate_zip(zf)
        with tempfile.TemporaryDirectory() as tmp:
            new_db = Path(tmp) / DB_NAME_IN_ZIP
            with zf.open(DB_NAME_IN_ZIP) as src, open(new_db, 'wb') as out:
                shutil.copyfileobj(src, out)
            check = sqlite3.connect(str(new_db))
            try:
                if check.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise BackupError("Zaxiradagi baza buzilgan (integrity_check xato berdi).")
                tables = {r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'employees_employee' not in tables:
                    raise BackupError("Zaxirada xodimlar jadvali yo'q — bu to'g'ri zaxira emas.")
            finally:
                check.close()

            safety = create_backup('pre-restore')            # xato bo'lsa orqaga qaytish uchun
            connections.close_all()
            src = sqlite3.connect(str(new_db))
            dst = sqlite3.connect(str(db_path()))
            try:
                src.backup(dst)                             # joriy bazaning ustiga to'liq yozadi
            finally:
                src.close()
                dst.close()

        media_root = Path(settings.MEDIA_ROOT)
        restored_files = 0
        for member in zf.namelist():
            if not member.startswith('media/') or member.endswith('/'):
                continue
            target = (media_root / member[len('media/'):]).resolve()
            if media_root.resolve() not in target.parents:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src_f, open(target, 'wb') as out_f:
                shutil.copyfileobj(src_f, out_f)
            restored_files += 1

    connections.close_all()
    call_command('migrate', interactive=False, verbosity=0)      # eski zaxira bo'lsa — yangi tuzilishga keltiriladi
    from apps.core.translit import reset_script_cache
    reset_script_cache()
    return {'manifest': manifest, 'files': restored_files, 'safety_backup': safety.name}
