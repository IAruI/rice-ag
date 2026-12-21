# rice.ag LINE bot

Farmers add the LINE account and get all five paddy prices every morning by default (they can narrow it to the varieties they grow under เลือกพันธุ์) with the source (กรมการค้าภายใน) and both dates: the date of the price and when rice.ag last updated it.

Runs on Google Cloud (project `linericeag`, region `asia-southeast1`): two Cloud Run functions, Firestore and Cloud Scheduler. No Cloudflare.

| Piece | What it does |
|---|---|
| `linebot-webhook` | Public. LINE calls it on every follow, tap and message. Checks LINE's signature. Replies are free. |
| `linebot-daily` | Private. Cloud Scheduler calls it at 07:00 Bangkok, Monday to Friday (the function also refuses weekend runs). One message per subscriber, which counts toward the monthly LINE allowance. Every batch is tagged with the statistics unit `morning_YYYYMMDD`. |
| Firestore `subscribers/{userId}` | Chosen varieties and on/off. |
| Prices | `src/static/data/prices.json` from this repo on GitHub, with rice.ag as a fallback. |
| Fertilizer | `src/static/data/fertilizer.json` the same way. On request only (button 3), never pushed: OAE Bangkok wholesale for 8 formulas, or the Tha Bo co-op list if OAE falls behind. |

## What farmers tap or type

A menu sits under the chat at all times (`richmenu.png`, set up by `richmenu.py`; redraw it with `make_richmenu.py`).
Its four cards (two by two) match the number shortcuts, so nobody has to type a word:

- **1** or **ราคา**: latest paddy prices for their varieties (free, any time)
- **2** or **เลือกพันธุ์**: change varieties (the only thing a farmer can customise)
- **3** or **ปุ๋ย**: fertilizer prices, all 8 main formulas in one short message, with the date and source
- **4** or **เว็บ**: link to rice.ag
- **0** or **หยุด** / **เริ่ม**: stop or restart the morning message

Thai digits (๑ ๒ ๓ ๐) work too.
- **สถานะ**: admin only (subscribers, messages used this month, last send)
- **ไอดี**: replies with your own LINE user ID; paste it when `deploy.sh` asks, to become the admin

## Safety rules in the code

- Sends nothing if the newest price is more than 7 days old or the file is broken.
- Sends at most once per day; a retried run cannot message anyone twice (LINE retry keys).
- If the monthly allowance is short, the oldest subscribers get it and the rest are logged.

## Deploy or update

In Google Cloud Shell:

```
git clone https://github.com/IAruI/rice-ag && cd rice-ag/linebot && bash deploy.sh
```

Later updates: `cd rice-ag && git pull && cd linebot && bash deploy.sh`.
New LINE secret or token: `bash deploy.sh --new-keys`.
Send time or mode (`weekdays`, `daily` or `new_data`): edit the top of `deploy.sh`, then run it again.

Open rate of the morning message (LINE counts opens a few days after sending, and only when at least 20 people opened):

```
cd ~/rice-ag/linebot
LINE_TOKEN=$(gcloud secrets versions access latest --secret=LINE_CHANNEL_ACCESS_TOKEN) python3 report.py           # last 7 weekdays
LINE_TOKEN=$(gcloud secrets versions access latest --secret=LINE_CHANNEL_ACCESS_TOKEN) python3 report.py --check   # can this channel use statistics units?
```

## Test

```
python3 linebot/test_bot.py
```
