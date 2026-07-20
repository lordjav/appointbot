# AppointBot conversation simulation

Use `scripts/simulate_appointbot_conversations.py` only against infrastructure and test credentials that you control. Configure its `APPOINTBOT_TEST_*` environment variables locally; do not commit them.

Verify at least these flows with fictional Example Services data:

- Book an appointment in English.
- Book an appointment in Spanish.
- List, reschedule, and cancel an appointment.
- Request a location and service list.
- Confirm that a language stays consistent during one conversation.

Run a dry simulation first:

```bash
python scripts/simulate_appointbot_conversations.py --dry-run
```
