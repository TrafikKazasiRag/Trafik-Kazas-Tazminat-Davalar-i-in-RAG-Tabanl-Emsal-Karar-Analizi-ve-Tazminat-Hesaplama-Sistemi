"""Girdilerin akla yatkınlık kontrolleri (hesabı durdurmaz, yalnızca uyarı üretir).

Hesap motoru girilen değerlerle hesap yapar; burada kullanıcının gözden kaçırmış olabileceği
tutarsızlıklar uyarı olarak eklenir. Hiçbiri hata değildir: örneğin 16-17 yaşında motosiklet
ehliyeti alınabilir, yüksek gelir de belgeyle ispatlanabilir.
"""
from __future__ import annotations

from decimal import Decimal

from trafikrag.calculation.parameters import load_parameters, to_decimal

# 2918 sayılı KTK m. 41: B sınıfı (otomobil) için 18, M ve A1 sınıfları için 16 yaş
OTOMOBIL_EHLIYET_YASI = 18
EN_KUCUK_EHLIYET_YASI = 16
YUKSEK_GELIR_KATI = Decimal("3")


def _tl(value: Decimal) -> str:
    return f"{value:,.0f}".replace(",", ".") + " TL"


def _times(value: Decimal) -> str:
    return f"{value:.1f}".replace(".", ",")


def driver_age_warning(victim_role: str | None, age: int | None) -> str | None:
    if victim_role != "surucu" or age is None or age >= OTOMOBIL_EHLIYET_YASI:
        return None
    if age < EN_KUCUK_EHLIYET_YASI:
        return (f"Kazazede sürücü olarak işaretlendi ancak yaşı {age}. {EN_KUCUK_EHLIYET_YASI} yaşından küçükler "
                "hiçbir sınıfta sürücü belgesi alamaz. Rol veya yaş hatalı girilmiş olabilir; doğruysa ehliyetsiz "
                "araç kullanımı kusur değerlendirmesinde dikkate alınır ve tutarı düşürebilir.")
    return (f"Kazazede sürücü olarak işaretlendi ancak yaşı {age}. Otomobil (B sınıfı) ehliyeti 18 yaşından önce "
            "verilmez; 16-17 yaşta yalnızca motosiklet ve motorlu bisiklet (A1, M sınıfı) ehliyeti alınabilir. "
            "Araç otomobilse ehliyetsiz araç kullanımı kusur değerlendirmesinde dikkate alınır ve tutarı "
            "düşürebilir; yaşı ve araç türünü kontrol edin.")


def high_income_warning(monthly_income: Decimal | None, income_basis: str | None,
                        params: dict | None = None) -> str | None:
    if monthly_income is None or income_basis not in ("net", "brut"):
        return None
    params = params or load_parameters()
    minimum = to_decimal(params["asgari_ucret"]["brut" if income_basis == "brut" else "net"])
    ratio = to_decimal(monthly_income) / minimum
    if ratio < YUKSEK_GELIR_KATI:
        return None
    kind = "brüt" if income_basis == "brut" else "net"
    return (f"Girilen aylık {kind} gelir ({_tl(to_decimal(monthly_income))}), {kind} asgari ücretin yaklaşık "
            f"{_times(ratio)} katı ve tutar bu gelir üzerinden hesaplandı. Mahkeme geliri belgeyle (bordro, SGK "
            "kaydı, vergi beyannamesi) arar; belgelenemeyen gelir için asgari ücret esas alınabilir.")


def seatbelt_warning(victim_role: str | None, seatbelt_or_helmet: bool | None) -> str | None:
    if victim_role == "yaya" or seatbelt_or_helmet is not False:
        return None
    return (
        "Emniyet kemeri veya kask takılı olmadığı belirtildi. 6098 sayılı TBK m. 52 uyarınca "
        "bu durum zarar görenin müterafik (ortak) kusuru sayılabilir ve yargılamada tazminattan "
        "ayrıca hakkaniyet indirimi yapılmasına yol açabilir; bu indirim hâkimin takdirinde "
        "olduğundan aşağıdaki aktüeryal hesaba otomatik yansıtılmamıştır."
    )


def input_checks(*, victim_role: str | None, age: int | None, monthly_income: Decimal | None,
                 income_basis: str | None, seatbelt_or_helmet: bool | None = None,
                 params: dict | None = None) -> list[str]:
    checks = [
        driver_age_warning(victim_role, age),
        high_income_warning(monthly_income, income_basis, params),
        seatbelt_warning(victim_role, seatbelt_or_helmet),
    ]
    return [c for c in checks if c]
