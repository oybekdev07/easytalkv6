# Imo media papkasi

Server bu papkani `/media/...` manzilida ochadi.

## letters/ (alifbo)
`A.png`, `A.gif` ... 28 ta harf. `G_` = G', `O_` = O'.
Hozirgisi uzbek-sign-language ma'lumotidan yaratilgan qo'l-skelet rasmlari.
Qayta yaratish: `python tools/build_sign_media.py`.
Haqiqiy foto/GIF bilan almashtirish uchun shu nomdagi faylni ustiga yozing.

## words/ (so'zlar: GIF yoki video)
So'z uchun fayl qo'ying, ilova uni avtomatik topadi. Qo'shimcha kod kerak emas.

| So'z | Fayl nomi |
|---|---|
| salom | `salom.mp4` (yoki `.webm`, `.gif`) |
| yo'q | `yoq.mp4` |
| to'rt | `tort.mp4` |

Kichik harf, apostrof va bo'shliqsiz. Bir so'zga bir nechta format bo'lsa, tartib: mp4, webm, gif.
So'z uchun fayl bo'lmasa, ilova o'sha so'zni harf-harf (barmoq alifbosi) ko'rsatadi.
