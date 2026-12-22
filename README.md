# Web Cek Voucher Reseller

Panel web ringan untuk reseller hotspot MikroTik. Project ini mengubah alur BotRH menjadi dashboard web berbahasa Indonesia untuk mengecek status voucher dan memutus sesi hotspot yang masih aktif.

![Preview dashboard](docs/dashboard-preview.svg)

## Fitur

- Login reseller.
- Cek status voucher aktif, offline, belum dipakai, kedaluwarsa, atau tidak ditemukan.
- Kartu detail voucher berisi profil, uptime, upload, download, IP, MAC, waktu aktif, dan masa berlaku.
- Putus sesi hotspot aktif dengan konfirmasi.
- Kredensial RouterOS hanya disimpan di environment variable backend.
- Mode demo untuk mencoba alur tanpa router.

## Stack

- Flask dan Jinja untuk backend serta halaman web.
- `librouteros` untuk koneksi API MikroTik.
- Tailwind CSS sebagai fondasi stylesheet lokal.
- CSS komponen lokal dan JavaScript ringan untuk interaksi dashboard.

## Menjalankan project

```bash
cd botrh-voucher-web
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install
npm run build:css
python app.py
```

Buka `http://127.0.0.1:5050`.

## Akun demo

Atur `DEMO_MODE=true` di `.env`, lalu gunakan:

- Username `reseller`
- Password `demo123`

Voucher demo yang tersedia:

- `DEMO_ACTIVE`
- `DEMO_OFFLINE`
- `DEMO_NEW`
- `DEMO_EXPIRED`

## Hubungkan ke MikroTik

Salin `.env.example` menjadi `.env`, lalu isi host, port API, username, dan password router. Gunakan akun MikroTik khusus aplikasi dengan permission `read` dan `write`.

```env
DEMO_MODE=false
ROUTER_HOST=192.168.88.1
ROUTER_PORT=8728
ROUTER_USERNAME=web-voucher
ROUTER_PASSWORD=ganti-password
WEB_USERNAME=reseller
WEB_PASSWORD=ganti-password
WEB_SECRET_KEY=ganti-secret-key
```

Backend membaca `/ip/hotspot/active/print`, `/ip/hotspot/user/print`, dan `/system/script/print`. Aksi putus sesi menjalankan `/ip/hotspot/active/remove` berdasarkan `.id` sesi yang ditemukan.

## Build stylesheet

Setelah mengubah `static/tailwind.css`, jalankan:

```bash
npm run build:css
```
