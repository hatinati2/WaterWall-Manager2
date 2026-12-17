# انتقال رمزگذاری‌شده سرویس TCP بین دو سرور

این آموزش مدل \`tcp.encrypted-forward\` را توضیح می‌دهد. در این سناریو، یک برنامه روی سرور مبدأ به یک پورت محلی وصل می‌شود؛ WaterWall داده را رمزگذاری می‌کند، به سرور مقصد می‌فرستد و از آنجا به سرویس نهایی متصل می‌شود.

> وضعیت Manager 2: نصب‌کننده، پنل و Core رسمی v1.6.4 را یکجا نصب می‌کند و SHA-256 باینری را بررسی می‌کند. Wizard دو فایل متناظر Client و Server تولید می‌کند؛ اما اعمال آن‌ها روی دو endpoint و شروع سرویس تونل از پنل هنوز پیاده‌سازی نشده است. بخش اجرای دستی پایین صفحه فقط برای استفاده مستقل از Manager 2 است.

## ۱. تصویر کلی

**سرور A — سمت Client**

\`\`\`text
Local application
    |
127.0.0.1:1080
    |
TcpListener
    |
EncryptionClient
    |
TcpConnector
    |
Server B:9443
\`\`\`

**سرور B — سمت Server**

\`\`\`text
Server A
    |
0.0.0.0:9443
    |
TcpListener
    |
EncryptionServer
    |
TcpConnector
    |
127.0.0.1:22 (example SSH service)
\`\`\`

در این مثال، سرویس مقصد SSH روی سرور B است. می‌توان آدرس و پورت سرویس دیگری را جایگزین کرد، به شرط آنکه از خود سرور B قابل دسترسی باشد.

## ۲. اطلاعات موردنیاز

پیش از تولید config این اطلاعات را آماده کنید:

| ورودی | نمونه | توضیح |
| --- | --- | --- |
| Local port | \`1080\` | پورتی که برنامه محلی روی سرور A به آن وصل می‌شود |
| Server address | \`203.0.113.10\` | IP عمومی یا hostname سرور B |
| Server port | \`9443\` | پورتی که WaterWall روی سرور B گوش می‌دهد |
| Destination address | \`127.0.0.1\` | آدرس سرویس نهایی از دید سرور B |
| Destination port | \`22\` | پورت سرویس نهایی |

آدرس‌های \`203.0.113.0/24\` در این مثال محدوده مستندسازی هستند و IP واقعی سرور نیستند. IP واقعی خود را وارد کنید.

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
        "port": 9443,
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
        "address": "127.0.0.1",
        "port": 22,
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
        "address": "127.0.0.1",
        "port": 1080,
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
        "port": 9443,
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

در نصب معمول Manager 2، Core همراه پنل نصب شده است و به این مرحله دستی نیاز نیست. برای نصب مستقل Core خارج از Manager 2 از [راهنمای نصب دستی](../installation.md) استفاده کنید.

## ۷. ترتیب راه‌اندازی

۱. ابتدا روی سرور B فایل‌ها و کانفیگ را نصب کنید.

۲. پورت TCP انتخاب‌شده (در این مثال 9443) را در Firewall سرور و پنل ارائه‌دهنده بررسی کنید. در صورت امکان فقط IP عمومی سرور A را مجاز کنید.

۳. WaterWall را روی سرور B اجرا کنید و مطمئن شوید بدون خطای config بالا آمده و روی پورت 9443 گوش می‌دهد.

۴. از سرور A دسترسی TCP به سرور B را آزمایش کنید:

\`\`\`bash
nc -vz SERVER_B_PUBLIC_IP 9443
\`\`\`

این تست فقط دسترسی TCP به listener را بررسی می‌کند؛ موفقیت آن به‌تنهایی handshake رمزنگاری یا سلامت سرویس نهایی را ثابت نمی‌کند.

۵. روی سرور A، WaterWall را اجرا کنید.

۶. از برنامه محلی روی سرور A به پورت محلی تونل وصل شوید. برای نمونه اگر سرویس نهایی SSH روی پورت 22 سرور B است:

\`\`\`bash
ssh -p 1080 USERNAME@127.0.0.1
\`\`\`

در این مرحله باید پاسخ سرویس SSH سرور B را دریافت کنید. موفقیت درخواست واقعی برنامه، شاهد قوی‌تری از صرفاً باز بودن پورت است.

## ۸. عیب‌یابی

| نشانه | بررسی |
| --- | --- |
| سرور B روی 9443 گوش نمی‌دهد | config سمت Server، لاگ Core و پورت bindشده را بررسی کنید. |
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
