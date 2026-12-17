# نصب و راه‌اندازی WaterWall Core روی Linux VPS

این آموزش فقط مسیر مستقل و دستی نصب هسته رسمی WaterWall را روی دو سرور Linux توضیح می‌دهد. برای نصب عادی Manager 2 به این مراحل نیازی نیست؛ نصب‌کننده Manager 2، Core نسخه pin‌شده و پنل را در یک فرایند نصب می‌کند. این صفحه برای بازیابی، نصب مستقل یا محیط‌هایی است که Manager 2 در آن‌ها استفاده نمی‌شود.

## ۱. پیش‌نیازها

- دو VPS لینوکسی با دسترسی مدیریتی برای نصب اولیه.
- دسترسی SSH به هر دو VPS.
- دسترسی شبکه از سرور مبدأ به پورت تونل روی سرور مقصد.
- آدرس و پورت سرویسی که قرار است از سمت سرور مقصد در دسترس باشد.
- فایل اجرایی WaterWall متناسب با سیستم‌عامل و معماری CPU هر سرور.

از صفحه رسمی [WaterWall Releases](https://github.com/radkesvat/WaterWall/releases) فایل مناسب را دریافت کنید. نام و نوع فایل هر انتشار ممکن است متفاوت باشد؛ راهنمای همان انتشار را بررسی کنید. برای Linux x64 الزامات CPU، کتابخانه‌های سیستمی و الزامات loader همان build را نیز بخوانید.

## ۲. ساخت پوشه نصب

روی هر دو سرور:

\`\`\`bash
mkdir -p ~/waterwall/configs ~/waterwall/logs ~/waterwall/libs
cd ~/waterwall
\`\`\`

فایل اجرایی دانلودشده را در همین پوشه قرار دهید. اگر فایل فشرده است، ابتدا آن را با ابزار متناسب استخراج کنید. سپس:

\`\`\`bash
chmod +x ./WaterWall
\`\`\`

نام فایل اجرایی را دقیقاً مطابق نام فایل دانلودشده تنظیم کنید. در ادامه فرض شده نام آن \`WaterWall\` است.

## ۳. ساخت فایل اصلی Core

در هر دو سرور فایل \`core.json\` را کنار فایل اجرایی بسازید:

\`\`\`json
{
  "log": {
    "path": "logs/",
    "core": {
      "loglevel": "INFO",
      "file": "core.log",
      "console": true
    },
    "network": {
      "loglevel": "INFO",
      "file": "network.log",
      "console": true
    },
    "dns": {
      "loglevel": "INFO",
      "file": "dns.log",
      "console": true
    },
    "internal": {
      "loglevel": "INFO",
      "file": "internal.log",
      "console": true
    }
  },
  "misc": {
    "workers": 1,
    "ram-profile": "client",
    "mtu": 1500,
    "try-enabling-bbr": false,
    "libs-path": "libs/"
  },
  "dns": {
    "domain-strategy": "prefer-ipv4"
  },
  "configs": [
    "configs/tunnel.json"
  ]
}
\`\`\`

در سروری که نقش سمت Server تونل را دارد، مقدار \`ram-profile\` را بر اساس مستندات Core و منابع همان سرور انتخاب کنید. مقدار \`try-enabling-bbr\` در این نمونه عمداً \`false\` است تا نصب نمونه به‌صورت خودکار تلاش نکند تنظیمات سراسری شبکه سیستم‌عامل را تغییر دهد.

مسیرهای نسبی مانند \`configs/tunnel.json\` و \`logs/\` نسبت به پوشه‌ای محاسبه می‌شوند که WaterWall از آن اجرا شده است. در این آموزش، همیشه از \`~/waterwall\` اجرا می‌کنیم.

## ۴. تست اولیه Core

پیش از ساخت تونل دو سروره، نصب را با یک زنجیره محلی ساده آزمایش کنید. فایل \`configs/tunnel.json\` را موقتاً با نمونه ساده TCP در مستند رسمی جایگزین کنید:

[نمونه رسمی TCP Forward](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/tutorial-part3)

سپس:

\`\`\`bash
cd ~/waterwall
./WaterWall
\`\`\`

در ترمینال دیگری، listener محلی را با پورت تعریف‌شده در فایل نمونه بررسی کنید. پس از تست، Core را با \`Ctrl+C\` متوقف و فایل آزمایشی را با کانفیگ مدل موردنظر جایگزین کنید.

## ۵. اجرای دستی

برای اجرای موقت و مشاهده خروجی مستقیم:

\`\`\`bash
cd ~/waterwall
./WaterWall
\`\`\`

برای انتخاب صریح فایل Core نیز می‌توان از مسیر کامل استفاده کرد:

\`\`\`bash
./WaterWall --config:/path/to/core.json
\`\`\`

این دو دستور نمونه‌اند. نام فایل، مسیر و فایل‌های داخل آرایه \`configs\` باید با ساختار واقعی سرور منطبق باشند.

## ۶. اجرای دائمی با systemd (اختیاری)

برای اجرای دائمی، بهتر است WaterWall را با یک کاربر سیستمی محدود اجرا کنید، نه با root. نمونه زیر برای نصب در \`/opt/waterwall\` است؛ پیش از استفاده، مسیرها و دسترسی‌ها را با نصب واقعی خود تطبیق دهید.

ساخت کاربر و پوشه‌ها:

\`\`\`bash
sudo useradd --system --create-home --home-dir /var/lib/waterwall --shell /usr/sbin/nologin waterwall
sudo install -d -o root -g waterwall -m 0750 /opt/waterwall
sudo install -d -o root -g waterwall -m 0750 /opt/waterwall/configs
sudo install -d -o waterwall -g waterwall -m 0750 /opt/waterwall/logs
sudo install -d -o root -g waterwall -m 0750 /opt/waterwall/libs
\`\`\`

فایل اجرایی و فایل‌های پیکربندی را با مالکیت و مجوز محدود در \`/opt/waterwall\` قرار دهید. فایل‌هایی که حاوی secret هستند نباید برای کاربران غیرمرتبط قابل خواندن باشند. نمونه مجوز فایل:

\`\`\`bash
sudo chown root:waterwall /opt/waterwall/WaterWall
sudo chmod 0750 /opt/waterwall/WaterWall
sudo chown root:waterwall /opt/waterwall/core.json /opt/waterwall/configs/tunnel.json
sudo chmod 0640 /opt/waterwall/core.json /opt/waterwall/configs/tunnel.json
\`\`\`

فایل سرویس \`/etc/systemd/system/waterwall.service\`:

\`\`\`ini
[Unit]
Description=WaterWall Core
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=waterwall
Group=waterwall
WorkingDirectory=/opt/waterwall
ExecStart=/opt/waterwall/WaterWall --config:/opt/waterwall/core.json
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/waterwall/logs

[Install]
WantedBy=multi-user.target
\`\`\`

سرویس را بارگذاری و اجرا کنید:

\`\`\`bash
sudo systemctl daemon-reload
sudo systemctl enable --now waterwall
sudo systemctl status waterwall
\`\`\`

برای مشاهده لاگ systemd:

\`\`\`bash
sudo journalctl -u waterwall -n 100 --no-pager
\`\`\`

همچنین فایل‌های لاگ Core را در \`/opt/waterwall/logs/\` بررسی کنید. اگر Core به مسیر نوشتن دیگری نیاز دارد، آن مسیر را پس از بررسی دقیق به تنظیمات systemd اضافه کنید؛ مجوز کلی و بی‌قیدوشرط برای کل سیستم ندهید.

## ۷. نکات شبکه و امنیت

- برای پورت عمومی تونل، هم Firewall سیستم‌عامل و هم Firewall شرکت VPS باید اتصال ورودی TCP را مجاز بدانند.
- در صورت امکان، پورت ورودی تونل را فقط برای IP سرور مبدأ مجاز کنید.
- listener روی \`127.0.0.1\` فقط اتصال محلی می‌پذیرد؛ listener روی \`0.0.0.0\` روی همه رابط‌های IPv4 گوش می‌دهد.
- پورت‌های کمتر از ۱۰۲۴ ممکن است به دسترسی ویژه نیاز داشته باشند؛ برای شروع از پورت بالاتر استفاده کنید.
- فایل‌های config رمزدار نیستند. فایل‌های حاوی password و private key را در GitHub عمومی یا کانال ناامن قرار ندهید.
- از نصب ناشناس، تغییر Firewall، NAT، Route، sysctl یا Interface بدون بررسی و مجوز صریح خودداری کنید.

## ۸. عیب‌یابی نصب

| مشکل | بررسی |
| --- | --- |
| فایل اجرایی اجرا نمی‌شود | معماری CPU، نسخه سیستم‌عامل، مجوز اجرا و الزامات همان Release را بررسی کنید. |
| \`core.json\` پیدا نمی‌شود | Working directory و مسیر گزینه \`--config\` را بررسی کنید. |
| فایل config پیدا نمی‌شود | مسیرهای آرایه \`configs\` را نسبت به Working directory بررسی کنید. |
| پورت در حال استفاده است | با \`ss -ltnp\` پردازشی را که روی پورت گوش می‌دهد شناسایی کنید. |
| سرور مبدأ وصل نمی‌شود | آدرس listener، Firewall دو سمت، Firewall ارائه‌دهنده و لاگ Core را بررسی کنید. |
| مقصد resolve نمی‌شود | تنظیمات DNS در \`core.json\` و لاگ DNS را بررسی کنید. |
| سرویس systemd بالا نمی‌آید | \`systemctl status waterwall\` و \`journalctl -u waterwall -n 100\` را ببینید. |

برای عیب‌یابی اختصاصی تونل رمزگذاری‌شده، [آموزش مدل TCP](models/tcp-encrypted-forwarding.md) را بخوانید.

## منابع

- [Official installation guide](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/installation)
- [Official configuration and chain tutorial](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/tutorial-part3)
- [WaterWall releases](https://github.com/radkesvat/WaterWall/releases)
