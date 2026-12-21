#!/usr/bin/env bash
# rice.ag LINE bot: set up or update everything on Google Cloud (project linericeag).
# Run in Google Cloud Shell:
#   git clone https://github.com/IAruI/rice-ag && cd rice-ag/linebot && bash deploy.sh
# Safe to run again after any code change. Add --new-keys to replace the LINE secret and token.
set -euo pipefail

PROJECT=linericeag
REGION=asia-southeast1     # Singapore, the closest region to Thailand for these services
SCHEDULE="0 7 * * 1-5"     # when the morning message goes out: 07:00 Monday-Friday, Bangkok time
SEND_TIME_LABEL="07:00"    # the time the bot tells farmers; keep in step with SCHEDULE
SEND_MODE=weekdays         # weekdays = Mon-Fri (the bot also refuses weekend runs); daily = every day; new_data = only days with a new DIT price
RUNTIME=python312
SECRETS=(LINE_CHANNEL_SECRET LINE_CHANNEL_ACCESS_TOKEN)

cd "$(dirname "$0")"
gcloud config set project "$PROJECT" >/dev/null

echo "== 1/8 Turning on Google Cloud services (the first run takes a few minutes)"
gcloud services enable compute.googleapis.com cloudfunctions.googleapis.com run.googleapis.com \
  cloudbuild.googleapis.com artifactregistry.googleapis.com firestore.googleapis.com \
  secretmanager.googleapis.com cloudscheduler.googleapis.com iam.googleapis.com

echo "== 2/8 Firestore database (stores who wants which rice)"
if ! gcloud firestore databases describe --database='(default)' >/dev/null 2>&1; then
  gcloud firestore databases create --database='(default)' --location="$REGION" --type=firestore-native
fi

echo "== 3/8 LINE keys (you type them here; they go to Secret Manager and are not shown)"
for NAME in "${SECRETS[@]}"; do
  EXISTS=1; gcloud secrets describe "$NAME" >/dev/null 2>&1 || EXISTS=0
  if [ "$EXISTS" = 0 ] || [ "${1:-}" = "--new-keys" ]; then
    read -rsp "Paste $NAME and press Enter: " VALUE; echo
    if [ -z "$VALUE" ]; then echo "Nothing pasted. Stopping."; exit 1; fi
    if [ "$EXISTS" = 0 ]; then
      printf '%s' "$VALUE" | gcloud secrets create "$NAME" --replication-policy=automatic --data-file=- >/dev/null
    else
      printf '%s' "$VALUE" | gcloud secrets versions add "$NAME" --data-file=- >/dev/null
    fi
    unset VALUE
  fi
done

ADMIN_FILE="$HOME/.riceag_linebot_admin"
if [ -z "${ADMIN_USER_ID:-}" ] && [ -f "$ADMIN_FILE" ]; then ADMIN_USER_ID=$(cat "$ADMIN_FILE"); fi
if [ -z "${ADMIN_USER_ID:-}" ]; then
  read -rp "Your own LINE user ID, so only you can use the 'สถานะ' command (after deploying, send 'ไอดี' to the bot to get it). Enter to skip: " ADMIN_USER_ID
fi
if [ -n "${ADMIN_USER_ID:-}" ]; then echo "$ADMIN_USER_ID" > "$ADMIN_FILE"; fi

echo "== 4/8 Service accounts and permissions"
RUN_SA="linebot-runtime@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA="linebot-scheduler@${PROJECT}.iam.gserviceaccount.com"
NEW_SA=0
if ! gcloud iam service-accounts describe "$RUN_SA" >/dev/null 2>&1; then
  gcloud iam service-accounts create linebot-runtime --display-name="rice.ag LINE bot"; NEW_SA=1
fi
if ! gcloud iam service-accounts describe "$SCHED_SA" >/dev/null 2>&1; then
  gcloud iam service-accounts create linebot-scheduler --display-name="rice.ag LINE bot daily trigger"; NEW_SA=1
fi
if [ "$NEW_SA" = 1 ]; then sleep 15; fi   # new accounts take a moment to be usable
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$RUN_SA" \
  --role=roles/datastore.user --condition=None >/dev/null
for NAME in "${SECRETS[@]}"; do
  gcloud secrets add-iam-policy-binding "$NAME" --member="serviceAccount:$RUN_SA" \
    --role=roles/secretmanager.secretAccessor >/dev/null
done

COMMON=(--gen2 --region="$REGION" --runtime="$RUNTIME" --source=. --trigger-http --run-service-account="$RUN_SA"
  --set-secrets="LINE_CHANNEL_SECRET=LINE_CHANNEL_SECRET:latest,LINE_CHANNEL_ACCESS_TOKEN=LINE_CHANNEL_ACCESS_TOKEN:latest"
  --set-env-vars="SEND_MODE=$SEND_MODE,SEND_TIME_LABEL=$SEND_TIME_LABEL,ADMIN_USER_ID=${ADMIN_USER_ID:-}"
  --memory=256Mi --quiet)

echo "== 5/8 Deploying the webhook (LINE calls this when a farmer taps or types)"
gcloud functions deploy linebot-webhook "${COMMON[@]}" --entry-point=webhook --allow-unauthenticated --timeout=30s

echo "== 6/8 Deploying the daily sender (only the scheduler may call it)"
gcloud functions deploy linebot-daily "${COMMON[@]}" --entry-point=daily_send --no-allow-unauthenticated --timeout=300s
gcloud functions add-invoker-policy-binding linebot-daily --region="$REGION" \
  --member="serviceAccount:$SCHED_SA" >/dev/null

echo "== 7/8 Daily schedule"
DAILY_URL=$(gcloud functions describe linebot-daily --v2 --region="$REGION" --format='value(serviceConfig.uri)')
JOB=(--location="$REGION" --schedule="$SCHEDULE" --time-zone="Asia/Bangkok" --uri="$DAILY_URL" --http-method=POST
  --oidc-service-account-email="$SCHED_SA" --oidc-token-audience="$DAILY_URL"
  --attempt-deadline=320s --max-retry-attempts=2 --min-backoff=300s)
if gcloud scheduler jobs describe linebot-daily --location="$REGION" >/dev/null 2>&1; then
  gcloud scheduler jobs update http linebot-daily "${JOB[@]}" >/dev/null
else
  gcloud scheduler jobs create http linebot-daily "${JOB[@]}" >/dev/null
fi

echo "== 8/8 Menu buttons under the chat"
LINE_TOKEN=$(gcloud secrets versions access latest --secret=LINE_CHANNEL_ACCESS_TOKEN) python3 richmenu.py

WEBHOOK_URL=$(gcloud functions describe linebot-webhook --v2 --region="$REGION" --format='value(serviceConfig.uri)')
echo
echo "Done. Daily send: $SCHEDULE Bangkok time, mode: $SEND_MODE"
echo "Paste this into LINE Official Account Manager > Settings > Messaging API > Webhook URL, then Save:"
echo
echo "    $WEBHOOK_URL"
echo
