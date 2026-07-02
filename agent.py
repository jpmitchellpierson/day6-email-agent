import os
import base64
import json
from anthropic import Anthropic
from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

load_dotenv()

claude = Anthropic()

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


# --- STEP 1: Authenticate with Gmail ---
def authenticate_gmail():
    creds = None

    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                "credentials.json", SCOPES
            )
            creds = flow.run_local_server(port=0)

        with open("token.json", "w") as token:
            token.write(creds.to_json())

    return build("gmail", "v1", credentials=creds)


# --- STEP 2: Fetch recent emails ---
def fetch_emails(service, max_results=10):
    results = service.users().messages().list(
        userId="me",
        maxResults=max_results,
        labelIds=["INBOX"]
    ).execute()

    messages = results.get("messages", [])
    emails = []

    for msg in messages:
        full_msg = service.users().messages().get(
            userId="me",
            id=msg["id"],
            format="full"
        ).execute()

        headers = full_msg["payload"]["headers"]
        subject = next((h["value"] for h in headers if h["name"] == "Subject"), "No Subject")
        sender = next((h["value"] for h in headers if h["name"] == "From"), "Unknown")
        date = next((h["value"] for h in headers if h["name"] == "Date"), "Unknown")

        # Extract body
        body = ""
        payload = full_msg["payload"]

        if "parts" in payload:
            for part in payload["parts"]:
                if part["mimeType"] == "text/plain":
                    data = part["body"].get("data", "")
                    if data:
                        body = base64.urlsafe_b64decode(data).decode("utf-8")
                        break
        elif "body" in payload:
            data = payload["body"].get("data", "")
            if data:
                body = base64.urlsafe_b64decode(data).decode("utf-8")

        emails.append({
            "id": msg["id"],
            "subject": subject,
            "sender": sender,
            "date": date,
            "body": body[:2000]  # cap at 2000 chars to stay within context limits
        })

    return emails


# --- STEP 3: Categorize and prioritize emails ---
def categorize_emails(emails):
    print("\n🤖 Analyzing emails...")

    email_summaries = ""
    for i, email in enumerate(emails):
        email_summaries += f"""
Email {i + 1}:
From: {email['sender']}
Subject: {email['subject']}
Date: {email['date']}
Body preview: {email['body'][:500]}
---"""

    response = claude.messages.create(
        model="claude-opus-4-5",
        max_tokens=2048,
        system="""You are an email assistant that categorizes and prioritizes emails.

For each email return a JSON array with this structure:
[
  {
    "email_index": 1,
    "category": "action_required|follow_up|informational|newsletter|spam",
    "priority": "high|medium|low",
    "summary": "one sentence summary",
    "suggested_action": "what to do with this email"
  }
]

Return only valid JSON, nothing else.""",
        messages=[{
            "role": "user",
            "content": f"Categorize these emails:\n{email_summaries}"
        }]
    )

    try:
        text = response.content[0].text
        text = text.replace("```json", "").replace("```", "").strip()
        return json.loads(text)
    except json.JSONDecodeError:
        print("Raw response:", response.content[0].text)
        return []

# --- STEP 4: Draft a reply ---
def draft_reply(email, instruction):
    response = claude.messages.create(
        model="claude-opus-4-5",
        max_tokens=1024,
        system="""You are an email assistant that drafts professional but natural replies.
Keep replies concise and clear. Do not use filler phrases or overly formal language.
Do not include a subject line — just the body of the reply.""",
        messages=[{
            "role": "user",
            "content": f"""Draft a reply to this email based on the instruction below.

Original email:
From: {email['sender']}
Subject: {email['subject']}
Body: {email['body']}

Instruction: {instruction}"""
        }]
    )

    return response.content[0].text


# --- STEP 5: Interactive session ---
def run_email_agent():
    print("\n🤖 Email Agent — Day 6")
    print("Connecting to Gmail...")

    service = authenticate_gmail()
    print("✅ Connected to Gmail")

    emails = fetch_emails(service, max_results=10)
    print(f"📬 Fetched {len(emails)} emails")

    categorized = categorize_emails(emails)

    print("\n📋 Inbox Summary:")
    print("=" * 60)
    for item in categorized:
        idx = item["email_index"] - 1
        if idx < len(emails):
            email = emails[idx]
            priority_emoji = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(item["priority"], "⚪")
            print(f"\n{priority_emoji} [{item['category'].upper()}] Email {item['email_index']}")
            print(f"   From: {email['sender']}")
            print(f"   Subject: {email['subject']}")
            print(f"   Summary: {item['summary']}")
            print(f"   Suggested action: {item['suggested_action']}")

    print("\n" + "=" * 60)
    print("\nOptions:")
    print("  Type a number (1-10) to draft a reply to that email")
    print("  Type 'quit' to exit\n")

    while True:
        user_input = input("Your choice: ").strip()

        if user_input.lower() in ["quit", "exit", "q"]:
            print("Goodbye!")
            break

        if user_input.isdigit():
            idx = int(user_input) - 1
            if 0 <= idx < len(emails):
                email = emails[idx]
                print(f"\nDrafting reply to: {email['subject']}")
                instruction = input("How should I reply? ").strip()

                if instruction:
                    draft = draft_reply(email, instruction)
                    print("\n📝 Draft Reply:")
                    print("=" * 60)
                    print(draft)
                    print("\n")
            else:
                print("Invalid email number. Try again.")
        else:
            print("Type a number or 'quit'")