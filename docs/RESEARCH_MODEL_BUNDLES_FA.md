# بسته‌بندی مدل‌های پژوهشی برای استقرار محلی و تحویل

این راهنما برای آماده‌سازی artifactهای دو ماژول پژوهشی در مسیرهایی است که API و Docker Compose مصرف می‌کنند. فایل‌های مدل به‌صورت runtime artifact نگهداری می‌شوند و نباید وارد Git شوند.

## پیش‌نیازها

- Python 3.12؛ نسخه XGBoost قفل‌شده در وابستگی آموزش پروژه به Python 3.12 یا بالاتر نیاز دارد.
- نصب پروژه با وابستگی‌های آموزش: `python -m pip install -e ".[dev,training]"`
- وجود artifactهای منبع qPCR در `artifacts/qpcr_curves_public_eval/` شامل manifest و یک جفت classifier/regressor پشتیبانی‌شده.
- وجود artifactهای منبع HIV در `artifacts/hiv_standard/` شامل `model.joblib` و `manifest.json`.

## ساخت بسته‌های runtime

از ریشه مخزن اجرا کنید:

```powershell
python scripts/package_research_models.py --source-root artifacts --output-root data/models --overwrite
```

اسکریپت manifestها و checksum مدل‌ها را از طریق همان loaderهای مورد استفاده API بررسی می‌کند. مدل‌های qPCR در پوشه staging بارگذاری و با نسخه فعال کتابخانه‌ها مجدداً serialize می‌شوند تا وضعیت pickle قدیمی XGBoost به بسته نهایی منتقل نشود. هر دو checksum منبع و خروجی در manifest ثبت می‌شوند. بسته فقط پس از تأیید loader منتشر می‌شود؛ در صورت شکست اعتبارسنجی، بسته قبلی حفظ می‌شود.

خروجی باید شامل این مسیرها باشد:

- `data/models/qpcr_curve/manifest.json` و دو artifact مدل
- `data/models/hiv_standard/manifest.json` و artifact مدل

گزینه `--overwrite` فقط دو پوشه خروجی همین ماژول‌ها را جایگزین می‌کند. مسیرهای منبع و مقصد را پیش از اجرا بررسی کنید؛ از اجرای اسکریپت با مسیر خروجی نامرتبط خودداری کنید.

## پیکربندی API

مقادیر پیش‌فرض تنظیمات محلی:

- `MODEL_PATH=data/models`
- `QPCR_CURVE_MANIFEST_PATH=data/models/qpcr_curve/manifest.json`
- `HIV_STANDARD_MANIFEST_PATH=data/models/hiv_standard/manifest.json`

در Docker Compose این مسیرها به `/data/models` نگاشت شده و پوشه `data` میزبان به کانتینر متصل می‌شود. بنابراین بسته‌های runtime باید پیش از اجرای API روی میزبان در مسیر `data/models` قرار گرفته باشند.

## ردیابی فایل‌های ورودی inference

فایل CSV اصلی هر درخواست معتبر پس از اجرای موفق مدل، بدون تغییر در Object Storage و با کلید content-addressed ذخیره می‌شود:

- مسیر qPCR: research-inference/qpcr-curve/{sha256-prefix}/{sha256}.csv
- مسیر HIV-DILUTION: research-inference/hiv-dilution/{sha256-prefix}/{sha256}.csv
- رویداد audit شامل SHA-256، URI ذخیره‌سازی، اندازه و نام فایل، شناسه ماژول، نسخه preprocessing و checksum مدل است.
- اگر آرشیو فایل در دسترس نباشد، endpoint پاسخ 503 می‌دهد و نتیجه inference را برنمی‌گرداند؛ در محیط غیرتوسعه هیچ fallback محلی مجاز نیست.
## آزمون بسته و API

پس از بسته‌بندی، آزمون‌های قرارداد API و loaderهای هر دو مدل را اجرا کنید:

```powershell
python -m pytest tests/test_research_model_packaging.py tests/test_research_models_api.py tests/test_qpcr_curve_predictor.py tests/test_hiv_dilution_predictor.py -q
```

برای بررسی کامل‌تر:

```powershell
python -m ruff check src tests scripts
python -m pytest tests -q
docker compose config --quiet
```

آزمون یکپارچگی کامل PostgreSQL، Redis، MinIO، API، Celery، مهاجرت چرخش گذرواژه و چرخه backup/restore در Workflow با نام `Infrastructure Integration` تعریف شده است. وضعیت آن را در GitHub Actions مخزن بررسی کنید.

## نکات تحویل

- پوشه‌های runtime زیر `data/models` و فایل‌های `.joblib` محلی هستند و به Git commit نمی‌شوند؛ برای هر محیط مقصد باید بسته‌ها به‌صورت کنترل‌شده منتقل و checksum آن‌ها دوباره بررسی شود.
- فایل‌های مدل را از منبع معتبر همین پروژه بگیرید؛ مدل‌های qPCR و HIV دو ماژول مستقل با schema و preprocessing جداگانه‌اند.
- ماژول QPCR-CURVE خروجی الگوی amplification و Ct اکتشافی می‌دهد؛ `ct_use_permitted=false` باقی می‌ماند.
- ماژول HIV-DILUTION فقط برای ردیف‌های استاندارد رقت با `type=std` است و برای نمونه بیمار یا تخمین بار ویروسی بیمار طراحی نشده است.
- endpointها در `/api/v1/research-models/qpcr-curve` و `/api/v1/research-models/hiv-dilution` قرار دارند و دسترسی آن‌ها به مجوز `ML_MANAGE` نیاز دارد؛ خارج از development، محدودیت platform-admin نیز روی router اعمال می‌شود.
- فایل `.env` و رمزهای محیط مقصد را در بسته قابل اشتراک یا Git قرار ندهید. برای استقرار واقعی، مقادیر یکتای محیط مقصد را از مسیر امن تزریق کنید.
- این بسته‌بندی، آمادگی artifact و مسیر نرم‌افزاری را بررسی می‌کند؛ به‌تنهایی مجوز استفاده تشخیصی یا ادعای اعتبار بالینی ایجاد نمی‌کند.

## ساخت بسته نهایی تحویل RUO

پس از آماده‌بودن هر دو runtime bundle و commit شدن تغییرات توسعه، از ریشه مخزن فرمان زیر بسته قابل انتقال را می‌سازد:

```powershell
python scripts/build_lab_handoff_package.py
```

یا از Make:

```powershell
make handoff-package
```

این فرایند:
1. مخزن را به commit تمیز و مشخص محدود می‌کند و در صورت وجود تغییر commit‌نشده متوقف می‌شود.
2. کنترل preflight نرم‌افزاری را اجرا می‌کند؛ وضعیت `BLOCKED_EXPECTED` برای registry تشخیصی خالی، در صورت حفظ fail-closed، خطا محسوب نمی‌شود.
3. snapshot همان commit را از Git می‌سازد و دو bundle runtime محلی را به آن اضافه می‌کند.
4. فایل منبع commit، راهنمای RUO، گزارش preflight و manifest کامل SHA-256 را در بسته قرار می‌دهد.
5. ZIP و sidecar هش را می‌سازد و verifier موجود را با همان commit مورد انتظار اجرا می‌کند.

خروجی در `artifacts/lab_handoff/` قرار می‌گیرد. پوشه artifacts در Git نادیده گرفته می‌شود و فایل‌های مدل نیز وارد Git نمی‌شوند. بسته فقط زمانی آماده تحویل نرم‌افزاری است که اسکریپت با کد خروجی صفر تمام شود و `package_verification.json` وضعیت PASS داشته باشد. اجرای موفق این فرایند به معنی اعتبارسنجی آزمایشگاهی، مجوز تشخیصی یا ارتقای TRL نیست.
