# =============================================================================
# app.py — Main Flask Application for webhook-repo
#
# What this file does:
#   1. Receives GitHub webhook events at POST /webhook
#   2. Stores them to MongoDB after extracting the needed fields
#   3. Serves all stored events via GET /events (used by the UI)
#   4. Serves the UI page at GET /
#
# Flow: GitHub → POST /webhook → MongoDB → GET /events → UI
# =============================================================================

from flask import Flask, request, jsonify, render_template
from pymongo import MongoClient
from datetime import datetime, timezone

# Create the Flask app
# __name__ tells Flask where to look for templates and static files
app = Flask(__name__)

# =============================================================================
# STEP 5: MongoDB Connection
#
# PyMongo connects to a locally running MongoDB instance.
# "webhook_db"   → the database name (MongoDB creates it automatically)
# "events"       → the collection name (like a table in SQL)
# =============================================================================
client = MongoClient("mongodb://localhost:27017/")
db = client["webhook_db"]
collection = db["events"]


# =============================================================================
# Helper Function: parse_and_format_timestamp
#
# WHY: GitHub sends timestamps in ISO 8601 format with timezone info.
# Examples:
#   "2021-04-01T21:30:00+05:30"  (push event — has timezone offset)
#   "2021-04-01T09:00:00Z"       (pull_request — Z means UTC)
#
# We need to:
#   1. Parse the string into a Python datetime object
#   2. Convert it to UTC (so all our timestamps are consistent)
#   3. Format it as "1st April 2021 - 9:30 PM UTC" (as per PDF)
# =============================================================================
def parse_and_format_timestamp(ts_string):
    """
    Takes a GitHub ISO timestamp string and returns a human-readable UTC string.

    Example input:  "2021-04-01T09:00:00Z"
    Example output: "1st April 2021 - 9:00 AM UTC"
    """

    # Python's fromisoformat() can't handle "Z" directly (before Python 3.11)
    # So we replace "Z" with "+00:00" which means UTC offset of zero
    ts_string = ts_string.replace("Z", "+00:00")

    # Parse the string into a proper datetime object (with timezone info)
    dt = datetime.fromisoformat(ts_string)

    # Convert to UTC so all stored timestamps are in the same timezone
    dt_utc = dt.astimezone(timezone.utc)

    # --- Build the ordinal suffix for the day (1st, 2nd, 3rd, 4th...) ---
    day = dt_utc.day

    # Special case: 11, 12, 13 always use "th" (not 11st, 12nd, 13rd)
    if 11 <= day <= 13:
        suffix = "th"
    elif day % 10 == 1:
        suffix = "st"
    elif day % 10 == 2:
        suffix = "nd"
    elif day % 10 == 3:
        suffix = "rd"
    else:
        suffix = "th"

    # strftime patterns:
    #   %B  → Full month name (e.g., "April")
    #   %Y  → 4-digit year (e.g., "2021")
    #   %I  → 12-hour clock hour (e.g., "09")
    #   %M  → Minutes (e.g., "30")
    #   %p  → AM or PM
    formatted = dt_utc.strftime(f"{day}{suffix} %B %Y - %I:%M %p UTC")

    return formatted


# =============================================================================
# Helper Function: is_duplicate
#
# WHY: The PDF says we must prevent duplicate entries.
# We use request_id as a unique identifier for each event.
# Before inserting, we check if this request_id already exists.
# =============================================================================
def is_duplicate(request_id):
    """Returns True if an event with this request_id already exists in MongoDB."""
    existing = collection.find_one({"request_id": request_id})
    return existing is not None


# =============================================================================
# Route: GET /
# Serves the main UI page (index.html from the templates/ folder)
# =============================================================================
@app.route("/")
def index():
    return render_template("index.html")


# =============================================================================
# Route: POST /webhook
#
# This is the endpoint we register in GitHub as the webhook URL.
# GitHub will POST to this URL every time a Push, PR, or Merge happens.
#
# STEP 4: Detect event type → Extract fields → Normalize to schema → Save
# =============================================================================
@app.route("/webhook", methods=["POST"])
def webhook():
    """
    Receives GitHub webhook payloads and stores them to MongoDB.

    GitHub tells us what type of event it is via the header:
        X-GitHub-Event: push
        X-GitHub-Event: pull_request
    """

    # Read the event type from GitHub's custom header
    event_type = request.headers.get("X-GitHub-Event", "")

    # Read the JSON body that GitHub sent
    payload = request.json

    # We will build this document and insert it into MongoDB
    document = None

    # -------------------------------------------------------------------------
    # Handle PUSH events
    # X-GitHub-Event: push
    # -------------------------------------------------------------------------
    if event_type == "push":

        # The commit SHA after the push — used as unique request_id
        # "after" is the SHA of the latest commit in this push
        request_id = payload.get("after", "")

        # "pusher" is the person who ran `git push`
        author = payload.get("pusher", {}).get("name", "unknown")

        # "ref" looks like "refs/heads/staging" — we only want "staging"
        ref = payload.get("ref", "refs/heads/unknown")
        to_branch = ref.replace("refs/heads/", "")

        # For PUSH, there is no "from branch" (it's just pushing to one branch)
        # We store None — it won't be shown in the UI message anyway
        from_branch = None

        # Get the timestamp from the latest commit in this push
        head_commit = payload.get("head_commit") or {}
        raw_timestamp = head_commit.get("timestamp", datetime.now(timezone.utc).isoformat())

        # Format the timestamp to the required human-readable format
        timestamp = parse_and_format_timestamp(raw_timestamp)

        # Build the document using the MongoDB schema from the PDF
        document = {
            "request_id": request_id,
            "author": author,
            "action": "PUSH",
            "from_branch": from_branch,
            "to_branch": to_branch,
            "timestamp": timestamp
        }

    # -------------------------------------------------------------------------
    # Handle PULL_REQUEST and MERGE events
    # X-GitHub-Event: pull_request
    #
    # IMPORTANT: Both PR and MERGE come in as "pull_request" events.
    # We tell them apart by checking:
    #   - PR opened:  action == "opened"
    #   - PR merged:  action == "closed" AND pull_request.merged == True
    # -------------------------------------------------------------------------
    elif event_type == "pull_request":

        # GitHub's "action" field inside the payload (not the same as our action)
        # It can be "opened", "closed", "reopened", "synchronize", etc.
        gh_action = payload.get("action", "")

        # The pull_request object contains all the PR details
        pr = payload.get("pull_request", {})

        # The PR number (e.g., 42) — used as unique request_id
        pr_number = payload.get("number", 0)

        # The GitHub user who opened the PR
        author = pr.get("user", {}).get("login", "unknown")

        # head = the branch being merged FROM (the feature branch)
        from_branch = pr.get("head", {}).get("ref", "unknown")

        # base = the branch being merged INTO (e.g., main or master)
        to_branch = pr.get("base", {}).get("ref", "unknown")

        # --- Check for MERGE (brownie points!) ---
        # A merge is when the PR is "closed" AND "merged" is True
        if gh_action == "closed" and pr.get("merged", False):

            # Use "merge_<pr_number>" so it doesn't clash with the PR's request_id
            request_id = f"merge_{pr_number}"

            # merged_at is the timestamp when the merge happened
            raw_timestamp = pr.get("merged_at", datetime.now(timezone.utc).isoformat())
            timestamp = parse_and_format_timestamp(raw_timestamp)

            document = {
                "request_id": request_id,
                "author": author,
                "action": "MERGE",
                "from_branch": from_branch,
                "to_branch": to_branch,
                "timestamp": timestamp
            }

        # --- Check for PULL_REQUEST (newly opened PR) ---
        elif gh_action == "opened":

            # Use the PR number as the unique request_id
            request_id = str(pr_number)

            # created_at is when the PR was opened
            raw_timestamp = pr.get("created_at", datetime.now(timezone.utc).isoformat())
            timestamp = parse_and_format_timestamp(raw_timestamp)

            document = {
                "request_id": request_id,
                "author": author,
                "action": "PULL_REQUEST",
                "from_branch": from_branch,
                "to_branch": to_branch,
                "timestamp": timestamp
            }

        else:
            # We don't care about other PR actions like "synchronize", "labeled", etc.
            return jsonify({"status": "ignored", "reason": f"PR action '{gh_action}' not handled"}), 200

    else:
        # We don't handle events like "issues", "star", "fork", etc.
        return jsonify({"status": "ignored", "reason": f"Event '{event_type}' not handled"}), 200

    # -------------------------------------------------------------------------
    # STEP 5: Insert into MongoDB (with duplicate check)
    # -------------------------------------------------------------------------

    # If for some reason document is still None, something went wrong
    if document is None:
        return jsonify({"status": "error", "reason": "Could not build document"}), 400

    # Check for duplicates before inserting
    # This prevents the same event from being stored twice
    if is_duplicate(document["request_id"]):
        return jsonify({"status": "duplicate", "request_id": document["request_id"]}), 200

    # Insert the document into the "events" collection in MongoDB
    collection.insert_one(document)

    # Return a success response
    return jsonify({"status": "success", "action": document["action"]}), 200


# =============================================================================
# Route: GET /events
#
# The UI calls this every 15 seconds to get the latest events.
# We return all events, sorted newest first.
# We exclude "_id" (MongoDB's ObjectId) because it's not JSON serializable.
# =============================================================================
@app.route("/events", methods=["GET"])
def get_events():
    """
    Returns all stored events as a JSON array, newest first.

    The UI uses this to display formatted messages.
    We limit to the most recent 50 events to keep things fast.
    """

    # find() gets all documents
    # {"_id": 0} means: exclude the _id field (it's a MongoDB ObjectId and not serializable)
    # sort("_id", -1) means: newest first (MongoDB ObjectIds increase over time)
    # limit(50) means: max 50 events
    events = list(
        collection.find({}, {"_id": 0}).sort("_id", -1).limit(50)
    )

    return jsonify(events), 200


# =============================================================================
# Run the Flask development server
# debug=True means Flask restarts automatically when you save changes
# port=5000 is Flask's default port
# =============================================================================
if __name__ == "__main__":
    app.run(debug=True, port=5000)
