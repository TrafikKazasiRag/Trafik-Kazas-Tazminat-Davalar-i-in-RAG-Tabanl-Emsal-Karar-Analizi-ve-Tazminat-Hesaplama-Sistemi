"""PostgreSQL CRUD ve upsert işlemleri için repository katmanı."""
from dataclasses import asdict
from datetime import date
from decimal import Decimal
import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from trafikrag.db.models import (
    DecisionRecord,
    ExtractedFactsRecord,
    ReportRecord,
    UserRecord,
)
from trafikrag.domain.analysis import AnalysisResult, CaseInput
from trafikrag.domain.decision import Decision, Section
from trafikrag.domain.facts import ExtractedFacts


def _json_safe(obj):
    """Dataclass sözlüklerindeki date, Decimal, tuple vb. nesneleri JSON uyumlu hale getirir."""
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


class DecisionRepository:
    """`decisions` tablosu için okuma/yazma işlemleri."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def to_domain(record: DecisionRecord) -> Decision:
        sections = [
            Section(kind=s.get("kind", ""), text=s.get("text", ""))
            for s in (record.sections or [])
        ]
        return Decision(
            id=record.id,
            court=record.court,
            esas_no=record.esas_no,
            karar_no=record.karar_no,
            date=record.date,
            source_url=record.source_url,
            sections=sections,
        )

    def upsert(self, decision: Decision, topics: list[str] | None = None) -> DecisionRecord:
        self.upsert_many([decision], topics_by_id={decision.id: topics or []} if topics is not None else None)
        record = self._session.get(DecisionRecord, decision.id)
        assert record is not None
        return record

    def upsert_many(
        self,
        decisions: list[Decision],
        topics_by_id: dict[str, list[str]] | None = None,
    ) -> int:
        if not decisions:
            return 0
        topics_map = topics_by_id or {}
        rows = [
            {
                "id": d.id,
                "court": d.court,
                "esas_no": d.esas_no,
                "karar_no": d.karar_no,
                "date": d.date,
                "source_url": d.source_url,
                "topics": list(topics_map.get(d.id, [])),
                "sections": [{"kind": s.kind, "text": s.text} for s in d.sections],
            }
            for d in decisions
        ]
        stmt = pg_insert(DecisionRecord).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[DecisionRecord.id],
            set_={
                "court": stmt.excluded.court,
                "esas_no": stmt.excluded.esas_no,
                "karar_no": stmt.excluded.karar_no,
                "date": stmt.excluded.date,
                "source_url": stmt.excluded.source_url,
                "topics": stmt.excluded.topics,
                "sections": stmt.excluded.sections,
            },
        )
        self._session.execute(stmt)
        self._session.flush()
        return len(rows)

    def get(self, decision_id: str) -> DecisionRecord | None:
        return self._session.get(DecisionRecord, decision_id)

    def list(
        self,
        *,
        court: str | None = None,
        topic: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DecisionRecord]:
        stmt = select(DecisionRecord)
        if court:
            stmt = stmt.where(DecisionRecord.court == court)
        if topic:
            stmt = stmt.where(DecisionRecord.topics.contains([topic]))
        if date_from:
            stmt = stmt.where(DecisionRecord.date >= date_from)
        if date_to:
            stmt = stmt.where(DecisionRecord.date <= date_to)
        stmt = stmt.order_by(DecisionRecord.date.desc(), DecisionRecord.id).limit(limit).offset(offset)
        return list(self._session.scalars(stmt))

    def count(self) -> int:
        return int(self._session.scalar(select(func.count()).select_from(DecisionRecord)) or 0)

    def delete(self, decision_id: str) -> bool:
        record = self.get(decision_id)
        if record is None:
            return False
        self._session.delete(record)
        self._session.flush()
        return True


class FactsRepository:
    """`extracted_facts` tablosu için okuma/yazma işlemleri."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def to_domain(record: ExtractedFactsRecord) -> ExtractedFacts:
        return ExtractedFacts(
            decision_id=record.decision_id,
            plaintiff_fault=record.plaintiff_fault,
            defendant_fault=record.defendant_fault,
            disability_rate=record.disability_rate,
            injury_type=record.injury_type,
            awarded_items=dict(record.awarded_items or {}),
            outcome=record.outcome,
            accident_date=record.accident_date,
            age_at_accident=record.age_at_accident,
            gender=record.gender,
            monthly_income=record.monthly_income,
            temporary_incapacity_months=record.temporary_incapacity_months,
            caregiver_months=record.caregiver_months,
            life_table=record.life_table,
            evidence=dict(record.evidence or {}),
        )

    def upsert(self, facts: ExtractedFacts) -> ExtractedFactsRecord:
        payload = asdict(facts)
        stmt = pg_insert(ExtractedFactsRecord).values(**payload)
        update_cols = {
            key: getattr(stmt.excluded, key)
            for key in payload
            if key != "decision_id"
        }
        update_cols["updated_at"] = func.now()
        stmt = stmt.on_conflict_do_update(
            index_elements=[ExtractedFactsRecord.decision_id],
            set_=update_cols,
        )
        self._session.execute(stmt)
        self._session.flush()
        record = self._session.get(ExtractedFactsRecord, facts.decision_id)
        assert record is not None
        return record

    def get(self, decision_id: str) -> ExtractedFactsRecord | None:
        return self._session.get(ExtractedFactsRecord, decision_id)

    def list_by_outcome(self, outcome: str, *, limit: int = 100) -> list[ExtractedFactsRecord]:
        stmt = (
            select(ExtractedFactsRecord)
            .where(ExtractedFactsRecord.outcome == outcome)
            .limit(limit)
        )
        return list(self._session.scalars(stmt))

    def delete(self, decision_id: str) -> bool:
        record = self.get(decision_id)
        if record is None:
            return False
        self._session.delete(record)
        self._session.flush()
        return True


class UserRepository:
    """`users` tablosu için okuma/yazma işlemleri."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        email: str,
        password_hash: str,
        full_name: str | None = None,
        role: str = "user",
    ) -> UserRecord:
        user = UserRecord(
            email=email.strip().lower(),
            password_hash=password_hash,
            full_name=full_name,
            role=role,
        )
        self._session.add(user)
        self._session.flush()
        return user

    def get_by_id(self, user_id: uuid.UUID) -> UserRecord | None:
        return self._session.get(UserRecord, user_id)

    def get_by_email(self, email: str) -> UserRecord | None:
        stmt = select(UserRecord).where(UserRecord.email == email.strip().lower())
        return self._session.scalar(stmt)

    def set_active(self, user_id: uuid.UUID, is_active: bool) -> UserRecord | None:
        user = self.get_by_id(user_id)
        if user is None:
            return None
        user.is_active = is_active
        self._session.flush()
        return user


class ReportRepository:
    """`reports` tablosu için okuma/yazma işlemleri."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        case_input: CaseInput | dict,
        result: AnalysisResult | dict,
        user_id: uuid.UUID | None = None,
        title: str | None = None,
    ) -> ReportRecord:
        input_dict = _json_safe(asdict(case_input) if isinstance(case_input, CaseInput) else case_input)
        result_dict = _json_safe(asdict(result) if isinstance(result, AnalysisResult) else result)

        report = ReportRecord(
            user_id=user_id,
            title=title,
            case_input=input_dict,
            summary=result_dict.get("summary", ""),
            citations=result_dict.get("citations", []),
            compensation=result_dict.get("compensation", {}),
            costs=result_dict.get("costs", {}),
            risk=result_dict.get("risk", {}),
            warnings=result_dict.get("warnings", []),
        )
        self._session.add(report)
        self._session.flush()
        return report

    def get(self, report_id: uuid.UUID) -> ReportRecord | None:
        return self._session.get(ReportRecord, report_id)

    def list_by_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> list[ReportRecord]:
        stmt = (
            select(ReportRecord)
            .where(ReportRecord.user_id == user_id)
            .order_by(ReportRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.scalars(stmt))

    def list_recent(self, *, limit: int = 20, offset: int = 0) -> list[ReportRecord]:
        stmt = (
            select(ReportRecord)
            .order_by(ReportRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.scalars(stmt))

    def delete(self, report_id: uuid.UUID) -> bool:
        report = self.get(report_id)
        if report is None:
            return False
        self._session.delete(report)
        self._session.flush()
        return True
