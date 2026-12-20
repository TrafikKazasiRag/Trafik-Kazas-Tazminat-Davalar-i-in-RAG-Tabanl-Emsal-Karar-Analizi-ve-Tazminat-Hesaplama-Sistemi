from decimal import Decimal

from trafikrag.api.checks import driver_age_warning, high_income_warning, input_checks, seatbelt_warning
from trafikrag.api.presentation import plain

PARAMS = {"asgari_ucret": {"net": "28075.50", "brut": "33030.00"}}


def test_driver_under_18_warns_with_motorcycle_exception():
    text = driver_age_warning("surucu", 17)
    assert "17" in text and "A1" in text


def test_driver_under_16_warns_no_license_possible():
    assert "hiçbir sınıfta" in driver_age_warning("surucu", 15)


def test_no_age_warning_for_adult_or_passenger():
    assert driver_age_warning("surucu", 18) is None
    assert driver_age_warning("yolcu", 10) is None
    assert driver_age_warning(None, 17) is None


def test_high_income_warning_threshold():
    assert high_income_warning(Decimal(150000), "net", PARAMS) is not None
    assert "5,3 katı" in high_income_warning(Decimal(150000), "net", PARAMS)
    assert high_income_warning(Decimal(50000), "net", PARAMS) is None
    assert high_income_warning(Decimal(150000), "asgari", PARAMS) is None


def test_seatbelt_warning_only_when_unfastened_and_not_pedestrian():
    text = seatbelt_warning("surucu", False)
    assert text is not None and "TBK m. 52" in text
    assert seatbelt_warning("yolcu", False) is not None
    assert seatbelt_warning("surucu", True) is None
    assert seatbelt_warning("surucu", None) is None
    assert seatbelt_warning("yaya", False) is None


def test_input_checks_collects_all():
    out = input_checks(victim_role="surucu", age=17, monthly_income=Decimal(150000), income_basis="net",
                       seatbelt_or_helmet=False, params=PARAMS)
    assert len(out) == 3


def test_limit_warning_plain():
    text = plain("Hesaplanan net tazminat (59718463.37 TL) sigorta teminat limitini (3600000.00 TL) aşmaktadır; "
                 "aşan 56118463.37 TL kısım işleten/sürücü sorumluluğundadır")
    assert "3.600.000 TL" in text and "56.118.463 TL" in text
