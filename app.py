from __future__ import annotations

import os
from datetime import datetime
from typing import List

import pandas as pd
import streamlit as st
from sqlalchemy import DateTime, ForeignKey, Integer, String, create_engine, desc, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set")
DEFAULT_QUESTIONS = [
    "この機能は使いやすいですか？",
    "表示速度に満足していますか？",
    "デザインは見やすいですか？",
]


class Base(DeclarativeBase):
    pass


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    question_text: Mapped[str] = mapped_column(String(255), nullable=False)
    last_answer: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class AnswerHistory(Base):
    __tablename__ = "answer_histories"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), nullable=False, index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), nullable=False, index=True)
    answer_value: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


def migrate_schema(engine) -> None:
    """Apply minimal, idempotent migration for existing databases."""
    db_inspector = inspect(engine)
    table_names = set(db_inspector.get_table_names())

    if "answer_histories" not in table_names:
        return

    history_columns = {c["name"] for c in db_inspector.get_columns("answer_histories")}
    needs_submission_column = "submission_id" not in history_columns

    with engine.begin() as conn:
        if needs_submission_column:
            conn.execute(text("ALTER TABLE answer_histories ADD COLUMN submission_id INTEGER"))

            rows = conn.execute(
                text("SELECT id, created_at FROM answer_histories WHERE submission_id IS NULL ORDER BY id")
            ).all()
            for row in rows:
                submission_id = conn.execute(
                    text("INSERT INTO submissions (submitted_at) VALUES (:submitted_at) RETURNING id"),
                    {"submitted_at": row.created_at},
                ).scalar_one()
                conn.execute(
                    text("UPDATE answer_histories SET submission_id = :submission_id WHERE id = :id"),
                    {"submission_id": submission_id, "id": row.id},
                )

            conn.execute(text("ALTER TABLE answer_histories ALTER COLUMN submission_id SET NOT NULL"))
            conn.execute(
                text(
                    "ALTER TABLE answer_histories "
                    "ADD CONSTRAINT fk_answer_histories_submission_id "
                    "FOREIGN KEY (submission_id) REFERENCES submissions(id)"
                )
            )


def create_and_migrate(engine) -> None:
    Base.metadata.create_all(engine)
    migrate_schema(engine)


@st.cache_resource
def get_engine():
    engine = create_engine(DATABASE_URL, future=True, pool_pre_ping=True)
    create_and_migrate(engine)
    return engine


def seed_questions_if_empty(engine) -> None:
    with Session(engine) as session:
        exists = session.scalar(select(Question.id).limit(1))
        if exists is not None:
            return

        session.add_all([Question(question_text=q) for q in DEFAULT_QUESTIONS])
        session.commit()


def fetch_questions(engine) -> List[Question]:
    with Session(engine) as session:
        return list(session.scalars(select(Question).order_by(Question.id)).all())


def save_answers(engine, rows: pd.DataFrame) -> None:
    answer_map = {int(r["id"]): int(r["今回の回答"]) for _, r in rows.iterrows()}

    with Session(engine) as session:
        submission = Submission()
        session.add(submission)
        session.flush()

        questions = session.scalars(select(Question).where(Question.id.in_(answer_map.keys()))).all()
        for q in questions:
            answer = answer_map[q.id]
            q.last_answer = answer
            session.add(
                AnswerHistory(
                    submission_id=submission.id,
                    question_id=q.id,
                    answer_value=answer,
                )
            )

        session.commit()


def fetch_recent_history(engine, limit: int = 30) -> pd.DataFrame:
    with Session(engine) as session:
        rows = session.execute(
            select(
                Submission.id,
                Submission.submitted_at,
                Question.question_text,
                AnswerHistory.answer_value,
            )
            .join(AnswerHistory, AnswerHistory.submission_id == Submission.id)
            .join(Question, Question.id == AnswerHistory.question_id)
            .order_by(desc(Submission.submitted_at), desc(AnswerHistory.id))
            .limit(limit)
        ).all()

    if not rows:
        return pd.DataFrame(columns=["送信ID", "回答時刻", "質問内容", "回答"])

    return pd.DataFrame(
        [
            {
                "送信ID": r.id,
                "回答時刻": r.submitted_at.strftime("%Y-%m-%d %H:%M:%S"),
                "質問内容": r.question_text,
                "回答": r.answer_value,
            }
            for r in rows
        ]
    )


def build_dataframe(questions: List[Question]) -> pd.DataFrame:
    rows = []
    for q in questions:
        prev = q.last_answer
        rows.append(
            {
                "id": q.id,
                "質問内容": q.question_text,
                "前回の回答": "未回答" if prev is None else prev,
                "今回の回答": 3 if prev is None else prev,
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    st.set_page_config(page_title="質問回答アプリ", page_icon="📝", layout="centered")
    st.title("質問回答アプリ")

    engine = get_engine()
    seed_questions_if_empty(engine)

    questions = fetch_questions(engine)
    df = build_dataframe(questions)

    with st.form("answer_form"):
        edited = st.data_editor(
            df,
            hide_index=True,
            use_container_width=True,
            disabled=["id", "質問内容", "前回の回答"],
            column_config={
                "id": None,
                "質問内容": st.column_config.TextColumn("質問内容"),
                "前回の回答": st.column_config.TextColumn("前回の回答"),
                "今回の回答": st.column_config.NumberColumn(
                    "今回の回答",
                    min_value=1,
                    max_value=5,
                    step=1,
                    required=True,
                    help="1〜5の数値で入力してください",
                ),
            },
            key="qa_table",
        )

        submitted = st.form_submit_button("送信")

    if submitted:
        save_answers(engine, edited)
        st.success("回答を保存しました。")
        st.rerun()

    st.subheader("回答履歴（最新30件）")
    st.dataframe(fetch_recent_history(engine), hide_index=True, use_container_width=True)


if __name__ == "__main__":
    main()
