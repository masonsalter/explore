# Topic Sheet Importer

This imports topic folders from `topics/<topic-name>/index.md` into a Google Sheet tab named `main`.

## Google Apps Script

1. Open the Google Sheet.
2. Go to **Extensions > Apps Script**.
3. Paste `google_apps_script/Code.gs`.
4. Either edit the placeholders at the top of `Code.gs`, or preferably use **Project Settings > Script Properties**:
   - `API_TOKEN`: any secret string that matches `GOOGLE_APPS_SCRIPT_TOKEN` in `.env`
   - `SHEET_NAME`: `main`
   - `SPREADSHEET_ID`: optional; only needed for a standalone Apps Script project
5. Deploy as a **Web app** with access set to the account level you need.
6. Put the deployment URL and same token in `.env`.

The sheet must have these headers in row 1:

```text
uuid | topic_name | topic_desc
```

## Run

```powershell
python .\import_topics.py --dry-run
python .\import_topics.py
```

Description sources:

```powershell
python .\import_topics.py --description-source short
python .\import_topics.py --description-source body
python .\import_topics.py --description-source combined
```
