# TCloud

TCloud is a premium, lightweight Flask-based cloud storage platform optimized for AWS and low-resource environments. It leverages SQLite for metadata and uses Telegram MTProto (via Telethon) as the storage backend, providing virtually unlimited private storage without local disk overhead.

**Created and maintained by [Alok](https://github.com/alok22-creator)**

---

## 🚀 Key Features

- **MTProto Streaming**: Direct browser-to-Telegram streaming for both uploads and downloads. No staging files or RAM spikes.
- **Modern UI/UX**: Premium dark-mode dashboard inspired by Google Drive and Discord, featuring glassmorphism and smooth animations.
- **Multi-User Architecture**: Isolated accounts with private storage chats, quotas, and granular role management.
- **Owner System**: Dedicated owner role with unrestricted access and system-level protection.
- **Admin Command Center**: Complete oversight of users, files, storage analytics, and Telegram session management.
- **AWS Optimized**: Specifically tuned for `t3.micro` instances with Gunicorn/Gevent for high concurrency.
- **Zero Local Footprint**: File payloads are never stored on the application server.

## 📁 Project Structure

```text
app.py                # Entry point
config.py             # Configuration system
gunicorn_config.py    # Production server config
picloud/              # Core application package
  blueprints/         # Route handlers (Auth, Files, Admin)
  services/           # Business logic (Telegram, Quota, Audit)
  utils/              # Helpers (Security, Captcha)
templates/            # Jinja2 templates (TCloud UI)
static/               # Assets (CSS, JS, Images)
deploy/               # Production configs (Nginx, Systemd)
```

## 🛠️ Telegram MTProto Setup

1. Create a Telegram app at `https://my.telegram.org`.
2. Copy `api_id` and `api_hash` into `.env`.
3. Set `TELEGRAM_STORAGE_CHAT=me` for initial setup.
4. Access the **Admin Dashboard** to authorize the system owner session (Phone + Code + 2FA).

## 💻 Local Development

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your credentials
python database\init_db.py --admin-email admin@example.com --admin-username admin
python database\migrate.py
python app.py
```

## ☁️ AWS EC2 Deployment

TCloud is designed for Ubuntu Server on AWS.

1. **Clone & Setup**:
   ```bash
   git clone https://github.com/alok22-creator/Tstorage.git
   cd Tstorage
   ./setup.sh # Or manual pip install
   ```

2. **Nginx & Systemd**:
   Use the templates in `deploy/` to configure your reverse proxy and service manager.

3. **Performance Tip**:
   On a `t3.micro`, ensure you have a 2GB swap file enabled to handle bursts during concurrent Telegram operations.

## ⚖️ License & Attribution

Created by **Alok**.
GitHub: [alok22-creator](https://github.com/alok22-creator)

TCloud is open-source. Please maintain attribution when distributing.
