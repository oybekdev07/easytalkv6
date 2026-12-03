"""Imo tilida eng kerakli kundalik so'zlar (video yozish uchun tayyor ro'yxat)."""
from typing import Dict, List

WORDS: Dict[str, List[str]] = {
    "Salomlashuv": ["salom", "xayr", "rahmat", "iltimos", "kechirasiz"],
    "Asosiy": ["ha", "yo'q", "yaxshi", "yomon", "yordam", "kerak"],
    "Kishilar": ["men", "sen", "siz", "biz", "ular", "oila", "ona", "ota", "aka", "opa", "uka", "do'st", "kelin salom"],
    "Savollar": ["nima", "kim", "qachon", "nega", "qanday", "qancha"],
    "Tibbiyot": ["shifokor", "og'riq", "kasal"],
    "Kundalik": ["uy", "maktab", "ish", "pul", "bugun", "ertaga", "kecha", "drift", "ishtirokchi", "qizil chiziq", "miltiqdan otish", "xokkey", "burchak topi", "tafsilotlar", "nishon", "pas", "oyin vaqti", "futzal", "yunon rum kurashi", "aykido", "ochiq chempionat", "atletika", "kibersport", "tezlik", "natija", "antidoping", "konkida poyga", "soglom turmush tarzi", "chorak final", "beysbol", "arqon tortish", "duel", "surdlimpiya oyinlari", "golf", "doping", "uloqtirish", "rekord", "statistika", "tirishqoqlik", "qatnashchi", "sovrin", "ring", "start", "bellashuv", "tayyorgarlik", "korsatkich", "yengil atletika", "sportchi", "pauerlifting", "himoya", "zaxiraga chiqmoq", "yarim final", "golib", "marafon", "mashq dasturi", "voleybol", "snoubord", "maglubiyat", "taym", "zarba", "motosport", "suvga sakrash", "badminton", "instruktor", "saralash bosqichi", "raqobatlashish", "jamoa tarkibi", "litsenziya", "poyga", "kriket", "zarba beruvchi", "transfer", "durrang", "taekvondo", "revansh", "ayol sportchi", "erkin kurash", "changida yugurish", "yutish", "armrestling", "qoshimcha vaqt", "hisob", "badiiy suzish", "oyinga tushish", "aerobika", "badiiy gimnastika", "tog sporti", "tog changisi", "gimnastika", "press konferensiya", "mototsikl", "regbi", "1 orin", "1yil", "1yildankeyin", "2daqiqa", "2hafta", "2marotaba", "2marta", "2oy", "2yildankeyin", "abadiy", "advokat", "aldanish", "alo", "amaki", "amerika", "amma", "ana", "angliya", "anniq", "apelsin2", "aprel", "aqlli", "ari", "ariza2", "arjon", "aroq", "artikulatsiya", "asabiy", "askar", "assalomu alaykum", "assalomualaykum", "avgust", "avstralia", "avstriya", "avval", "ayblanuvchi", "ayiq", "ayol", "ayyor", "badantarbiya", "baholash", "baland", "balgariya", "baliq", "banan", "bank", "banka", "bant", "barmoq", "basketbol", "basketboll", "basseyn", "basseynn", "baxt"],
    "Raqamlar": [],
}


def all_words() -> List[dict]:
    return [{"word": w, "category": cat} for cat, ws in WORDS.items() for w in ws]
