const DEFAULT_SHEET_NAME = 'main';
const HEADER_UUID = 'uuid';
const HEADER_TOPIC_NAME = 'topic_name';
const HEADER_TOPIC_DESC = 'topic_desc';

// Optional local placeholders. Script Properties override these values.
// Preferred setup: Apps Script > Project Settings > Script Properties.
// Leave blank when this Apps Script is created from the Google Sheet.
// Set only when deploying this as a standalone Apps Script project.
const CONFIG_SPREADSHEET_ID = '';
const CONFIG_API_TOKEN = 'PASTE_YOUR_SHARED_SECRET_TOKEN_HERE';
const CONFIG_SHEET_NAME = 'main';

function doGet(e) {
  try {
    requireToken_(e);

    const action = (e.parameter.action || 'topics').toLowerCase();
    if (action !== 'topics') {
      return json_({ ok: false, error: `Unsupported action: ${action}` }, 400);
    }

    const sheet = getSheet_(e.parameter.sheetName);
    const indexes = getHeaderIndexes_(sheet);
    const rows = getDataRows_(sheet);
    const topics = rows
      .map((row) => row[indexes.topicName])
      .filter((topicName) => String(topicName || '').trim() !== '');

    return json_({ ok: true, topics });
  } catch (err) {
    return json_({ ok: false, error: err.message }, 500);
  }
}

function doPost(e) {
  try {
    const payload = parsePayload_(e);
    requireToken_(e, payload);

    const action = String(payload.action || 'appendTopics').toLowerCase();
    if (action !== 'appendtopics') {
      return json_({ ok: false, error: `Unsupported action: ${payload.action}` }, 400);
    }

    const sheet = getSheet_(payload.sheetName);
    const indexes = getHeaderIndexes_(sheet);
    const rows = getDataRows_(sheet);
    const existing = new Set(
      rows
        .map((row) => normalizeTopic_(row[indexes.topicName]))
        .filter((topicName) => topicName !== '')
    );

    const incomingTopics = Array.isArray(payload.topics) ? payload.topics : [];
    const appendRows = [];
    const added = [];
    const skipped = [];

    incomingTopics.forEach((topic) => {
      const topicName = String(topic.topic_name || topic.topicName || '').trim();
      const topicDesc = String(topic.topic_desc || topic.topicDesc || '').trim();
      const normalized = normalizeTopic_(topicName);

      if (!normalized || existing.has(normalized)) {
        if (topicName) skipped.push(topicName);
        return;
      }

      const row = [];
      row[indexes.uuid] = topic.uuid || Utilities.getUuid();
      row[indexes.topicName] = topicName;
      row[indexes.topicDesc] = topicDesc;

      appendRows.push(row);
      added.push(topicName);
      existing.add(normalized);
    });

    if (appendRows.length > 0) {
      const width = Math.max(sheet.getLastColumn(), indexes.maxIndex + 1);
      const values = appendRows.map((row) => {
        const normalizedRow = new Array(width).fill('');
        Object.keys(row).forEach((key) => {
          normalizedRow[Number(key)] = row[key];
        });
        return normalizedRow;
      });

      sheet
        .getRange(sheet.getLastRow() + 1, 1, values.length, width)
        .setValues(values);
    }

    return json_({
      ok: true,
      added,
      skipped,
      addedCount: added.length,
      skippedCount: skipped.length,
    });
  } catch (err) {
    return json_({ ok: false, error: err.message }, 500);
  }
}

function getSheet_(sheetName) {
  const spreadsheetId =
    PropertiesService.getScriptProperties().getProperty('SPREADSHEET_ID') ||
    CONFIG_SPREADSHEET_ID;

  const spreadsheet = spreadsheetId
    ? SpreadsheetApp.openById(spreadsheetId)
    : SpreadsheetApp.getActiveSpreadsheet();

  if (!spreadsheet) {
    throw new Error('No active spreadsheet found. Create this script from the Google Sheet or set SPREADSHEET_ID.');
  }
  const name =
    sheetName ||
    PropertiesService.getScriptProperties().getProperty('SHEET_NAME') ||
    CONFIG_SHEET_NAME ||
    DEFAULT_SHEET_NAME;
  const sheet = spreadsheet.getSheetByName(name);

  if (!sheet) {
    throw new Error(`Sheet not found: ${name}`);
  }

  return sheet;
}

function getHeaderIndexes_(sheet) {
  const lastColumn = sheet.getLastColumn();
  if (lastColumn < 1) {
    throw new Error('Sheet is empty. Add headers: uuid, topic_name, topic_desc');
  }

  const headers = sheet
    .getRange(1, 1, 1, lastColumn)
    .getValues()[0]
    .map((header) => String(header || '').trim());

  const uuid = headers.indexOf(HEADER_UUID);
  const topicName = headers.indexOf(HEADER_TOPIC_NAME);
  const topicDesc = headers.indexOf(HEADER_TOPIC_DESC);

  if (uuid === -1 || topicName === -1 || topicDesc === -1) {
    throw new Error('Missing required headers: uuid, topic_name, topic_desc');
  }

  return {
    uuid,
    topicName,
    topicDesc,
    maxIndex: Math.max(uuid, topicName, topicDesc),
  };
}

function getDataRows_(sheet) {
  const lastRow = sheet.getLastRow();
  const lastColumn = sheet.getLastColumn();
  if (lastRow < 2) return [];

  return sheet.getRange(2, 1, lastRow - 1, lastColumn).getValues();
}

function parsePayload_(e) {
  if (!e.postData || !e.postData.contents) return {};

  try {
    return JSON.parse(e.postData.contents);
  } catch (err) {
    throw new Error('POST body must be valid JSON');
  }
}

function requireToken_(e, payload) {
  const expectedToken =
    PropertiesService.getScriptProperties().getProperty('API_TOKEN') ||
    CONFIG_API_TOKEN;

  if (!expectedToken || expectedToken === 'PASTE_YOUR_SHARED_SECRET_TOKEN_HERE') {
    throw new Error('Missing API_TOKEN. Set Script Property API_TOKEN or CONFIG_API_TOKEN.');
  }

  const actualToken =
    (payload && payload.token) ||
    (e && e.parameter && e.parameter.token) ||
    '';

  if (actualToken !== expectedToken) {
    throw new Error('Unauthorized');
  }
}

function normalizeTopic_(topicName) {
  return String(topicName || '').trim().toLowerCase();
}

function json_(body) {
  return ContentService
    .createTextOutput(JSON.stringify(body))
    .setMimeType(ContentService.MimeType.JSON);
}
