# Publishing an update

There is no API for this. It is done in the dashboard, by the merchant or by an agent driving their browser with their approval.

1. `node scripts/build.mjs --project <dir>` and `node scripts/audit.mjs --project <dir> --local`. Fix what the audit lists. `--local` tests the new build on the live store without uploading anything.
2. Dashboard → تصميم المتجر → **رفع ملفات التصاميم** (`/#/upload-assets`). Upload `<name>.css`, then `<name>.js`. Each upload shows a new `files.easy-orders.net/<number><name>.css|js` link.
3. Download both links and compare them with the local files byte for byte (`curl -s <url> | cmp - dist/<name>.css`). Uploads have been fine so far; this is cheap insurance.
4. `node scripts/headcode.mjs --project <dir> --css <link> --js <link> --label v<n>` and copy `dist/head-code.html`.
5. Dashboard → الإعدادات → **اضافة كود للهيد** (`/#/header-code`). Replace the whole code, press the Save button inside the head-code card, wait for "تم التعديل بنجاح".
6. Wait about 10 seconds, then check in a fresh browser (no cache) that the page links the new files. The audit without `--local` does that across every route.
7. Record the links in `easyorders-theme.json` under `live`, and commit.

Only the CSS changed? Upload only the CSS and swap only its link.

## Rolling back

Put the previous links back in the head code. Old uploads stay online.

## What to tell the merchant

The file links change on every upload, because browsers cache each link for a day. Customers see the change within seconds of saving the head code; returning visitors may need a refresh only if the head code itself is cached (it has not been in practice).
