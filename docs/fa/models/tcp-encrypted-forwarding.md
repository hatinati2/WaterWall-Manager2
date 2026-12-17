# انتقال رمزگذاری‌شده سرویس TCP بین دو سرور

این آموزش مدل \`tcp.encrypted-forward\` را توضیح می‌دهد. کاربران یا برنامه‌ها به Listener سمت Client روی سرور مبدأ وصل می‌شوند؛ WaterWall داده را رمزگذاری می‌کند، به Listener سمت Server روی سرور مقصد می‌فرستد و از آنجا به سرویس نهایی متصل می‌شود. آدرس Bind و پورت هر دو Listener و همچنین آدرس و پورت سرویس مقصد قابل انتخاب‌اند.

> وضعیت Manager 2: پنل و Core رسمی v1.6.4 در یک نصب آماده می‌شوند. در پنل سرور اول نقش Client را انتخاب و Apply & Start می‌کنید، سپس Partner package را به پنل سرور دوم منتقل و Import می‌کنید؛ آن پنل سمت Server را اعمال و شروع می‌کند. پنل برای هر سرور کنترل Start/Stop/Restart دارد. این راهنما ابتدا روش سادهٔ پنل و سپس جزئیات دستی را به‌عنوان مسیر پیشرفته نگه می‌دارد. CI یک roundtrip واقعی میان دو پردازش Core مستقل را در loopback runner تأیید کرده است؛ دو VPS واقعی هنوز جداگانه آزمایش نشده‌اند.

## راه‌اندازی ساده با Manager 2

این مسیر عادی و پیشنهادی است؛ لازم نیست بخش‌های JSON و core.json پایین صفحه را دستی انجام دهید.

### روی سرور A (Client)

1. Manager 2 را نصب کنید و وارد پنل همان سرور شوید.
2. در New Tunnel نقش محلی را **Client** انتخاب کنید.
3. آدرس Bind و پورت ورودی کاربران روی A، آدرس عمومی B، آدرس Bind و پورت WaterWall Listener روی B، و آدرس و پورت سرویس نهایی روی B را خودتان وارد کنید. هیچ آدرس یا پورتی از قبل قفل نشده است.
4. روی **Apply & Start on This Server** بزنید. Core سمت Client روی سرور A ذخیره و اجرا می‌شود.
5. روی **Download partner package** بزنید و فایل را دریافت کنید.

### روی سرور B (Server)

1. Manager 2 را روی سرور B نیز نصب کنید و وارد پنل آن شوید.
2. در بخش **Import partner package** همان فایل را انتخاب کنید.
3. پنل Recipe و زوج کامل Client/Server را دوباره اعتبارسنجی می‌کند، فقط پیکربندی Server را روی B اعمال می‌کند و Core را اجرا می‌کند.

پس از این دو مرحله، کاربران به IP سرور A و پورت Client Listener که خودتان انتخاب کرده‌اید متصل می‌شوند. پورت Client Listener و پورت سرویس نهایی روی B می‌توانند یکسان باشند؛ پورت ارتباط WaterWall بین دو سرور مستقل است. وضعیت Core و دکمه‌های **Start / Stop / Restart** در هر پنل فقط سرویس همان سرور را کنترل می‌کنند.

**امنیت بسته:** Partner package شامل Secret مشترک و هر دو پیکربندی است. آن را فقط با SCP/SSH یا شبکهٔ خصوصی مورداعتماد منتقل کنید؛ در GitHub عمومی یا چت ناامن ارسال نکنید.

**شبکه:** Manager 2 به‌صورت خودکار Firewall یا پورت ارائه‌دهنده را تغییر نمی‌دهد. پورت WaterWall Listener سرور B را فقط برای IP سرور A مجاز کنید. پورت Client Listener روی A را برای IPها یا کاربران موردنظر باز کنید. پورت‌های Listener باید 1024 تا 65535 باشند؛ پورت سرویس مقصد می‌تواند پایین‌تر باشد. نصب و اجرا از طریق پنل انجام می‌شود، اما اجازهٔ ترافیک شبکه باید جداگانه و آگاهانه تنظیم شود.

**محدودهٔ شواهد:** CI روی یک runner موقت دو پردازش مستقل Core رسمی v1.6.4 را اجرا کرده، payload باینری را از مسیر رمزگذاری‌شده عبور داده و پاسخ را byte-for-byte مقایسه کرده است. این شاهد اجرای محلی دو Core است، نه تست دو VPS واقعی روی اینترنت.

## ۱. تصویر کلی

**سرور A — ورودی عمومی کاربران و سمت Client**

```text
Public users
    |
SERVER_A_PUBLIC_IP:CLIENT_LISTENER_PORT
    |
TcpListener (Client bind address: CLIENT_LISTEN_BIND_IP)
    |
EncryptionClient
    |
TcpConnector
    |
Server B:WATERWALL_TRANSPORT_PORT
```

**سرور B — ورودی WaterWall و سرویس پروکسی نهایی**

```text
Server A
    |
SERVER_LISTEN_BIND_IP:WATERWALL_TRANSPORT_PORT
    |
TcpListener
    |
EncryptionServer
    |
TcpConnector
    |
DESTINATION_SERVICE_ADDRESS:DESTINATION_SERVICE_PORT
```

در این نمونه، مدیر می‌تواند پورت ورودی کاربران روی A و پورت سرویس نهایی روی B را برابر انتخاب کند. پورت WaterWall transport مستقل است. آدرس Bind هر دو Listener و تمام پورت‌ها توسط مدیر انتخاب می‌شوند؛ مقدارهای این نمودار الزام یا مقدار ثابت محصول نیستند.

## ۲. ورودی‌های فرم و تطبیق دقیق با سورس WaterWall

فرم Manager 2 چهار بخش دارد. نام Node و مسیر تنظیمات زیر همان چیزی است که Recipe در دو فایل config تولید می‌کند. این جدول کمک می‌کند آدرس‌های Bind با مقصدهای Connector اشتباه نشوند.

### ۱. Client / `remote-transport` — `TcpConnector`

| فیلد فرم | نقش در WaterWall | مسیر تنظیمات |
| --- | --- | --- |
| **Destination server address** | آدرس مقصد اتصال خروجی Client؛ باید از سرور Client قابل‌دسترسی باشد | Client / `remote-transport` / `TcpConnector` / `settings.address` |

### ۲. Server B / `remote-entry` — `TcpListener`

| فیلد فرم | نقش در WaterWall | مسیر تنظیمات |
| --- | --- | --- |
| **WaterWall listener bind address on Server B** | آدرسی که Listener سمت Server روی آن منتظر اتصال می‌ماند | Server / `remote-entry` / `TcpListener` / `settings.address` |
| **WaterWall listener port on Server B** | پورت Listener سمت Server؛ پورت مقصد Connector در Client نیز دقیقاً همین مقدار است | Server / `remote-entry` / `TcpListener` / `settings.port` و Client / `remote-transport` / `TcpConnector` / `settings.port` |

### ۳. Server B / `local-service` — `TcpConnector`

| فیلد فرم | نقش در WaterWall | مسیر تنظیمات |
| --- | --- | --- |
| **Final service address** | آدرس واقعی سرویسی که از دید Server B قابل‌دسترسی است | Server / `local-service` / `TcpConnector` / `settings.address` |
| **Final service port** | پورت TCP همان سرویس نهایی | Server / `local-service` / `TcpConnector` / `settings.port` |

### ۴. Client / `local-entry` — `TcpListener`

| فیلد فرم | نقش در WaterWall | مسیر تنظیمات |
| --- | --- | --- |
| **Client listener bind address** | آدرسی که Listener سمت Client برای کاربران یا برنامه‌ها روی آن گوش می‌دهد | Client / `local-entry` / `TcpListener` / `settings.address` |
| **Client listener port** | پورت ورودی کاربران یا برنامه‌ها روی سرور Client | Client / `local-entry` / `TcpListener` / `settings.port` |

### قواعد مهم برای واردکردن مقادیر

- **Destination server address**، آدرس عمومی یا hostname سرور B است؛ این مقدار به Connector سمت Client داده می‌شود.
- پورت WaterWall روی Server B فقط یک‌بار در فرم وارد می‌شود. همان مقدار هم پورت `TcpListener` روی Server B و هم پورت مقصد `TcpConnector` روی Client خواهد بود.
- **WaterWall listener bind address on Server B** و **Client listener bind address** آدرس‌های Bind هستند. می‌توان برای هرکدام wildcard یا IP یک interface محلی را انتخاب کرد.
- **Final service address** از دید Server B تفسیر می‌شود. اگر سرویس روی همان سرور B اجرا می‌شود، از آدرسی استفاده کنید که سرویس روی آن گوش می‌دهد؛ اگر روی میزبان دیگری است، آدرس واقعی و قابل‌دسترسی آن میزبان را وارد کنید.
- `0.0.0.0` و `::` آدرس‌های wildcard برای Listener هستند و مقصد معتبر `TcpConnector` نیستند.
- هیچ آدرس Bind، IP مقصد یا شماره‌پورتی در پنل به یک مقدار ثابت قفل نشده است. Listenerهای این Recipe باید از پورت 1024 تا 65535 استفاده کنند؛ پورت سرویس مقصد می‌تواند از 1 تا 65535 باشد.
- پورت ورودی Client و پورت سرویس نهایی می‌توانند برابر باشند؛ پورت انتقال WaterWall یک پورت جداگانه است.

## ۳. تولید Secret

هر دو سمت باید مقادیر رمزنگاری یکسان داشته باشند. در Recipe فعلی Manager 2، password و salt با مولد تصادفی رمزنگارانه ساخته می‌شوند. اگر config را به‌صورت دستی می‌سازید، یک password تصادفی ۲۴ بایتی را به Base64 و یک salt تصادفی ۱۶ بایتی را به Hex تبدیل کنید؛ همان مقادیر باید در هر دو فایل قرار گیرند.

- Password در حالت عادی Layer 4 با KDF بیش از یک دور، حداکثر ۳۲ بایت UTF-8 است.
- Salt حداکثر ۳۲ بایت است.
- Secret واقعی را در مستندات، GitHub عمومی، پیام خطا یا لاگ قرار ندهید.
- نمونه‌های این صفحه مقدار Secret واقعی ندارند. رشته‌های placeholder را عیناً استفاده نکنید.

## ۴. کانفیگ سرور B

فایل \`configs/tunnel.json\` روی سرور B باید از این الگو پیروی کند. مقدارهای شبکه و placeholderهای رمزنگاری را با مقادیر مخصوص خود جایگزین کنید:

\`\`\`json
{
  "name": "encrypted-tcp-server",
  "author": "waterwall-manager-2",
  "config-version": 1,
  "core-minimum-version": 0,
  "nodes": [
    {
      "name": "remote-entry",
      "type": "TcpListener",
      "settings": {
        "address": "0.0.0.0",
        "port": 30000,
        "nodelay": true
      },
      "next": "decrypt-in"
    },
    {
      "name": "decrypt-in",
      "type": "EncryptionServer",
      "settings": {
        "algorithm": "chacha20-poly1305",
        "password": "REPLACE_WITH_RANDOM_SHARED_PASSWORD",
        "salt": "REPLACE_WITH_RANDOM_SHARED_SALT",
        "kdf-iterations": 20000,
        "max-frame-size": 16356
      },
      "next": "local-service"
    },
    {
      "name": "local-service",
      "type": "TcpConnector",
      "settings": {
        "address": "SERVICE_ADDRESS_REACHABLE_FROM_B",
        "port": 15432,
        "nodelay": true
      }
    }
  ]
}
\`\`\`

اگر سرویس نهایی روی IP یا پورت دیگری است، فقط تنظیمات \`local-service\` را تغییر دهید. پیش از اجرا مطمئن شوید آن سرویس از خود سرور B قابل دسترسی است.

## ۵. کانفیگ سرور A

فایل \`configs/tunnel.json\` روی سرور A:

\`\`\`json
{
  "name": "encrypted-tcp-client",
  "author": "waterwall-manager-2",
  "config-version": 1,
  "core-minimum-version": 0,
  "nodes": [
    {
      "name": "local-entry",
      "type": "TcpListener",
      "settings": {
        "address": "0.0.0.0",
        "port": 15432,
        "nodelay": true
      },
      "next": "encrypt-out"
    },
    {
      "name": "encrypt-out",
      "type": "EncryptionClient",
      "settings": {
        "algorithm": "chacha20-poly1305",
        "password": "REPLACE_WITH_RANDOM_SHARED_PASSWORD",
        "salt": "REPLACE_WITH_RANDOM_SHARED_SALT",
        "kdf-iterations": 20000,
        "max-frame-size": 16356
      },
      "next": "remote-transport"
    },
    {
      "name": "remote-transport",
      "type": "TcpConnector",
      "settings": {
        "address": "SERVER_B_PUBLIC_IP_OR_HOSTNAME",
        "port": 30000,
        "nodelay": true
      }
    }
  ]
}
\`\`\`

مقادیر \`password\`، \`salt\`، \`algorithm\` و \`kdf-iterations\` در هر دو سمت باید یکسان باشند. پورت \`remote-transport\` باید دقیقاً با پورت listener سرور B یکسان باشد.

## ۶. فایل core.json

در هر دو VPS، آرایه \`configs\` در فایل \`core.json\` باید به مسیر فایل tunnel همان سرور اشاره کند:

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

تنظیم \`ram-profile\` را با نقش و ظرفیت همان سرور و مستندات Core تطبیق دهید. مسیرهای نسبی نسبت به Working directory محاسبه می‌شوند.

در نصب معمول Manager 2، Core همراه پنل نصب شده است و به این مرحله دستی نیاز نیست. برای نصب مستقل Core خارج از Manager 2 از [راهنمای نصب دستی](../installation.md) استفاده کنید. در کار عادی Manager 2، روش پنل در ابتدای همین آموزش کافی است.

## ۷. ترتیب راه‌اندازی دستی (مسیر پیشرفته)

۱. مطمئن شوید سرویس پروکسی تلگرام روی سرور B در آدرس مقصد انتخابی و پورت موردنظر گوش می‌دهد. برای بررسی Listener سرویس می‌توانید از `ss -lntp` استفاده کنید.

۲. پورت WaterWall transport انتخاب‌شده روی B را در Firewall سرور و پنل ارائه‌دهنده فقط برای IP عمومی سرور A مجاز کنید.

۳. پورت Client Listener روی A را طبق نیاز کاربران در Firewall باز کنید. چون این Listener عمومی است، سرویس را فقط به‌صورت آگاهانه در معرض اینترنت قرار دهید.

۴. پس از Apply/Import، از سرور A دسترسی TCP به Server B و پورت transport را بررسی کنید:

```bash
nc -vz SERVER_B_PUBLIC_IP WATERWALL_TRANSPORT_PORT
```

این تست فقط دسترسی TCP به listener را بررسی می‌کند؛ موفقیت آن به‌تنهایی handshake رمزنگاری یا سلامت سرویس نهایی را ثابت نمی‌کند.

۵. در پایان، از یک کلاینت واقعی به IP عمومی سرور A و Client listener port متصل شوید و پاسخ پروکسی تلگرام را بررسی کنید. صرف فعال بودن systemd یا باز بودن پورت، عبور ترافیک کاربردی را ثابت نمی‌کند.

## ۸. عیب‌یابی

| نشانه | بررسی |
| --- | --- |
| Listener سرور B فعال نیست | آدرس Bind، پورت transport انتخاب‌شده، config سمت Server و لاگ Core را بررسی کنید. |
| اتصال TCP از A به B برقرار نمی‌شود | IP و پورت، Firewall سیستم‌عامل و Firewall ارائه‌دهنده را بررسی کنید. |
| Core با خطای Node متوقف می‌شود | مطمئن شوید build مورد استفاده شامل \`TcpListener\`، \`TcpConnector\` و دو Node رمزنگاری است. |
| اتصال برقرار می‌شود اما داده رمزگشایی نمی‌شود | password، salt، algorithm و KDF را در دو طرف مقایسه کنید؛ مقادیر نباید متفاوت باشند. |
| تونل برقرار است اما برنامه پاسخ نمی‌دهد | آدرس/پورت مقصد را از خود سرور B بررسی کنید؛ سرویس مقصد باید فعال و قابل دسترسی باشد. |
| پس از راه‌اندازی مجدد کار نمی‌کند | وضعیت systemd، Working directory، مجوز فایل‌ها و مسیرهای نسبی را بررسی کنید. |

برای جمع‌آوری اطلاعات، زمان خطا، نسخه Core، شناسه درخواست (در صورت وجود) و کد خطا را یادداشت کنید. فایل config واقعی حاوی Secret را برای پشتیبانی نفرستید. از تب Logs & Diagnostics در پنل Preview، گزارش sanitised را کپی یا دانلود کنید. ارسال واقعی به مقصد پشتیبانی هنوز خودکار نیست.

## ۹. محدودیت‌های مهم

- این روش از AEAD record encryption در WaterWall استفاده می‌کند؛ **TLS نیست** و certificate handshake یا ظاهر HTTPS فراهم نمی‌کند.
- طبق مستند رسمی Core، حالت TCP stream به‌صورت مستقل replay یک رکورد معتبر قبلی را تشخیص نمی‌دهد. برای کاربردهایی که تازگی داده یا replay rejection لازم دارند، این محدودیت مهم است.
- پورت سمت Server باید از شبکه مبدأ قابل دسترسی باشد.
- این Recipe هیچ Firewall، NAT، Route، sysctl یا Network Interface را تغییر نمی‌دهد.
- موفقیت تولید config یا باز بودن پورت، اثبات عبور ترافیک کاربردی نیست. باید یک درخواست واقعی به سرویس نهایی انجام شود.
- هر دو config حاوی Secret مشترک هستند؛ آن‌ها را خصوصی نگه دارید.

## منابع فنی

- [Official WaterWall — EncryptionClient](https://radkesvat.github.io/WaterWall-Docs/docs/noderefs/EncryptionClient)
- [Official WaterWall — EncryptionServer](https://radkesvat.github.io/WaterWall-Docs/docs/noderefs/EncryptionServer)
- [Official WaterWall — TCP two-server tutorial](https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/tutorial-part3)
- [Manager 2 Recipe specification](../../../docs/recipes/TCP-ENCRYPTED-FORWARDING.md)
