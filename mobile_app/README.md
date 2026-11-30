# Mobicom — mijozlar uchun mobil ilova (Flutter, Android + iOS)

Mijoz telefon raqami va SMS kod bilan kiradi va Telegram mini app'dagi kabi ishlaydi:
**Asosiy** (aksiya, yangi mahsulotlar, tavsiyalar) · **Katalog** · **Savatcha** (keshbek bilan to‘lash) ·
**Buyurtmalar** · **Profil** (keshbek hamyoni va tarixi). Ikonkalar — Flaticon UIcons (`lib/icons.dart`).

Backend: `backend/mobile_api` (`/api/mobile/v1/...`), mini app bilan bir xil baza, narx, qoldiq, keshbek.

## Ishga tushirish

```sh
cd mobile_app
flutter pub get

# Android emulator (lokal Django 127.0.0.1:8000 -> emulatorda 10.0.2.2:8000)
flutter run

# Boshqa server bilan
flutter run --dart-define=API_BASE=https://mobicomloyalty.uz
```

Release (do‘konlarga):

```sh
flutter build appbundle --release --dart-define=API_BASE=https://mobicomloyalty.uz   # Google Play
flutter build ipa       --release --dart-define=API_BASE=https://mobicomloyalty.uz   # App Store (faqat Mac + Xcode)
```

### iOS
iOS versiyasini faqat **Mac + Xcode** da yig‘ish mumkin: `cd ios && pod install`, keyin Xcode'da
`Runner` → Signing (Apple Developer akkaunt, Bundle ID `uz.mobicom.mobicomApp`).
`Info.plist`: nomi "Mobicom", `NSAllowsLocalNetworking` (faqat lokal http, internet — https).

## Lokal sinov (SMS yubormasdan)
`backend/.env` ga `MOBILE_DEV_OTP=111111` qo‘shing. `DEBUG=True` bo‘lsa SMS yuborilmaydi va shu kod qabul qilinadi.
Production'da `DEBUG=False`, shuning uchun bu rejim u yerda ishlamaydi.
Kirish faqat bazada bor mijozlar uchun (telefon raqami `customers` jadvalida bo‘lishi kerak).

## Serverga chiqarishdan oldin
- `backend/mobile_api/views.py` va `urls.py` dagi o‘zgarishlar serverga qo‘yilishi kerak:
  keshbek (`cart/?use_cashback=1`, `checkout` da `use_cashback` + `idempotency_key`, `loyalty/`) va DEBUG-only test kodi.
- Mehmon rejimi: yangi `backend/mobile_api/guest.py`. Kirmagan foydalanuvchi `categories`, `category-layout`,
  `products`, `products/<id>` ni narxsiz ko‘radi (`price_hidden: true`); savatcha, buyurtma va profil uchun kirish kerak.
- SMS uchun serverdagi `.env` da `ESKIZ_EMAIL` / `ESKIZ_PASSWORD` bo‘lishi kerak (prod'da bor).
- Ilova ikonkasi va splash hozircha standart — brend ikonkasini qo‘shish kerak.
