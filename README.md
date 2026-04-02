# Family AI Assistant (Telegram + GCP)

A private, serverless family assistant deployed on **Google Cloud Functions (2nd gen)** and accessed via **Telegram**.

- **LLM**: Vertex AI Gemini (default: `gemini-2.5-flash`)
- **Context**: text files loaded from a GCS bucket and “stuffed” into system instructions
- **Calendar**: Google Calendar API tool calling (create + search/list events)
- **Security**: hard allowlist of Telegram `user_id`s

## Repository layout

`family-agent/` contains the Cloud Function source.

- `family-agent/main.py`: Telegram webhook handler
- `family-agent/agent/gemini_client.py`: Vertex AI chat + tool loop
- `family-agent/agent/tools.py`: Calendar tools (create + search/list)
- `family-agent/services/gcs_loader.py`: loads GCS context files
- `family-agent/services/telegram_client.py`: replies to Telegram
- `family-agent/deploy.sh`: deploy script (loads `../.env` automatically)

## Prerequisites

- A Telegram account
- A Google Cloud project with billing enabled
- `gcloud` CLI installed and authenticated

## 1) Telegram setup

### Create a bot token

1. Chat with [@BotFather](https://t.me/BotFather)
2. Run `/newbot`
3. Save the token as `TELEGRAM_BOT_TOKEN`

### Get your Telegram numeric user id

Message [@userinfobot](https://t.me/userinfobot) (or [@RawDataBot](https://t.me/RawDataBot)) and copy your `Id`.

You will put that number into `ALLOWED_TELEGRAM_USER_IDS`.

## 2) Google Cloud setup

### Create/select a project

- Console: `https://console.cloud.google.com/` → create a project
- Project **ID** looks like `my-project-id` (not the numeric project number)

### Install + authenticate gcloud

Install: `https://cloud.google.com/sdk/docs/install`

Then:

```bash
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
```

### Enable required APIs

```bash
gcloud services enable \
  cloudfunctions.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  run.googleapis.com \
  aiplatform.googleapis.com \
  storage.googleapis.com \
  calendar-json.googleapis.com
```

## 3) Create a GCS bucket for context

Create a bucket (name must be globally unique):

```bash
gcloud storage buckets create gs://family-context-bucket-YOURNAME --location=us-central1
```

Upload your `.txt` context files:

```bash
gcloud storage cp ./your-file.txt gs://family-context-bucket-YOURNAME/
```

Grant the Cloud Functions runtime service account read access (bucket-level):
- Role: **Storage Object Viewer**
- Principal is usually: `PROJECT_NUMBER-compute@developer.gserviceaccount.com`

## 4) Calendar setup (so scheduling works)

1. Pick/create a Google Calendar and copy its **Calendar ID**
2. Share that calendar with the function’s service account email (same as above)
3. Permission: **Make changes to events** (and ideally “See all event details”)

## 5) Configure local environment (secrets stay local)

Create a repo-root `.env` (next to this `README.md`). It is **gitignored**.

You can start by copying `.env.example` → `.env` and filling values.

## 6) Deploy

From the `family-agent/` directory:

```bash
cd family-agent
./deploy.sh
```

Notes:
- `deploy.sh` automatically loads `../.env` if present.
- Set `REGION` to the Cloud Functions region you want (example: `us-west1`).
- Set `VERTEX_LOCATION` to a Vertex AI region where the model is available (commonly `us-central1`).

## 7) Set the Telegram webhook

Get the service URL:

```bash
gcloud functions describe family-agent --gen2 --region="$REGION" --format='value(serviceConfig.uri)'
```

Set webhook (token comes from your `.env`):

```bash
curl "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook?url=$FUNCTION_URL"
curl "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/getWebhookInfo"
```

## 8) Test

In Telegram, open your bot and send:

- “What is 1+1”
- “Create an appointment: Dentist on April 30, 2026 9am for 45 minutes at Puget Sound Dental”
- “List all events on April 30, 2026”
- “When is the Turkey trip?”

## Troubleshooting

- **403 Forbidden**: your `ALLOWED_TELEGRAM_USER_IDS` doesn’t include your Telegram numeric id.
- **No calendar events found**: verify you are looking at the calendar matching `GOOGLE_CALENDAR_ID`, and that the calendar is shared with the function service account.
- **Vertex errors**: ensure API enabled + service account has `roles/aiplatform.user`.

## Security notes

- Never commit `.env` (it’s gitignored).
- Prefer Secret Manager for `TELEGRAM_BOT_TOKEN` in production.

