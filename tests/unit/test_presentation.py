"""api/presentation.py: uyarı gruplama ve sade dil."""
from trafikrag.api.presentation import group_warnings, plain
from trafikrag.risk.outcome_stats import NOT_A_PREDICTION_WARNING
from trafikrag.services.analyze import GEVSETME_UYARI


def test_groups_calculation_precedent_and_audit_warnings():
    groups = group_warnings([
        "kusur oranı girilmedi",
        NOT_A_PREDICTION_WARNING,
        GEVSETME_UYARI,
        "Sonucu belirsiz veya bu düzeye ait olmayan 16 karar sayılmadı.",
        "ifade 1: alıntı parçada bulunamadı",
        "Doğrulanmış ifade kalmadı; kaynaklı özet üretilemedi",
        "Gelir türü (net/brüt) belirtilmedi",
    ])
    assert groups["hesap"] == [
        "Davacının kusur oranı girilmedi; tutardan kusur indirimi yapılmadı.",
        "Gelir türü (net/brüt) belirtilmedi.",
    ]
    assert len(groups["emsal"]) == 3
    assert "leave-one-out" not in groups["emsal"][0]
    assert "16 tanesi dağılıma katılmadı" in groups["emsal"][2]
    assert groups["denetim"] == ["ifade 1: alıntı parçada bulunamadı",
                                 "Doğrulanmış ifade kalmadı; kaynaklı özet üretilemedi"]


def test_plain_removes_code_names_and_formats_rates():
    assert "policy_date" not in plain(
        "Poliçe tarihi (policy_date) girilmediğinden 04.12.2021 öncesi/sonrası ayrımı yapılamamış ve "
        "varsayılan olarak Genel Şartlar yöntemi seçilmiştir")
    assert plain("parametre harc_2026.bilirkisi_tahmini teyit edilmemiştir (HMK m. 283)") == (
        "Bilirkişi ücreti tahmini bir değerdir; kesin tutarı mahkeme belirler.")
    text = plain("Maluliyet oranı (0.12) kaza tarihine göre 'X Yönetmeliği' hükümlerine uygun sağlık kurulu "
                 "raporuyla belirlenmiş olmalıdır")
    assert text.startswith("Maluliyet oranı (%12)") and "X Yönetmeliği" in text


def test_duplicates_are_dropped_and_unknown_text_kept():
    groups = group_warnings(["kusur oranı girilmedi", "kusur oranı girilmedi", "yeni bir uyarı"])
    assert groups["hesap"] == ["Davacının kusur oranı girilmedi; tutardan kusur indirimi yapılmadı.",
                               "Yeni bir uyarı."]
