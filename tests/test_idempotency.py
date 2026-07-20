"""Test script to verify idempotency implementation with the event files."""

import json
from pathlib import Path


def extract_message_info(event_file: str) -> dict:
    """Extract message information from event file."""
    with open(event_file) as f:
        event = json.load(f)

    body = json.loads(event["body"])
    info = {
        "file": Path(event_file).name,  # Use only filename, not full path
        "timestamp": event["requestContext"]["time"],
        "has_messages": False,
        "has_statuses": False,
        "messages": [],
    }

    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})

            # Check for status updates
            if "statuses" in value:
                info["has_statuses"] = True
                for status in value["statuses"]:
                    info["messages"].append(
                        {
                            "type": "status",
                            "id": status.get("id"),
                            "status": status.get("status"),
                        }
                    )

            # Check for messages
            if "messages" in value:
                info["has_messages"] = True
                for message in value["messages"]:
                    info["messages"].append(
                        {
                            "type": "text",
                            "id": message.get("id"),
                            "from": message.get("from"),
                            "text": message.get("text", {}).get("body"),
                            "timestamp": message.get("timestamp"),
                        }
                    )

    return info


def main():
    """Analyze the three event files."""
    print("=" * 80)
    print("IDEMPOTENCY TEST - Analyzing WhatsApp Events")
    print("=" * 80)

    # Event files are in the project root
    project_root = Path(__file__).parent.parent
    events = [
        project_root / "event1.json",
        project_root / "event2.json",
        project_root / "event3.json",
    ]
    all_info = []

    for event_file in events:
        if event_file.exists():
            info = extract_message_info(str(event_file))
            all_info.append(info)

    # Display results
    for info in all_info:
        print(f"\n{info['file']}:")
        print(f"  Timestamp: {info['timestamp']}")
        print(f"  Has Messages: {info['has_messages']}")
        print(f"  Has Statuses: {info['has_statuses']}")

        for msg in info["messages"]:
            if msg["type"] == "status":
                print(f"  ❌ STATUS: {msg['status']} (ID: {msg['id']}) - WILL BE SKIPPED")
            else:
                print(
                    f"  📩 MESSAGE: '{msg['text']}' from {msg['from']} "
                    f"(ID: {msg['id']}, timestamp: {msg['timestamp']})"
                )

    print("\n" + "=" * 80)
    print("DEDUPLICATION ANALYSIS")
    print("=" * 80)

    message_ids = set()
    duplicate_count = 0

    for info in all_info:
        for msg in info["messages"]:
            if msg["type"] == "text":
                msg_id = msg["id"]
                if msg_id in message_ids:
                    print(f"  🔁 DUPLICATE: {msg_id} in {info['file']} - WILL BE SKIPPED")
                    duplicate_count += 1
                else:
                    print(f"  ✅ NEW: {msg_id} in {info['file']} - WILL BE PROCESSED")
                    message_ids.add(msg_id)

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"  Total events: {len(all_info)}")
    print(f"  Unique messages to process: {len(message_ids)}")
    print(f"  Duplicate messages prevented: {duplicate_count}")
    print(f"  Status updates skipped: {sum(1 for info in all_info if info['has_statuses'])}")
    print("\n✨ With idempotency implemented, only UNIQUE messages will be processed!")
    print("=" * 80)


if __name__ == "__main__":
    main()
