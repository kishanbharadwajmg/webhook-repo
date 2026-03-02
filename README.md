# webhook-repo

Flask + MongoDB webhook receiver for GitHub events.
Built for the TechStaX Developer Assessment.

## What This Does

- Receives GitHub webhook events (Push, Pull Request, Merge)
- Stores them in MongoDB
- Serves a UI that polls MongoDB every 15 seconds and displays formatted messages

---

## Project Structure

```
webhook-repo/
├── app.py              ← Flask backend
├── requirements.txt    ← Python dependencies
├── templates/
│   └── index.html      ← UI (HTML + JS)
└── README.md
```

---

## Prerequisites

Make sure you have these installed:

| Tool | How to check |
|------|-------------|
| Python 3.8+ | `python --version` |
| pip | `pip --version` |
| MongoDB (running locally) | `mongod --version` |
| ngrok | `ngrok --version` |

---

## Step 1: Install Python Dependencies

```bash
cd webhook-repo
pip install -r requirements.txt
```

---

## Step 2: Start MongoDB

Make sure MongoDB is running on the default port (27017).

**On Windows:**
```bash
mongod
```

**On Mac (with Homebrew):**
```bash
brew services start mongodb-community
```

---

## Step 3: Run the Flask App

```bash
python app.py
```

You should see:
```
 * Running on http://127.0.0.1:5000
 * Debug mode: on
```

Open your browser at `http://localhost:5000` to see the UI.

---

## Step 4: Expose Flask to the Internet with ngrok

GitHub needs a public URL to send webhook events to.
Since our Flask runs on `localhost`, we use **ngrok** to create a tunnel.

```bash
ngrok http 5000
```

ngrok will show something like:
```
Forwarding  https://abc123.ngrok-free.app -> http://localhost:5000
```

Copy the `https://...ngrok-free.app` URL. This is your public webhook URL.

> **Important:** Every time you restart ngrok, you get a new URL.
> You will need to update the webhook in GitHub settings if that happens.

---

## Step 5: Configure GitHub Webhook in action-repo

1. Go to your **action-repo** on GitHub
2. Click **Settings** → **Webhooks** → **Add webhook**
3. Fill in:
   - **Payload URL:** `https://YOUR-NGROK-URL/webhook`
   - **Content type:** `application/json`
   - **Secret:** *(leave blank for now)*
   - **Which events?** Select: `Pushes` and `Pull requests`
4. Click **Add webhook**

GitHub will send a ping event to test the connection. You'll see a green tick if it works.

---

## Step 6: Test It

### Test PUSH:
```bash
# Inside action-repo
echo "test" >> test.txt
git add test.txt
git commit -m "test push"
git push origin main
```

Check the UI at `http://localhost:5000` — you should see:
> "your-username" pushed to "main" on [timestamp]

### Test PULL REQUEST:
1. Create a new branch in action-repo
2. Make a commit on that branch
3. Open a Pull Request on GitHub

You should see the PR event appear in the UI.

### Test MERGE:
1. Merge the Pull Request on GitHub

You should see the MERGE event appear in the UI.

---

## API Endpoints

| Method | URL | Description |
|--------|-----|-------------|
| GET | `/` | Serves the UI |
| POST | `/webhook` | Receives GitHub webhook events |
| GET | `/events` | Returns all stored events as JSON |

---

## MongoDB

- **Database:** `webhook_db`
- **Collection:** `events`
- **Schema:**

```json
{
  "_id": "ObjectId (auto)",
  "request_id": "string (commit SHA or PR number)",
  "author": "string (GitHub username)",
  "action": "PUSH | PULL_REQUEST | MERGE",
  "from_branch": "string | null",
  "to_branch": "string",
  "timestamp": "string (formatted UTC)"
}
```

---

## Common Issues

**Flask says `ModuleNotFoundError: No module named 'flask'`**
→ Run `pip install -r requirements.txt`

**MongoDB connection error**
→ Make sure `mongod` is running. Try `mongod --dbpath /data/db`

**Webhook not receiving events**
→ Check ngrok is running. Make sure the GitHub webhook URL ends in `/webhook`

**Events not showing in UI**
→ Open browser console (F12). Check for fetch errors. Make sure Flask is running.
