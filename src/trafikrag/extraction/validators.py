"""LLM çıktısını koda güvenerek doğrular: alıntı, değer-alıntı uyumu, kusur toplamı, enum, tutar.

Alıntı denetimi iki adımlıdır:
1. Alıntı karar metninde aranır (boşluk, tırnak, tire, büyük/küçük harf farkları yok sayılır;
   küçük kopyalama hataları için %90 benzerlik eşiği). Bulunursa evidence, karar metnindeki
   GERÇEK kesitle değiştirilir; yani saklanan alıntı her zaman kararın kendi metnidir.
2. Değer bu gerçek kesitte geçmelidir (oran %'si, tutar, yaralanma tanımı).

Kesit tarafların iddia/savunma özetinden alınmışsa değer atılır; bunun için kesitin geçtiği cümlenin
tamamına bakılır, çünkü model cümlenin ortasını kopyalayınca "müvekkilinin ... talep etmiştir" dışarıda kalır.
"""
import re
from difflib import SequenceMatcher

from trafikrag.domain.facts import ExtractedFacts

ALLOWED_ITEMS = {
    "surekli_isgoremezlik", "gecici_isgoremezlik",
    "bakici_gideri", "tedavi_gideri", "manevi_tazminat", "diger",
}
ALLOWED_OUTCOMES = {"kabul", "kismen_kabul", "ret", "bozma", "istinaf_reddi", "kaldirma"}
QUOTED_FIELDS = ("plaintiff_fault", "defendant_fault", "disability_rate", "injury_type")

MIN_QUOTE_CHARS = 8
FUZZY_THRESHOLD = 0.90
MIN_PART_CHARS = 25  # birleştirilmiş alıntının tek başına kabul edilebilecek en kısa parçası

_CHAR_MAP = str.maketrans({
    "’": "'", "‘": "'", "`": "'", "´": "'", "“": '"', "”": '"', "«": '"', "»": '"',
    "–": "-", "—": "-", " ": " ", "İ": "i", "I": "ı",
})
_PUNCT = set(".,;:!?()[]/%-'\"")

# Tarafların iddia/savunma özetinde geçen, mahkeme tespitinde geçmeyen ifadeler
PARTY_CLAIM = re.compile(r"müvekkil|iddia et|iddia ed|talep etmiş|talep etti|savunmuş|savundu|beyan etmiş")
# Kesitin çevresindeki cümlede aranır. Mahkemenin kendi anlatımı da "talep", "iddia" sözcüklerini kullandığından
# "müvekkil" dışındaki kalıplardan en az ikisi birlikte aranır (400 kararda tek kalıplı cümlelerin
# incelenen örnekleri mahkeme anlatımıydı); mahkeme "müvekkil" demez.
CLAIM_BEFORE = re.compile(r"müvekkil|dilekçesin(?:de|den|in)\b(?! belirt\w*n)|davacı vekili(?!n)|davalı vekili(?!n)")
CLAIM_AFTER = re.compile(r"müvekkil|(?:belirt|iddia ed|ileri sür|beyan ed)erek\b|beyanla\b|talep ve dava|talep etmiş|dava etmiş|savunmuş")
SENTENCE_END = re.compile(r"\n|(?<=[a-zçğıöşü)])\.\s*(?=[A-ZÇĞİÖŞÜ])")
# Hüküm fıkrası işaretleri: bunlardan biri varsa "talep" kelimesi hükmün parçası sayılır
JUDGMENT_MARK = re.compile(r"tahsil|hükmedil|ödenmesine|kabulü ile|kabulüne")
GENERIC_INJURY = re.compile(r"^(?:bedensel )?(?:yaral\w*|zarar\w*|hasar\w*|kaza\w*)$")
ZERO_FAULT = re.compile(r"kusursuz|kusur(?:u|unun)? (?:bulunma|olma|yok)|kusur atfedilem")
FULL_FAULT = re.compile(r"tam kusur|asli ve tam")
PERCENT = re.compile(r"%\s?(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s?%")
AMOUNT = re.compile(r"(?<![\d.,])\d{1,3}(?:\.\d{3})+(?:,\d{2})?(?![\d])|(?<![\d.,])\d+,\d{2}(?![\d])")
ZERO_DISABILITY = re.compile(r"(?:maluliyet\w*|engel\w*|özür\w*|iş göremezli\w*)(?: oranı)? (?:bulunma|olma|yok|tespit edilem)")


def _fold(text: str) -> tuple[str, list[int]]:
    """Karşılaştırma için sadeleştirir ve her karakterin özgün metindeki yerini tutar.

    Türkçe küçük harf, tek tip tırnak/tire, tek boşluk; noktalama yanındaki boşluklar atılır
    ("% 15" == "%15", "TL ." == "TL.").
    """
    out: list[str] = []
    index: list[int] = []
    pending_space = -1
    for i, ch in enumerate(text.translate(_CHAR_MAP).lower()):
        if ch.isspace():
            if out and pending_space < 0:
                pending_space = i
            continue
        if pending_space >= 0:
            if out[-1] not in _PUNCT and ch not in _PUNCT:
                out.append(" ")
                index.append(pending_space)
            pending_space = -1
        if ch == "…":
            out.extend("...")
            index.extend([i, i, i])
            continue
        out.append(ch)
        index.append(i)
    return "".join(out), index


class SourceText:
    """Karar metni: alıntıyı bulup özgün kesite oturtur."""

    def __init__(self, text: str):
        self.text = text
        self.folded, self.index = _fold(text)

    def _span(self, start: int, end: int) -> str:
        """Sadeleştirilmiş [start, end) aralığının özgün metindeki karşılığı."""
        return self.text[self.index[start]: self.index[end - 1] + 1]

    def locate(self, quote: str) -> str | None:
        """Alıntının karar metnindeki gerçek kesiti; bulunamazsa None."""
        q, _ = _fold(quote)
        q = q.strip(" .,;")
        if len(q) < MIN_QUOTE_CHARS:
            return None
        pos = self.folded.find(q)
        if pos >= 0:
            return self._span(pos, pos + len(q))
        return self._fuzzy(q)

    def locate_parts(self, quote: str) -> list[str]:
        """Alıntı bütün olarak bulunamazsa, model birden fazla kesiti birleştirmiş olabilir:
        virgül/noktalı virgül/"..." ile ayrılan ve metinde aynen geçen parçalar (uzundan kısaya)."""
        whole = self.locate(quote)
        if whole is not None:
            return [whole]
        pieces = sorted(re.split(r"\s*(?:[,;]|\.{3}|…)\s+", quote), key=len, reverse=True)
        found = []
        for piece in pieces:
            if len(piece) >= MIN_PART_CHARS:
                span = self.locate(piece)
                if span is not None:
                    found.append(span)
        return found

    def is_party_claim(self, span: str) -> bool:
        """Kesit, metinde geçtiği her yerde bir tarafın iddia/savunma özetinin içinde mi."""
        if PARTY_CLAIM.search(_fold(span)[0]):
            return True
        starts = [m.start() for m in re.finditer(re.escape(span), self.text)]
        return bool(starts) and all(self._claim_around(i, i + len(span)) for i in starts)

    def _claim_around(self, start: int, end: int) -> bool:
        begin = max((m.end() for m in SENTENCE_END.finditer(self.text, 0, start)), default=0)
        stop = SENTENCE_END.search(self.text, end)
        before = _fold(self.text[begin:start])[0]
        after = _fold(self.text[end:stop.start() if stop else len(self.text)])[0]
        signs = {("önce", m.group()) for m in CLAIM_BEFORE.finditer(before)}
        signs |= {("sonra", m.group()) for m in CLAIM_AFTER.finditer(after)}
        return any(sign == "müvekkil" for _, sign in signs) or len(signs) >= 2

    def _fuzzy(self, q: str) -> str | None:
        matcher = SequenceMatcher(None, q, self.folded, autojunk=False)
        anchor = matcher.find_longest_match(0, len(q), 0, len(self.folded))
        if anchor.size < max(12, len(q) // 5):
            return None
        lo = max(0, anchor.b - anchor.a - 20)
        hi = min(len(self.folded), anchor.b + (len(q) - anchor.a) + 20)
        window = self.folded[lo:hi]
        blocks = [b for b in SequenceMatcher(None, q, window, autojunk=False).get_matching_blocks() if b.size]
        matched = sum(b.size for b in blocks)
        if not blocks or matched / len(q) < FUZZY_THRESHOLD:
            return None
        start = lo + blocks[0].b
        end = lo + blocks[-1].b + blocks[-1].size
        # kesiti kelime sınırına genişlet (yarım kelimeyle başlayıp bitmesin)
        while start > 0 and self.folded[start - 1].isalnum():
            start -= 1
        while end < len(self.folded) and self.folded[end].isalnum():
            end += 1
        return self._span(start, end)


def _num_variants(value: float) -> list[str]:
    """0.152 -> ['15,2', '15.2', '15,20']; 0.3 -> ['30']"""
    pct = round(value * 100, 2)
    if pct == int(pct):
        return [str(int(pct))]
    text = f"{pct:.2f}".rstrip("0")
    return [text.replace(".", ","), text, f"{pct:.2f}".replace(".", ",")]


def rate_in(quote: str, value: float, *, zero: re.Pattern | None = None, full: re.Pattern | None = None) -> bool:
    """Oran alıntıda yüzde olarak (veya 0 / 1 için sözle) geçiyor mu."""
    folded, _ = _fold(quote)
    for num in _num_variants(value):
        n = re.escape(num)
        if re.search(rf"(?:%|yüzde|yuzde)\s?{n}(?!\d|[.,]\d)", folded):
            return True
        if re.search(rf"(?<![\d.,]){n}\s?%", folded):
            return True
    if value == 0 and zero is not None and zero.search(folded):
        return True
    return bool(value == 1 and full is not None and full.search(folded))


def amount_in(text: str, amount: float) -> bool:
    """215180.2 -> '215.180,20', '215180,20' veya (kuruşsuzsa) '215.180' biçiminde geçiyor mu."""
    whole, frac = f"{amount:.2f}".split(".")
    dotted = f"{int(whole):,}".replace(",", ".")
    candidates = {f"{dotted},{frac}", f"{whole},{frac}"}
    if frac == "00":
        candidates |= {dotted, whole}
    return any(
        re.search(rf"(?<![\d.,]){re.escape(candidate)}(?!\d|[.,]\d)", text)
        for candidate in candidates
    )


def snap_phrase(phrase: str, quote: str) -> str | None:
    """Model tanımı alıntıdan hafifçe farklı yazmışsa (ek, çekim) alıntıdaki gerçek ifadeye oturtur.

    Tanımın en az %70'i alıntıda kesintisiz geçmeli; dönen ifade alıntının kelime sınırındaki parçasıdır.
    """
    source = SourceText(quote)
    target, _ = _fold(phrase)
    target = target.strip(" .")
    if not target:
        return None
    pos = source.folded.find(target)
    if pos >= 0:
        start, end = pos, pos + len(target)
    else:
        m = SequenceMatcher(None, target, source.folded, autojunk=False).find_longest_match(
            0, len(target), 0, len(source.folded))
        if m.size < max(4, 0.7 * len(target)):
            return None
        start, end = m.b, m.b + m.size
    while start > 0 and source.folded[start - 1].isalnum():
        start -= 1
    while end < len(source.folded) and source.folded[end].isalnum():
        end += 1
    return source._span(start, end)


def _value_in(name: str, quote: str, facts: ExtractedFacts) -> bool:
    value = getattr(facts, name)
    if name == "injury_type":
        return snap_phrase(value, quote) is not None
    if name == "disability_rate":
        return rate_in(quote, value, zero=ZERO_DISABILITY)
    return rate_in(quote, value, zero=ZERO_FAULT, full=FULL_FAULT)


def _distinct(pattern: re.Pattern, folded: str) -> set[str]:
    return {next(g for g in m.groups() if g) if m.groups() else m.group() for m in pattern.finditer(folded)}


def several_plaintiffs(quote: str, pattern: re.Pattern) -> bool:
    """Alıntıda birden fazla davacıya ait ayrı değerler var mı (ör. '%8, davacı ...'ın ise %21').

    Böyle bir kesitten tek bir oran/tutar seçmek, hangi davacıya ait olduğu belirsiz olduğundan atılır.
    """
    folded, _ = _fold(quote)
    plural = "davacılar" in folded or folded.count("davacı") >= 2
    return plural and len(_distinct(pattern, folded)) >= 2


def _party_of(folded_quote: str, pos: int) -> str | None:
    """pos'tan önceki 80 karakterde en son anılan taraf."""
    window = folded_quote[max(0, pos - 80): pos]
    last = max(((window.rfind(w), side) for w, side in (("davacı", "davaci"), ("davalı", "davali"))))
    return last[1] if last[0] >= 0 else None


def _side(quote: str, value: float) -> str | None:
    """Oranın alıntıda hangi tarafın yanında yazdığı; oran yazmıyorsa None."""
    folded, _ = _fold(quote)
    for num in _num_variants(value):
        m = re.search(rf"%\s?{re.escape(num)}(?!\d|[.,]\d)", folded)
        if m:
            return _party_of(folded, m.start())
    return None


def faults_swapped(plaintiff: float, plaintiff_quote: str,
                   defendant: float | None = None, defendant_quote: str = "") -> bool:
    """Davacıya yazılan oran, alıntıda davalının oranı olarak geçiyorsa True.

    Davalı oranı da davalının yanındaysa ("davalı sürücü %75, yaya %25") karışıklık sayılmaz.
    Tersi (davalı oranı davacının yanında) tek başına yetmez: "davacıya çarpan aracın %75 kusurlu" olağandır.
    """
    if plaintiff == defendant or _side(plaintiff_quote, plaintiff) != "davali":
        return False
    return defendant is None or _side(defendant_quote, defendant) != "davali"


def validate_facts(facts: ExtractedFacts, decision_text: str) -> tuple[ExtractedFacts, list[str]]:
    """Geçersiz alanları None yapar, alıntıları gerçek kesitle değiştirir, uyarı listesi döner."""
    warnings: list[str] = []
    source = SourceText(decision_text)

    def drop(name: str, reason: str) -> None:
        setattr(facts, name, None)
        facts.evidence.pop(name, None)
        warnings.append(f"{name}: {reason}")

    # 1) aralık ve enum
    for name in ("plaintiff_fault", "defendant_fault", "disability_rate"):
        v = getattr(facts, name)
        if v is not None and not 0 <= v <= 1:
            drop(name, "0-1 aralığı dışında")
    if facts.outcome is not None and facts.outcome not in ALLOWED_OUTCOMES:
        drop("outcome", "izin verilmeyen değer")
    elif facts.outcome is not None and source.locate(facts.evidence.get("outcome") or "") is None:
        drop("outcome", "dayanak cümle yok veya metinde bulunamadı")

    # 2) alıntı karar metninde var mı; varsa gerçek kesitle değiştir
    for name in QUOTED_FIELDS:
        if getattr(facts, name) is None:
            continue
        quote = facts.evidence.get(name)
        if not quote:
            drop(name, "dayanak cümle yok")
            continue
        parts = source.locate_parts(quote)
        if not parts:
            drop(name, "dayanak cümle karar metninde bulunamadı")
            continue
        # birden fazla parça bulunduysa değeri içeren ilk parça seçilir (adım 3'te denetlenir)
        facts.evidence[name] = next((part for part in parts if _value_in(name, part, facts)), parts[0])
        if source.is_party_claim(facts.evidence[name]):
            drop(name, "dayanak taraf iddiası/savunması")

    # 3) değer alıntıda geçmeli
    p, d = facts.plaintiff_fault, facts.defendant_fault
    p_ok = p is not None and rate_in(facts.evidence["plaintiff_fault"], p, zero=ZERO_FAULT, full=FULL_FAULT)
    d_ok = d is not None and rate_in(facts.evidence["defendant_fault"], d, zero=ZERO_FAULT, full=FULL_FAULT)
    if p is not None and d is not None and abs(p + d - 1) <= 0.01:
        p_ok = d_ok = p_ok or d_ok  # biri yazılıysa diğeri tümleyenidir
    if p is not None and not p_ok:
        drop("plaintiff_fault", "oran dayanak cümlede geçmiyor")
    if d is not None and not d_ok:
        drop("defendant_fault", "oran dayanak cümlede geçmiyor")
    if facts.disability_rate is not None:
        quote = facts.evidence["disability_rate"]
        if not rate_in(quote, facts.disability_rate, zero=ZERO_DISABILITY):
            drop("disability_rate", "oran dayanak cümlede geçmiyor")
        elif several_plaintiffs(quote, PERCENT):
            drop("disability_rate", "birden fazla davacının oranı, hangisi olduğu belirsiz")
    if facts.injury_type is not None:
        snapped = snap_phrase(facts.injury_type, facts.evidence["injury_type"])
        if snapped is None:
            drop("injury_type", "değer dayanak cümlede geçmiyor")
        elif GENERIC_INJURY.match(_fold(snapped)[0].strip(" .")):
            drop("injury_type", "genel ifade, yaralanma türü değil")
        else:
            facts.injury_type = snapped

    # 4) kusur toplamı ve taraf karışıklığı
    p, d = facts.plaintiff_fault, facts.defendant_fault
    if p is not None and d is not None:
        if abs(p + d - 1) > 0.01:
            drop("plaintiff_fault", "kusur toplamı 1 değil")
            drop("defendant_fault", "kusur toplamı 1 değil")
        elif faults_swapped(p, facts.evidence["plaintiff_fault"], d, facts.evidence["defendant_fault"]):
            drop("plaintiff_fault", "davacı ve davalı oranları yer değiştirmiş görünüyor")
            drop("defendant_fault", "davacı ve davalı oranları yer değiştirmiş görünüyor")

    elif p is not None and faults_swapped(p, facts.evidence["plaintiff_fault"]):
        drop("plaintiff_fault", "oran alıntıda davalıya ait görünüyor")

    # 5) hükmedilen kalemler
    # aynı kesit iki farklı kaleme dayanak gösterilmişse (ör. davacı başına tutarlar) ikisi de belirsizdir
    # (tutarı sıfır olan veya alıntıda geçmeyen kalemler zaten atılacağı için sayılmaz)
    quotes = [_fold(facts.evidence[k])[0] for item, amount in facts.awarded_items.items()
              if amount > 0 and (k := f"awarded_items.{item}") in facts.evidence and amount_in(facts.evidence[k], amount)]
    shared = {q for q in quotes if quotes.count(q) > 1}
    for item, amount in list(facts.awarded_items.items()):
        key = f"awarded_items.{item}"
        quote = facts.evidence.get(key)
        parts = source.locate_parts(quote) if quote else []
        span = next((part for part in parts if amount_in(part, amount)), parts[0] if parts else None)
        reason = None
        if item not in ALLOWED_ITEMS:
            reason = "izin verilmeyen kalem"
        elif amount < 0:
            reason = "negatif tutar"
        elif amount == 0:
            reason = "sıfır tutar"
        elif span is None:
            reason = "dayanak cümle yok veya metinde bulunamadı"
        elif not amount_in(span, amount):
            reason = "tutar dayanak cümlede geçmiyor"
        elif _fold(quote)[0] in shared:
            reason = "aynı alıntı birden fazla kaleme dayanak"
        elif several_plaintiffs(span, AMOUNT):
            reason = "davacı başına ayrı tutarlar, toplam belirsiz"
        else:
            folded = _fold(span)[0]
            if (PARTY_CLAIM.search(folded) or "bilirkişi" in folded) and not JUDGMENT_MARK.search(folded):
                reason = "talep veya bilirkişi hesabı, hüküm değil"
        if reason:
            del facts.awarded_items[item]
            facts.evidence.pop(key, None)
            warnings.append(f"{key}: {reason}")
        else:
            facts.evidence[key] = span

    return facts, warnings
