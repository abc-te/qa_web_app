# Streamlit + SQLAlchemy 質問回答アプリ

## 構成

- `質問内容 / 前回の回答 / 今回の回答` を表で表示
- `今回の回答` 列のみ入力可能
- 入力値は `1〜5` の整数
- 最下部の `送信` ボタンで保存
- DB は PostgreSQL を利用
- DB確認用に pgAdmin4 を利用可能

## テーブル構造（履歴対応）

- `questions`: 質問マスタ（質問文、前回回答）
- `submissions`: 送信単位のヘッダ（送信時刻）
- `answer_histories`: 回答履歴明細（`submission_id` と `question_id` に紐づく回答値）

1回の送信で、`submissions` に1件、`answer_histories` に質問数分のレコードが追加されます。

## 環境変数ファイル（.env）

```bash
cd ~/docker/docker-codex/streamlit-qa-app
cp .env.example .env
```

`.env` に以下を設定してください。

- `POSTGRES_DB`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`
- `DATABASE_URL`
- `PGADMIN_DEFAULT_EMAIL`
- `PGADMIN_DEFAULT_PASSWORD`

## Docker Compose で起動

```bash
cd ~/docker/docker-codex/streamlit-qa-app
docker compose up --build
```

起動後:

- アプリ: <http://localhost:8501>
- pgAdmin4: <http://localhost:5050>

## pgAdmin から DB に接続する設定

- Host: `db`
- Port: `5432`
- Database: `.env` の `POSTGRES_DB`
- Username: `.env` の `POSTGRES_USER`
- Password: `.env` の `POSTGRES_PASSWORD`

## 停止

```bash
docker compose down
```

## 補足

- `.env` は `.gitignore` によりコミット対象外
- PostgreSQL の永続データは Docker ボリューム `pgdata` に保存
- pgAdmin の設定データは Docker ボリューム `pgadmin-data` に保存
- 既存DBが古い構造でも、アプリ起動時に自動マイグレーション（`submission_id` 追加とバックフィル）を実行
