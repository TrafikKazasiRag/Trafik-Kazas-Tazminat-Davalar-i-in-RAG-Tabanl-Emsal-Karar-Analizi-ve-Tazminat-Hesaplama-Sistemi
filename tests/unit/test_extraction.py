import json

from trafikrag.domain.facts import ExtractedFacts
from trafikrag.extraction.extractor import extract_facts
from trafikrag.extraction.validators import (
    ZERO_FAULT,
    SourceText,
    amount_in,
    faults_swapped,
    rate_in,
    validate_facts,
)

KARAR = "Davacının kusuru %30, davalının kusuru %70 olarak belirlenmiştir. Bakıcı gideri 12.000,50 TL hesaplanmıştır."

class FakeLLM:
    def __init__(self, payload):
        self.payload = payload
    def complete(self, prompt, *, system=None, json_schema=None):
        return json.dumps(self.payload) if isinstance(self.payload, dict) else self.payload
def _payload(**kw):
    base = {
        "plaintiff_fault": 0.3, "defendant_fault": 0.7, "disability_rate": None,
        "injury_type": None, "awarded_items": {}, "outcome": None,
        "evidence": {
            "plaintiff_fault": "Davacının kusuru %30",
            "defendant_fault": "davalının kusuru %70",
        },
    }
    base.update(kw)
    return base
def test_valid_outuput_is_kept():
    facts, warnings = extract_facts("k1", KARAR, FakeLLM(_payload()))
    assert facts.plaintiff_fault == 0.3 and facts.defendant_fault == 0.7
    assert warnings == []
def test_invented_quote_drops_field():
    p = _payload()
    p["evidence"]["plaintiff_fault"] = "Davacı tamamen kusurludur"
    facts, warnings =extract_facts("k1", KARAR, FakeLLM(p))
    assert facts.plaintiff_fault is None
    assert any("bulunamadı" in w for w in warnings)
def test_fault_sum_must_be_one():
    p = _payload(plaintiff_fault=0.5)
    p["evidence"]["plaintiff_fault"] = "Davacının kusuru %30"
    facts, _ = extract_facts("k1", KARAR, FakeLLM(p))
    # %50 alıntıda yok: atılır; davalının %70'i kendi alıntısında yazdığı için kalır
    assert facts.plaintiff_fault is None and facts.defendant_fault == 0.7
    text = "Davacının kusuru %30, davalının kusuru %60 olarak belirlenmiştir."
    p = _payload(defendant_fault=0.6)
    p["evidence"]["defendant_fault"] = "davalının kusuru %60"
    facts, warnings = extract_facts("k1", text, FakeLLM(p))
    assert facts.plaintiff_fault is None and facts.defendant_fault is None
    assert any("toplamı" in w for w in warnings)
def test_amount_must_appear_in_quote():
    good = _payload(awarded_items={"bakici_gideri":12000.5})
    good["evidence"]["awarded_items.bakici_gideri"] = "Bakıcı gideri 12.000,50 TL hesaplanmıştır."
    facts, _ = extract_facts("k1", KARAR, FakeLLM(good))
    assert facts.awarded_items == {"bakici_gideri": 12000.5}

    bad = _payload(awarded_items={"bakici_gideri": 99999.0})
    bad["evidence"]["awarded_items.bakici_gideri"] = "Bakıcı gideri 12.000,50 TL hesaplanmıştır."
    facts, warnings = extract_facts("k1", KARAR, FakeLLM(bad))
    assert facts.awarded_items == {}
    assert any("tutar" in w for w in warnings)
def test_bad_json_returns_empty_facts():
    facts, warnings = extract_facts("k1", KARAR, FakeLLM("bu json değil"))
    assert facts.plaintiff_fault is None and warnings

def test_zero_and_partial_amounts_are_rejected():
    quote = "Sürekli iş göremezlik tazminatı 14.822,73 TL hükmedilmiştir."
    text = KARAR + " " + quote
    p = _payload(awarded_items={
        "bakici_gideri": 0,
        "tedavi_gideri": 822,
        "surekli_isgoremezlik": 14822.73,
    })
    for kalem in ("bakici_gideri", "tedavi_gideri", "surekli_isgoremezlik"):
        p["evidence"][f"awarded_items.{kalem}"] = quote
    facts, warnings = extract_facts("k1", text, FakeLLM(p))
    assert facts.awarded_items == {"surekli_isgoremezlik": 14822.73}
    assert len(warnings) >= 2


def _check(text, evidence, **values):
    return validate_facts(ExtractedFacts("k1", evidence=evidence, **values), text)


def test_rate_must_appear_in_quote():
    quote = "davacının %40 oranında malul kaldığı"
    facts, warnings = _check(f"Raporda {quote} belirtilmiştir.", {"disability_rate": quote}, disability_rate=0.1)
    assert facts.disability_rate is None and facts.evidence == {}
    assert any("oran dayanak" in w for w in warnings)


def test_claim_is_found_from_the_whole_sentence():
    # model cümlenin ortasını kopyalamış: alıntının kendisinde "müvekkil" veya "talep" yok
    quote = "%18 oranında daimi suretle malul kaldığını"
    text = f"DAVA: Davacı vekili dava dilekçesinde, müvekkilinin {quote} belirterek tazminat talep etmiştir. ATK raporu alınmıştır."
    facts, warnings = _check(text, {"disability_rate": quote}, disability_rate=0.18)
    assert facts.disability_rate is None
    assert any("taraf iddiası" in w for w in warnings)


def test_court_summary_is_not_a_claim():
    quote = "davacının %18 oranında malul kaldığının tespit edildiği"
    text = f"Alınan raporda {quote}, davacının talep edebileceği tutarın hesaplandığı, davalı vekili itiraz etmiş ise de raporun yeterli olduğu anlaşılmıştır."
    facts, warnings = _check(text, {"disability_rate": quote}, disability_rate=0.18)
    assert facts.disability_rate == 0.18, warnings


def test_quote_repeated_by_the_court_is_kept():
    quote = "%18 oranında malul kaldığı"
    text = f"Davacı vekili müvekkilinin {quote} iddiasıyla dava açmıştır.\nATK raporuyla davacının {quote} saptanmıştır."
    facts, warnings = _check(text, {"disability_rate": quote}, disability_rate=0.18)
    assert facts.disability_rate == 0.18, warnings


def test_complement_and_worded_rates_are_accepted():
    quote = "Davalı sürücünün %100 oranında kusurlu olduğu"
    facts, warnings = _check(quote + " anlaşılmıştır.", {"plaintiff_fault": quote, "defendant_fault": quote},
                             plaintiff_fault=0.0, defendant_fault=1.0)
    assert (facts.plaintiff_fault, facts.defendant_fault) == (0.0, 1.0), warnings


def test_defendants_rate_is_not_given_to_the_plaintiff():
    quote = "davalı sürücünün %25 oranında kusurlu olduğu"
    evidence = {"plaintiff_fault": quote, "defendant_fault": quote}
    facts, warnings = _check(f"Raporda {quote} bildirilmiştir.", evidence, plaintiff_fault=0.25, defendant_fault=0.75)
    assert facts.plaintiff_fault is None and facts.defendant_fault is None, warnings
    facts, _ = _check(f"Raporda {quote} bildirilmiştir.", {"plaintiff_fault": quote}, plaintiff_fault=0.25)
    assert facts.plaintiff_fault is None


def test_several_plaintiffs_are_ambiguous():
    quote = "davacı ...'ın %8, davacı ...'ın ise %21 oranında maluliyeti oluştuğu"
    facts, warnings = _check(f"Raporda {quote} bildirilmiştir.", {"disability_rate": quote}, disability_rate=0.08)
    assert facts.disability_rate is None
    assert any("birden fazla davacı" in w for w in warnings)


def test_claimed_amount_is_rejected():
    text = "Davacı vekili 50.000 TL manevi tazminat talep etmiştir."
    facts, _ = _check(text, {"awarded_items.manevi_tazminat": text}, awarded_items={"manevi_tazminat": 50000.0})
    assert facts.awarded_items == {}


def test_quote_is_snapped_to_source_text():
    text = "Mahkemece alınan raporda davacının   %15,2 oranında  sürekli maluliyetinin bulunduğu belirtilmiştir."
    quote = "davacının %15,2 oranında sürekli maluliyetinin bulundugu"  # boşluk ve bir harf farklı
    facts, warnings = _check(text, {"disability_rate": quote}, disability_rate=0.152)
    assert facts.disability_rate == 0.152, warnings
    assert facts.evidence["disability_rate"] in text


def test_generic_injury_is_rejected():
    text = "Davacı kaza sonucu yaralanmıştır. Davacıda sol femur kırığı oluşmuştur."
    facts, _ = _check(text, {"injury_type": "Davacı kaza sonucu yaralanmıştır"}, injury_type="yaralanmıştır")
    assert facts.injury_type is None
    facts, _ = _check(text, {"injury_type": "Davacıda sol femur kırığı oluşmuştur"}, injury_type="sol femur kırığı")
    assert facts.injury_type == "sol femur kırığı"


def test_helpers():
    assert rate_in("%12,5 oranında", 0.125) and rate_in("yüzde 30 kusurlu", 0.3)
    assert not rate_in("%130 oranında", 0.3)
    assert rate_in("davacının kusursuz olduğu", 0.0, zero=ZERO_FAULT)
    assert amount_in("5.000-TL manevi", 5000) and not amount_in("15.000 TL", 5000)
    quote = "davalı sürücünün %75, yayanın %25 kusurlu"
    assert not faults_swapped(0.25, quote, 0.75, quote)
    assert SourceText("Ali Veli’nin kusuru").locate("ali veli'nin kusuru") == "Ali Veli’nin kusuru"
    assert SourceText("tamamen başka bir metin burada").locate("hiç geçmeyen uzun bir alıntı") is None
