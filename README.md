# EasyTalk

## YANGI (v5): telefon ilovasi, telefon bilan kirish, onlayn qo'ng'iroq, admin panel

| Sahifa | Manzil |
|---|---|
| **Mobil ilova** (kichik ekran) | `/frontend-v2/` |
| **Admin panel** (video yuklash) | `/frontend-v2/admin.html` |
| Eski demo | `/frontend-v1/` |

**Ilova** (pastda 3 tugma):
- **Onlayn**: ro'yxatdan o'tgan odamga video qo'ng'iroq (WebRTC). Har ikki tomon gapi matnga aylanadi (subtitr), xohlasangiz mos imo videolar ham chiqadi.
- **Oflayn**: kamera qo'l imosini taniydi va ovozda aytadi. Mikrofon tugmasini bossangiz ekran ikkiga bo'linadi: tepada kamera, pastda suhbatdosh gapi va u gapga mos *sizning saqlagan videolaringiz* (video yo'q so'z harf-harf ko'rsatiladi). Bir necha so'zli ibora ("xush kelibsiz") uchun video bo'lsa, o'sha chiqadi.
- **Suhbatlar**: ikkala rejimdagi gaplar matn bo'lib saqlanadi, keyin o'qib chiqish mumkin. Saqlashni ilovada o'chirish mumkin.

**Kirish**: telefon raqam, keyin kod Telegram / SMS / WhatsApp orqali yuboriladi. Kanallar `.env` dagi kalitlarga qarab yoqiladi (`.env.example`).
Kalit yo'q bo'lsa **sinov rejimi**: kod ekranda ko'rinadi (internetga chiqarishdan oldin albatta kanal sozlang).

**Admin panel**: telefondan ochiladi; so'zlar ro'yxati, galereyadan video tanlash yoki kamera bilan yozish, yuklash jarayoni, o'chirish,
yangi so'z/ibora qo'shish, foydalanuvchilar va statistika. Kirish: `.env` dagi `ADMIN_KEY` yoki `ADMIN_PHONES` dagi raqam bilan ilovaga kirish.

### Telefonda ishlatish uchun MUHIM
1. **HTTPS shart.** Telefon brauzeri kamera/mikrofonni faqat `https://` da (yoki `localhost` da) beradi. `http://192.168...` da ishlamaydi.
   Eng oson yo'l: kompyuterda `run.bat` ni yoqib, ikkinchi oynada `cloudflared tunnel --url http://localhost:8000` (bepul) yoki ngrok. U `https://...` manzil beradi, telefonda shuni oching.
   Doimiy ishlashi uchun VPS + domen + Nginx/Caddy (HTTPS).
2. **Bitta jarayon.** Qo'ng'iroq holati xotirada saqlanadi: `uvicorn` ni `--workers` siz ishga tushiring.
3. **TURN server.** Ikki telefon turli mobil tarmoqda bo'lsa, STUN yetmay qolishi mumkin. `ICE_SERVERS` ga TURN (coturn yoki Metered/Twilio) qo'shing.
4. **WS limitlari.** Standart `WS_MAX_CONNECTIONS=6`, `WS_MAX_PER_IP=2` kichik sinov uchun. Ko'p foydalanuvchi bo'lsa oshiring
   (mobil operator ko'p odamni bitta IP qilib ko'rsatishi mumkin). Nutq tanish (Vosk) har foydalanuvchi uchun serverda CPU yeydi.
5. `.env` fayl: `.env.example` ni `.env` ga nusxalab to'ldiring, `run.bat` shuni o'zi o'qiydi.
6. Baza o'zgardi (telefon, kodlar, suhbatlar): ilova ishga tushganda migratsiya o'zi bajariladi, eski ma'lumot saqlanadi.

### Halol cheklovlar
- **Imo tanish hali oddiy**: bir nechta barmoq holati va 28 harf. "Qo'l imosini to'liq tushunadi" degani emas. To'liq imo tili uchun so'zlar bo'yicha ko'p namuna va alohida model kerak.
- Telegram/Eskiz/WhatsApp ulanishlari yozilgan, lekin **haqiqiy kalitlar bilan sinab ko'rilmagan** (kalitlarni kiritganingizda birinchi sinov sizda bo'ladi). Eskiz test hisobida faqat tasdiqlangan matn shabloni ketadi.
- Suhbat **matn** sifatida saqlanadi (audio/video yozib olinmaydi).
- Telefon raqam bilan kirganlarda email/parol yo'q. Eski `/api/users/*` endpointlari hali himoyasiz (pastdagi "Cheklovlar" bo'limiga qarang).
- Oflayn rejimda ovozni gapirtirayotganda mikrofon vaqtincha jim qilinadi (o'zining ovozini qayta "eshitmasligi" uchun).

---

FastAPI backend: foydalanuvchilar, tarjimalar, o'zbekcha nutq -> matn (Vosk),
qo'l imosi -> so'z (mediapipe), matn -> ovoz (gTTS). Jonli rejim (WebSocket),
kesh, rate limiting, loglar, migratsiyalar va testlar bilan.

## Ishga tushirish (Windows)

1. **Python 3.11 yoki 3.12** o'rnating (3.14 da mediapipe/numpy ishlamaydi).
2. Eski `easy-main` papkasidagi **bitta** modelni shu loyihaga nusxalang:
   `model\vosk-model-small-uz-0.22\`  (ichida `am`, `conf`, `graph`, `ivector` bo'lishi kerak).
3. `run.bat` ni ikki marta bosing (birinchi marta kutubxonalarni o'rnatadi).
4. Brauzerda: http://localhost:8000/frontend-v1/ (demo) va http://localhost:8000/docs (API).

Redis shart emas: `REDIS_URL` berilmasa kesh va rate limit xotirada ishlaydi.

## Docker (Redis bilan)

```
docker compose up --build
```
`./model` papkasi kerak. Baza `./data`, loglar `./logs` da saqlanadi.
Diqqat: Docker Desktop kamida 4-6 GB RAM yeydi. 4 GB li kompyuterda kerak emas.

## Papkalar

| Fayl | Vazifa |
|---|---|
| `main.py` | ilova, middleware, migratsiyani ishga tushirish, `/health` |
| `router/ws.py` | **WebSocket**: `/ws/speech`, `/ws/sign` |
| `router/mix.py` | REST: nutq, imo, ovoz |
| `cache.py` | **kesh** (Redis yoki xotira) |
| `security.py` | parol hash, **rate limit**, xavfsizlik headerlari, WS origin |
| `logger.py` | **loglar** (`logs/app.log`, `logs/error.log`) |
| `alembic/` | **migratsiyalar** |
| `tests/` | **pytest** testlari |

## 0. Imo GIF/video va alifbo (yangi)

Ma'lumot manbasi: https://github.com/Mrkomiljon/uzbek-sign-language (2800 landmark namunasi, 28 harf: A-Z, G', O').
Repoda tayyor GIF/video yo'q, shuning uchun harflar shu ma'lumotdan qo'l-skelet rasm/GIF qilib yaratildi
(`python tools/build_sign_media.py`). Haqiqiy foto/video qo'shish uchun `media/README.md` ga qarang.

| Endpoint | Vazifa |
|---|---|
| `GET /api/signs/alphabet` | 28 harf: rasm va GIF manzili |
| `GET /api/signs/lookup?text=...` | har so'z uchun video/GIF (`media/words/`), bo'lmasa harf-harf |
| `GET /api/signs/spell.gif?text=...` | matnni harf-harf ko'rsatuvchi bitta GIF (keshlanadi, 40 belgigacha) |
| `GET /api/signs/words` | `media/words/` dagi so'zlar ro'yxati |

- So'zga video qo'shish: `media/words/salom.mp4` (yoki `.webm`/`.gif`). Kod o'zgartirish shart emas.
- Nutq tanilgach (demo sahifada) imo avtomatik ko'rsatiladi.
- Qo'l -> harf: `/ws/sign` va `/api/mix/recognize/sign` javobiga `letter` (WS da `stable_letter`) qo'shildi.
  Model `sign_data/*.npz` dan birinchi ishlatilganda o'qitiladi (eski `.p` pickle scikit-learn versiyasiga bog'liq, shuning uchun olinmadi).
- Diqqat: o'qitish ma'lumoti bitta shaxs/kameradan, o'z tasdiqlash testida 100% chiqdi, lekin bu real hayotda ham shunday degani emas.
  Boshqa odam va yorug'likda sinab ko'ring. Repoda LICENSE yo'q: tijoriy ishlatishdan oldin muallifdan ruxsat oling.

### Studiya: so'z videolari va o'z namunalaringiz

`http://localhost:8000/frontend-v1/studio.html`

- **So'z videolari:** 62 ta tayyor kundalik so'z ro'yxati (`sign_lang/wordlist.py`). So'zni tanlang, brauzer kamerasida yozing, "Saqlash".
  Fayl `media/words/<so'z>.webm` ga tushadi va demo sahifada darhol ko'rinadi. Ro'yxatga so'z qo'shish uchun `wordlist.py` ni tahrirlang yoki sahifadagi "Boshqa so'z" dan foydalaning.
- **Modelni yaxshilash:** harfni tanlab, qo'lingizda ko'rsating, "Namuna olish" (12 kadr). Namunalar `data/user_samples.jsonl` ga yoziladi,
  model ularni 3 baravar og'irlik bilan qo'shib qayta o'qitadi. Har harf uchun turli burchak/masofada 2-3 marta takrorlang. Kerak: mediapipe (Python 3.12).
- **Himoya:** yozish endpointlari (`POST/DELETE /api/signs/words/{so'z}`, `POST/DELETE /api/signs/samples`) faqat shu kompyuterdan ishlaydi.
  Serverni internetga chiqarsangiz `ADMIN_KEY` o'rnating, studiyada shu kalitni kiriting (`X-Admin-Key`). Kalitsiz proxy ortida yozish yopiq.
- **Harflardan so'z yig'ish:** demo sahifa 6-karta. Jonli imoni yoqib, harfni ~1 soniya ushlang, u matnga qo'shiladi; "Ovozda ayt" va "Imoda ko'rsat" tugmalari bor.

## 1. WebSocket (jonli)

**`/ws/speech`**: klient 16 kHz, mono, 16-bit PCM bo'laklarini (binary, ~200 ms) yuboradi.
Server `{"type":"partial","text":...}` (gap davomida) va `{"type":"final","text":...}` (gap tugaganda) qaytaradi.
Matn buyruqlari: `{"type":"end"}` (qolganini yakunlash), `{"type":"reset"}`.

**`/ws/sign`**: klient JPEG kadr yuboradi, javobni kutib keyingisini yuboradi.
Javob: `{"hand_found", "sign", "stable_sign", "fingers"}`. `stable_sign` oxirgi 5 kadrdan
kamida 3 tasida bir xil chiqqan imo, shuning uchun ekranda "chaqnamaydi".

Himoya: Origin tekshiruvi, umumiy (6) va IP boshiga (2) ulanish limiti, 60 s sukutda uzish,
nutq sessiyasi 10 daqiqagacha. Hammasi `WS_*` o'zgaruvchilari bilan sozlanadi (`.env.example`).

## 2. Kesh

- `GET /api/users/{id}` (60 s), `GET /api/translations/{id}` (5 daqiqa): yozish/o'chirishda avtomatik tozalanadi.
- `POST /api/mix/speak`: bir xil matn uchun mp3 1 kun saqlanadi (`X-Cache: HIT/MISS` headeri).
  Eng katta foyda shu yerda: gTTS har safar internetga chiqadi.
- Redis uzilsa ilova yiqilmaydi, so'rov keshsiz bajariladi.

## 3. Xavfsizlik va loglar

- Rate limit (IP bo'yicha): umumiy 120/daq, login 5/daq, ro'yxatdan o'tish 10/daq, nutq/imo/ovoz 20/daq.
  Oshsa `429`. Nginx/Cloudflare ortida `--proxy-headers` kerak (Dockerfile'da bor).
- Headerlar: `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`.
- Loglar 5 MB x 3 ta fayl bo'lib aylanadi. Parol, so'rov tanasi va URL parametrlari yozilmaydi,
  email niqoblanadi (`o***@x.uz`). Har so'rovga `X-Request-ID` beriladi, xato javobida ham bor.

## 4. Migratsiyalar (Alembic)

Ilova ishga tushganda `alembic upgrade head` o'zi bajariladi. Eski (migratsiyasiz) baza ma'lumotini
yo'qotmasdan Alembic nazoratiga o'tadi.

Jadvalga ustun qo'shish:
```
# 1) models/user.py ga:  phone = Column(String(20), nullable=True)
alembic revision --autogenerate -m "add phone to users"
alembic upgrade head      # ma'lumotlar saqlanadi
alembic downgrade -1      # orqaga qaytarish
```
Avto-yurgizishni o'chirish: `RUN_MIGRATIONS=0`.

## 5. Testlar

`run_tests.bat` yoki `pip install -r requirements-dev.txt` va `pytest -v`.
Testlar alohida vaqtinchalik bazada ishlaydi, haqiqiy `easytalk.db` ga tegmaydi.
Vosk modeli bo'lmasa, unga bog'liq testlar o'tkazib yuboriladi (skip).

## Cheklovlar (halol ro'yxat)

- **Autentifikatsiya yo'q:** login token bermaydi, shuning uchun foydalanuvchi/tarjimani o'zgartirish va
  o'chirish endpointlari hamma uchun ochiq. Internetga chiqarishdan oldin JWT kerak.
  Shu sababli "foydalanuvchi sessiyalari" keshlanmagan: sessiya hali yo'q.
- Imo aniqlash faqat oddiy barmoq holatlarini taniydi (salom, yo'q, yaxshi, bir...to'rt), to'liq imo tili emas.
- gTTS o'zbekchani bilmaydi, turkcha ovoz ishlatiladi (`TTS_LANG`), internet kerak.
- Rate limit IP bo'yicha: bir tarmoqdagi (masalan, universitet) ko'p foydalanuvchi bitta IP bo'lib ko'rinadi.
