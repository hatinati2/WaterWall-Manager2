# انتقال رمزگذاری‌شدهٔ سرویس UDP بین دو سرور

این آموزش مدل `udp.encrypted-forward` را در WaterWall Manager 2 توضیح می‌دهد. برنامه یا کاربر، Datagramهای UDP را به Listener سمت Client روی سرور A می‌فرستد. Manager 2 با WaterWall Core رسمی، هر Datagram را در حالت Datagram رمزگذاری می‌کند، به Listener سمت Server روی سرور B می‌فرستد و سپس آن را به سرویس UDP نهایی روی B تحویل می‌دهد.

این Recipe از زنجیرهٔ ثابت و بررسی‌شدهٔ زیر استفاده می‌کند و گراف دلخواه یا تنظیمات خام Nodeها را در پنل نمی‌پذیرد:

**Client:** `UdpListener → EncryptionClient → UdpConnector`

**Server:** `UdpListener → EncryptionServer → UdpConnector`

## رفتار UDP و محدودیت‌ها

UDP مانند TCP جریان بایتی قابل‌اعتماد نیست. این مدل ترتیب یا تحویل Datagramها را تضمین نمی‌کند و مکانیزم Retransmission، تصحیح فقدان یا مرتب‌سازی اضافه نمی‌کند. خود UDP ممکن است Datagram را از دست بدهد، تکرار کند یا خارج از ترتیب برساند.

EncryptionClient و EncryptionServer در این Recipe از حالت معمول Datagram استفاده می‌کنند؛ هر Datagram به‌صورت یک رکورد رمزگذاری و احراز اصالت‌شده پردازش می‌شود. از `packet-mode` استفاده نمی‌شود؛ آن گزینه برای یک مسیر متفاوت مبتنی بر Packetهای IPv4 است.

اندازهٔ حداکثر دادهٔ هر Datagram در Recipe فعلی به مقدار بررسی‌شدهٔ `max-frame-size` یعنی ۱۶۳۵۶ بایت محدود است. سربار رکورد رمزنگاری جداگانه اضافه می‌شود. Datagram بزرگ‌تر از حد پذیرفته‌شده به‌طور کامل Drop می‌شود؛ Manager 2 آن را به چند Datagram کوچک‌تر تقسیم نمی‌کند. اندازهٔ عملی مناسب برای برنامه را با درنظرگرفتن محدودیت MTU و شبکهٔ واقعی خودتان انتخاب کنید.

این لایهٔ رمزنگاری، TLS نیست و گواهی TLS یا Handshake مرورگر/HTTPS فراهم نمی‌کند.

## راه‌اندازی در پنل

### روی سرور A — سمت Client

1. وارد پنل Manager 2 سرور A شوید و به بخش **New Tunnel** بروید.
2. نقش محلی را **Client** انتخاب کنید.
3. در بخش **Connection handling** گزینهٔ **Encrypted UDP forwarding** را برگزینید.
4. آدرس سرور B را در **Destination server address** وارد کنید؛ این آدرس باید از سرور A قابل دسترسی باشد.
5. برای **WaterWall listener bind address on Server B** یک IP محلی یا wildcard مناسب روی B انتخاب کنید.
6. پورت UDP موردنظر برای Listener انتقال روی B را در **WaterWall listener port on Server B** وارد کنید.
7. در **Final service address** آدرس واقعی سرویس UDP مقصد را وارد کنید که از دید سرور B قابل دسترسی باشد؛ در **Final service port** پورت همان سرویس را بنویسید.
8. برای **Client listener bind address** و **Client listener port** آدرس و پورت ورودی UDP روی A را خودتان انتخاب کنید.
9. روی **Apply & Start on This Server** بزنید.
10. فایل **Download partner package** را دریافت کنید.

### روی سرور B — سمت Server

1. وارد پنل Manager 2 سرور B شوید.
2. از بخش **Import partner package** همان فایل را انتخاب کنید.
3. Manager 2 زوج کامل Client/Server و Recipe را دوباره اعتبارسنجی می‌کند، سمت Server را روی B ذخیره می‌کند و Core محلی را Start می‌کند.

هر دو سمت باید از Recipe **Encrypted UDP forwarding** استفاده کنند. Partner package مدل TCP یا Mux را برای این Recipe Import نکنید.

## معنی آدرس‌ها و پورت‌ها

| ورودی پنل | کاربرد |
| --- | --- |
| **Destination server address** | آدرس سرور B که Client از A به آن Datagram می‌فرستد |
| **WaterWall listener bind address on Server B** | آدرس محلی Bind برای UdpListener روی B |
| **WaterWall listener port on Server B** | پورت UdpListener سمت B؛ پورت UdpConnector سمت Client نیز همین مقدار است |
| **Final service address** | آدرس واقعی سرویس UDP نهایی که از B قابل دسترسی است |
| **Final service port** | پورت UDP سرویس نهایی روی B |
| **Client listener bind address** | آدرس محلی Bind برای UdpListener سمت A |
| **Client listener port** | پورتی که برنامه‌های کاربر Datagramهای UDP را به آن روی A می‌فرستند |

تمام IPها، Bind addressها و پورت‌ها توسط مدیر سرورها انتخاب می‌شوند؛ هیچ مقدار Bind یا پورت عمومی در Recipe قفل نشده است. Listenerهای فعلی با حساب سیستمی محدودشده اجرا می‌شوند، بنابراین پورت‌های Listener باید در بازهٔ ۱۰۲۴ تا ۶۵۵۳۵ باشند. پورت سرویس UDP مقصد می‌تواند از ۱ تا ۶۵۵۳۵ انتخاب شود.

آدرس Bind با آدرس مقصد Connector فرق دارد. مقدارهای wildcard مانند `0.0.0.0` و `::` برای Bind یک Listener معتبرند، اما آدرس مقصد نیستند.

## فایروال و شبکه

Manager 2 هیچ Firewall، NAT، Route، sysctl یا Network Interfaceای را تغییر نمی‌دهد.

- پورت UDP مربوط به WaterWall Listener روی B را فقط برای IP عمومی سرور A مجاز کنید.
- پورت UDP مربوط به Client Listener روی A را فقط برای کاربران یا شبکه‌هایی در دسترس قرار دهید که باید از سرویس استفاده کنند.
- اگر سرویس مقصد روی خود B اجرا می‌شود، از آدرسی استفاده کنید که آن سرویس واقعاً روی آن گوش می‌دهد و از فرایند Core همان سرور قابل دسترسی است.
- پورت پنل مدیریت را از پورت‌های تونل جدا و فقط برای IP مدیریتی مورداعتماد یا VPN خصوصی مجاز کنید.

پنل همچنان با HTTP مستقیم و IP کار می‌کند. HTTP رمز عبور Administrator یا Session cookie را در مسیر شبکه رمزگذاری نمی‌کند؛ مسیر خصوصی URL جایگزین رمزنگاری نیست.

## انتقال Partner package

فایل Partner package شامل Secret مشترک رمزنگاری و هر دو پیکربندی متناظر است. آن را فقط از کانال خصوصی و مورداعتماد، مانند SCP/SSH یا VPN، به سرور B منتقل کنید. فایل را در مخزن عمومی، Issue عمومی یا چت ناامن قرار ندهید.

## تست و شواهد

CI مربوط به Manager 2، باینری رسمی WaterWall Core v1.6.4 را روی Runner موقت اجرا می‌کند و مسیر UDP رمزگذاری‌شده را با سرویس Echo محلی آزمایش می‌کند. تست، Datagram خالی و داده‌های باینری را می‌فرستد و پاسخ هر Datagram را دقیقاً با دادهٔ ارسال‌شده مقایسه می‌کند؛ همچنین Restart و Stop سرویس سمت Server را بررسی می‌کند.

این آزمون روی Loopback یک Runner انجام می‌شود. شواهد اتصال دو VPS مستقل از طریق اینترنت عمومی، رفتار Firewall شرکت ارائه‌دهنده، کیفیت شبکهٔ واقعی، نرخ ازدست‌رفتن Datagramها یا کارایی طولانی‌مدت نیست. پیش از Production، مدل را روی دو میزبان آزمایشی مستقل و شبکه‌ای که خودتان کنترل می‌کنید، با ترافیک کاربردی واقعی بررسی کنید.

## عیب‌یابی

| نشانه | بررسی |
| --- | --- |
| Datagram به سرویس مقصد نمی‌رسد | آدرس و پورت سرویس UDP را از دید B، وضعیت سرویس و دسترسی محلی آن را بررسی کنید. |
| Client نمی‌تواند به Listener سرور B Datagram بفرستد | آدرس مقصد، Bind و پورت UDP انتخابی روی B و Firewall هر دو سرور را بررسی کنید. |
| پاسخ سرویس برنمی‌گردد | بررسی کنید سرویس مقصد به همان جریان UDP پاسخ می‌دهد و مسیر برگشت در شبکه مجاز است. |
| بخشی از Datagramها گم می‌شوند | رفتار ذاتی UDP، ازدحام، MTU، محدودیت اندازه Datagram و Firewall/Provider را بررسی کنید؛ این Recipe تحویل قابل‌اعتماد را اضافه نمی‌کند. |
| Datagram بزرگ عبور نمی‌کند | محدودیت `max-frame-size` را بررسی کنید؛ Datagram بزرگ‌تر در این Recipe تقسیم نمی‌شود. |
| Core فعال است اما برنامه کار نمی‌کند | وضعیت systemd به‌تنهایی عبور داده را ثابت نمی‌کند؛ با ابزار UDP خود برنامه، ارسال و پاسخ Datagramها را جداگانه بررسی کنید. |

برای پشتیبانی فقط گزارش تشخیصی sanitised و شواهد غیرمحرمانه را ارسال کنید. Partner package، Secret رمزنگاری، Session cookie، مسیر خصوصی پنل و JSON خام Core را منتشر نکنید.
