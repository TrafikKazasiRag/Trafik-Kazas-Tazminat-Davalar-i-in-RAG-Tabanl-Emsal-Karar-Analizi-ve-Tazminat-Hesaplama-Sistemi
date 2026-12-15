"""Analiz isteği ve sonucu."""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

GENDERS = ("E", "K")
INCOME_BASES = ("net", "brut", "asgari", "bilinmiyor")
EMPLOYMENT_STATUSES = ("calisiyor", "emekli", "calismiyor")
METHODS = ("genel_sartlar", "yargitay")
CAREGIVER_RATIOS = (0.5, 1.0)
CASE_TYPES = ("yaralanma", "olum", "hasar")
ACCIDENT_TYPES = (
    "carpisma",
    "yaya_carpmasi",
    "tek_tarafli",
    "park_halindeki_arac",
    "diger",
)
FAULT_SOURCES = ("rapor", "bilinmiyor")
ALLOWED_PLAINTIFF_FAULTS = (
    Decimal("0"),
    Decimal("0.25"),
    Decimal("0.5"),
    Decimal("0.75"),
    Decimal("1"),
)


@dataclass
class CaseInput:
    narrative: str = ""
    # --- dava ve kaza türü ---
    case_type: str | None = None             # "yaralanma" | "olum" | "hasar"
    accident_type: str | None = None         # "carpisma" | "yaya_carpmasi" | "tek_tarafli" | "park_halindeki_arac" | "diger"
    # --- kişi ---
    age: int | None = None                   # KAZA TARİHİNDEKİ yaş
    gender: str | None = None                # "E" | "K" (yaşam tabloları cinsiyete göre)
    employment_status: str | None = None     # "calisiyor" | "emekli" | "calismiyor"
    # --- gelir ---
    monthly_income: float | None = None
    income_basis: str | None = None          # "net" | "brut" | "asgari" | "bilinmiyor"
    # --- yaralanma ve masraflar ---
    injury_type: str | None = None
    disability_rate: float | None = None     # kalıcı maluliyet oranı, 0-1
    temporary_incapacity_months: float | None = None
    caregiver_months: float | None = None
    caregiver_ratio: float | None = None     # 0.5 | 1.0
    caregiver_lifelong: bool = False         # ömür boyu bakıcı ihtiyacı (açık alan)
    treatment_costs: float | None = None
    sgk_treatment_covered: float | None = None  # SGK tarafından karşılanan tedavi gideri
    # --- kusur ---
    plaintiff_fault: float | None = None     # davacı kusur oranı, 0-1
    fault_source: str | None = None          # "rapor" | "bilinmiyor"
    # --- tarih ve poliçe ---
    accident_date: date | None = None
    calculation_date: date | None = None     # hesap tarihi; boşsa bugün
    policy_date: date | None = None
    policy_limit: float | None = None
    # --- yöntem ---
    method: str | None = None


@dataclass
class Citation:
    decision_id: str
    chunk_id: str
    quote: str


@dataclass
class AnalysisResult:
    summary: str
    citations: list[Citation] = field(default_factory=list)
    compensation: dict = field(default_factory=dict)
    costs: dict = field(default_factory=dict)
    risk: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def validate_case(case: CaseInput) -> tuple[list[str], list[str]]:
    """(hatalar, uyarılar) döner. Hata varsa hesap yapılmaz, uyarı varsa varsayımla devam edilir."""
    errors: list[str] = []
    warnings: list[str] = []

    if case.disability_rate is not None and not 0 <= case.disability_rate <= 1:
        errors.append("disability_rate 0 ile 1 arasında olmalı")
    if case.plaintiff_fault is not None:
        try:
            fault_dec = Decimal(str(case.plaintiff_fault))
        except InvalidOperation:
            errors.append("plaintiff_fault yalnızca %0, %25, %50, %75 veya %100 (0, 0.25, 0.5, 0.75, 1) olabilir")
        else:
            if fault_dec not in ALLOWED_PLAINTIFF_FAULTS:
                errors.append(
                    "plaintiff_fault yalnızca %0, %25, %50, %75 veya %100 (0, 0.25, 0.5, 0.75, 1) olabilir"
                )
    if case.age is not None and not 0 <= case.age <= 120:
        errors.append("age 0-120 arasında olmalı")
    for name in (
        "monthly_income",
        "treatment_costs",
        "sgk_treatment_covered",
        "temporary_incapacity_months",
        "caregiver_months",
        "policy_limit",
    ):
        value = getattr(case, name)
        if value is not None and value < 0:
            errors.append(f"{name} negatif olamaz")
    choices = {
        "case_type": CASE_TYPES,
        "accident_type": ACCIDENT_TYPES,
        "fault_source": FAULT_SOURCES,
        "gender": GENDERS,
        "income_basis": INCOME_BASES,
        "employment_status": EMPLOYMENT_STATUSES,
        "method": METHODS,
        "caregiver_ratio": CAREGIVER_RATIOS,
    }
    for name, allowed in choices.items():
        value = getattr(case, name)
        if value is not None and value not in allowed:
            errors.append(f"{name} şunlardan biri olmalı: {allowed}")
    if case.accident_date and case.calculation_date and case.accident_date > case.calculation_date:
        errors.append("accident_date, calculation_date'ten sonra olamaz")

    if case.accident_date is None:
        warnings.append("Kaza tarihi girilmedi: güncel kurallar kullanılacak")
    if case.gender is None:
        warnings.append("Cinsiyet girilmedi: yaşam tablosu için varsayım gerekir")
    if case.monthly_income is None or case.income_basis == "bilinmiyor":
        warnings.append("Gelir bilinmiyor: asgari ücret kullanılacak")
    elif case.income_basis is None:
        warnings.append("Gelir türü (net/brüt) belirtilmedi")
    if case.disability_rate is None:
        warnings.append("Maluliyet oranı yok: sürekli iş göremezlik hesaplanmayacak")
    return errors, warnings
