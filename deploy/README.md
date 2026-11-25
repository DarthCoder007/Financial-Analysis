# Esvex sunucu kurulumu (Ubuntu 24.04)

> İlk gerçek kurulum: 2026-11-25, Ubuntu 24.04.3, `api.shevodesign.com`. Henüz denenmedi: `update.sh`, veri taşıma, yedekten dönüş.

Gerekenler: root erişimli VDS, alan adı (A kaydı sunucunun IPv4 adresine bakmalı; AAAA yalnızca IPv6 çalışıyorsa).

## İlk kurulum
1. Bilgisayardan: `scp deploy/setup.sh root@SUNUCU:/root/`
2. Sunucuda: `bash /root/setup.sh api.ornek.com`
   İlk çalıştırma bir anahtar yazıp durur. Anahtarı GitHub'da depo > Settings > Deploy keys altına **salt okunur** ekleyin,
   aynı komutu yeniden çalıştırın. (Anahtar eklenmeden kod `git bundle` ile SSH üzerinden `/opt/esvex`'e konabilir; `setup.sh`
   devam eder, `update.sh` için anahtar yine gerekir.)
3. `AUTH_JWT_SECRET` sunucuda kendiliğinden üretilir (`ensure-secrets.sh`; `update.sh` de çalıştırır). Değişirse kimse çıkış yapmaz,
   uygulama yeni token alır.
4. API anahtarları: `nano /etc/esvex/esvex.env`, sonra `systemctl restart esvex`.

## Mevcut verinin taşınması
`dev.db` tek başına kopyalanmaz: son kayıtlar `dev.db-wal` içinde olabilir. Bilgisayarda backend kapalıyken, `backend/` içinde:

```bash
uv run python -c "import sqlite3; s=sqlite3.connect('dev.db'); d=sqlite3.connect('../backups/move.db'); s.backup(d); d.close()"
scp ../backups/move.db root@SUNUCU:/root/move.db
```

Sunucuda (oradaki veritabanının yerine geçer):

```bash
systemctl stop esvex
rm -f /var/lib/esvex/esvex.db-wal /var/lib/esvex/esvex.db-shm
install -o esvex -g esvex -m 600 /root/move.db /var/lib/esvex/esvex.db
systemctl start esvex && bash /opt/esvex/deploy/wait-healthy.sh
rm /root/move.db
```

## İşletim
- `update.sh` Caddy ayarını değiştirmez; `deploy/Caddyfile` değiştiyse `setup.sh`'yi yeniden çalıştırın.
- Hesaplar (ADR 0018) veritabanındadır: yedekler e-posta adreslerini ve şifre özetlerini (Argon2id) içerir, dikkatle saklayın.
- Güncelleme (önce yedek alır): `bash /opt/esvex/deploy/update.sh`
- Günlük: `journalctl -u esvex -f`
- Yedek: her gün 03:30, 14 gün saklanır: `/var/lib/esvex/backups/`. Elle: `systemctl start esvex-backup`
- Yedekler aynı diskte durur; düzenli olarak başka bir yere de kopyalayın: `scp "root@SUNUCU:/var/lib/esvex/backups/*.gz" .`
- Yedekten dönüş: `gunzip -c YEDEK.db.gz > /root/move.db`, sonra yukarıdaki sunucu adımları.
