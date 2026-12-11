"""Uyarıların kullanıcıya gösterimi: gruplama ve sade dil.

Hesap motoru ve emsal tarafı uyarıları tek listede üretir; bu modül onları üç gruba ayırır:
- hesap:   hesapta yapılan varsayımlar ve kontrol edilmesi gerekenler
- emsal:   emsal aramasına ve sonuç dağılımına dair notlar
- denetim: kaynaklı özetin iç denetim kayıtları (kullanıcıya özet bir cümleyle gösterilir)
Metinler yalnızca burada sadeleştirilir; motorun ürettiği ham liste `calculation_results.warnings`
alanında değişmeden kalır (geriye dönük uyumluluk ve hata ayıklama için).
"""
from __future__ import annotations

import re
from typing import Callable

from trafikrag.risk.outcome_stats import NOT_A_PREDICTION_WARNING, SELECTION_BIAS_WARNING
from trafikrag.services.analyze import GEVSETME_DAGILIM_UYARI, GEVSETME_UYARI, OZET_HATA_UYARI

_PERCENT = lambda value: f"%{float(value) * 100:g}".replace(".", ",")  # noqa: E731

# (desen, yerine geçecek metin veya eşleşmeden metin üreten fonksiyon); ilk eşleşen uygulanır
_REWRITES: list[tuple[re.Pattern, str | Callable[[re.Match], str]]] = [
    (re.compile(r"^kusur oranı girilmedi$"),
     "Davacının kusur oranı girilmedi; tutardan kusur indirimi yapılmadı."),
    (re.compile(r"^Poliçe tarihi \(policy_date\) girilmediğinden.*Genel Şartlar yöntemi seçilmiştir$"),
     "Poliçe tarihi girilmediği için hesap ZMSS Genel Şartları yöntemiyle yapıldı. "
     "Poliçe 04.12.2021'den önceyse farklı yöntem uygulanabilir."),
    (re.compile(r"^Hesap yöntemi \(method\) seçilmediğinden.*$"),
     "Hesap yöntemi seçilmediği için Genel Şartlar ve Yargıtay yöntemlerinin ikisi de hesaplandı; "
     "iki sonuç aşağıda karşılaştırılıyor."),
    (re.compile(r"^Progresif rant (ve anüite ara değerleri|formülü).*doğrulanmalıdır$"),
     "Yargıtay yöntemindeki ara hesaplar (artan gelir varsayımı) bilirkişi raporuyla doğrulanmalıdır."),
    (re.compile(r"^Poliçe teminat limiti \(policy_limit\) girilmediğinden.*$"),
     "Poliçe teminat limiti girilmediği için 2026 yılı limiti esas alındı; kaza tarihindeki limit farklı olabilir."),
    (re.compile(r"^Maluliyet oranı \(([\d.]+)\) kaza tarihine göre '(.+)' hükümlerine uygun sağlık kurulu "
                r"raporuyla belirlenmiş olmalıdır$"),
     lambda m: f"Maluliyet oranı ({_PERCENT(m.group(1))}), kaza tarihinde yürürlükte olan “{m.group(2)}” "
               "hükümlerine göre alınmış bir sağlık kurulu raporuna dayanmalıdır."),
    (re.compile(r"^parametre harc_\d+\.bilirkisi_tahmini teyit edilmemiştir.*$"),
     "Bilirkişi ücreti tahmini bir değerdir; kesin tutarı mahkeme belirler."),
    (re.compile(r"^parametre (\S+) teyit edilmemiştir.*$"),
     lambda m: f"Hesapta kullanılan bir değer ({m.group(1)}) henüz resmî kaynağından teyit edilmedi."),
    (re.compile(r"^Zamanaşımı uyarısı \(Genel Şartlar C\.8\): (.+)$"),
     lambda m: f"Zamanaşımı: {m.group(1)}."),
    (re.compile(r"^Tedavi giderlerinde SGK tarafından karşılanan kısım \(sgk_treatment_covered\) belirtilmedi.*$"),
     "Tedavi giderlerinin SGK'nın karşıladığı kısmı girilmedi; varsa tutardan düşülmelidir."),
    (re.compile(r"^Bakıcı bağımlılık oranı girilmiş ancak bakıcı süresi.*$"),
     "Bakıcı süresi ya da ömür boyu bakıcı ihtiyacı belirtilmediği için bakıcı gideri hesaplanmadı."),
]

def _tl(raw: str) -> str:
    return f"{float(raw):,.0f}".replace(",", ".") + " TL"


_REWRITES.append((
    re.compile(r"^Hesaplanan net tazminat \(([\d.]+) TL\) sigorta teminat limitini \(([\d.]+) TL\) aşmaktadır; "
               r"aşan ([\d.]+) TL kısım"),
    lambda m: (f"Hesaplanan tutar ({_tl(m.group(1))}) zorunlu trafik sigortasının kişi başı teminat limitini "
               f"({_tl(m.group(2))}) aşıyor. Sigorta şirketinden en fazla limit kadar istenebilir; aşan "
               f"{_tl(m.group(3))} için araç işleteni ve sürücü sorumludur."),
))

_EMSAL_EXACT = {
    NOT_A_PREDICTION_WARNING, SELECTION_BIAS_WARNING, GEVSETME_UYARI, GEVSETME_DAGILIM_UYARI, OZET_HATA_UYARI,
}
_EMSAL_PATTERNS = (
    re.compile(r"^Emsal sayısı eşik değerin"),
    re.compile(r"^Sonucu belirsiz veya bu düzeye ait olmayan \d+ karar sayılmadı"),
    re.compile(r"^Emsal araması şu an kullanılamıyor"),
)
_DENETIM_PATTERNS = (
    re.compile(r"^ifade \d+: "),
    re.compile(r"^özet JSON'u çözülemedi"),
    re.compile(r"^Doğrulanmış ifade kalmadı"),
    re.compile(r"^Benzer karar parçası bulunamadı"),
)

def plain(text: str) -> str:
    """Tek bir uyarıyı sade dile çevirir; kural yoksa yalnızca ilk harf ve nokta düzeltilir."""
    stripped = text.strip()
    for pattern, replacement in _REWRITES:
        match = pattern.match(stripped)
        if match:
            return replacement(match) if callable(replacement) else replacement
    if not stripped:
        return stripped
    sentence = stripped[0].upper() + stripped[1:]
    return sentence if sentence.endswith((".", "!", "?", ")")) else sentence + "."


def _emsal_plain(text: str) -> str:
    if text == NOT_A_PREDICTION_WARNING:
        return ("Bu oranlar benzer kararlarda ne olduğunu gösterir; sizin davanızın sonucu için tahmin veya "
                "kazanma olasılığı değildir. Denememizde bu oranlar, her zaman en sık görülen sonucu söylemekten "
                "daha iyi bir tahmin vermedi.")
    if text == SELECTION_BIAS_WARNING:
        return ("Kararlar UYAP Emsal'de yayımlanmış olanlardır; sulh veya feragatle biten davalar yer almadığı "
                "için tüm davaları temsil etmez.")
    match = re.match(r"^Sonucu belirsiz veya bu düzeye ait olmayan (\d+) karar sayılmadı", text)
    if match:
        return (f"Bulunan kararlardan {match.group(1)} tanesi dağılıma katılmadı: sonucu metinden okunamadı "
                "ya da ilk derece kararı değil (istinaf).")
    if text.startswith("Emsal sayısı eşik değerin"):
        return "Benzer ilk derece kararı sayısı az olduğu için sonuç dağılımı gösterilmiyor."
    return plain(text)


def group_warnings(warnings: list[str]) -> dict[str, list[str]]:
    """{"hesap": [...], "emsal": [...], "denetim": [...]}; tekrarlar atılır, sıra korunur."""
    groups: dict[str, list[str]] = {"hesap": [], "emsal": [], "denetim": []}
    for raw in warnings:
        text = raw.strip()
        if text in _EMSAL_EXACT or any(p.match(text) for p in _EMSAL_PATTERNS):
            item, key = _emsal_plain(text), "emsal"
        elif any(p.match(text) for p in _DENETIM_PATTERNS):
            item, key = text, "denetim"
        else:
            item, key = plain(text), "hesap"
        if item not in groups[key]:
            groups[key].append(item)
    return groups
