# وضعیت مدل اصلی تشخیص - شکاف artifact و کنترل fail-closed

تاریخ بررسی: 2026-12-16

## یافته فنی

مسیر اصلی تشخیص در `DiagnosticPredictor` به یک artifact مستقل از مدل‌های پژوهشی نیاز دارد. در پیکربندی قبلی، registry نسخه `v3` را به‌عنوان production-locked معرفی می‌کرد، اما فایل مدل متناظر در `data/models` وجود نداشت و checksum و شناسه پروتکل اعتبارسنجی نیز خالی بودند.

مدل‌های موجود زیر:

- `data/models/qpcr_curve/`: طبقه‌بند amplification و تخمین‌گر Ct پژوهشی
- `data/models/hiv_standard/`: تخمین‌گر رقت استاندارد HIV

این دو artifact جایگزین مدل اصلی تشخیص نیستند و نباید برای تولید نتیجه مثبت/منفی بیماری به‌جای آن استفاده شوند.

## مرزبندی داده عمومی

مجموعه عمومی qPCR-amp-call از داده‌های TaqMan Array Card برای برچسب‌گذاری amplification استفاده می‌کند. فیلد `truth` در این مجموعه، وضعیت amplification را نشان می‌دهد؛ معادل برچسب بیماری یا نتیجه مرجع بالینی نیست. بنابراین استفاده از آن برای آموزش یک طبقه‌بند عمومی بیماری، تغییر معنای برچسب و ایجاد ادعای نادرست خواهد بود.

داده‌های مصنوعی پروژه نیز برای ساخت artifact تشخیصی production استفاده نمی‌شوند.

## تغییرات نرم‌افزاری اعمال‌شده

- رکوردهای placeholder نسخه‌های `v1` و `v3` با معیارهای ظاهراً معتبر از registry فعال حذف شدند؛ registry اکنون نبود مدل production را صریح نشان می‌دهد.
- در محیط staging و production، بارگذاری مدل به ثبت نسخه، وضعیت production/locked یا validated برای نسخه challenger، شناسه پروتکل اعتبارسنجی و checksum معتبر وابسته است.
- checksum فایل مدل هنگام بارگذاری کنترل می‌شود.
- مسیر artifact باید داخل پوشه مدل‌های پیکربندی‌شده باقی بماند؛ مسیرهای خارج از آن رد می‌شوند.
- نبود مدل معتبر، checksum نامنطبق یا وضعیت registry نامعتبر باعث توقف inference می‌شود.
- API اصلی تشخیص در این حالت HTTP 503 برمی‌گرداند.
- fallback مبتنی بر rule فقط در محیط development مجاز است؛ در staging و production به نتیجه تشخیصی تبدیل نمی‌شود.
- مسیر offline نیز در صورت انتخاب backend برابر ONNX، نبود runtime یا artifact لازم را در محیط غیرتوسعه خطا می‌دهد و به مسیر جایگزین ناخواسته تنزل نمی‌کند.

## معیار پذیرش artifact اصلی در آینده

برای فعال‌شدن مدل اصلی در محیط غیرتوسعه، بسته مدل باید حداقل شامل فایل artifact، فهرست featureهای دقیق، نسخه مدل، checksum، شناسه نسخه و وضعیت ثبت‌شده در registry باشد. نسخه production باید با تغییر کنترل‌شده و شناسه پروتکل معتبر به وضعیت production/locked برسد.

تا زمان وجود چنین artifactی، رفتار صحیح سامانه اعلام صریح unavailable است؛ نه تولید خروجی با مدل فرضی، داده مصنوعی یا آستانه rule-based.

- Endpoint readiness now exposes a separate diagnostic_model component. In non-development environments, /health/ready returns HTTP 503 when the main artifact cannot be loaded; development reports this component as not_required.
