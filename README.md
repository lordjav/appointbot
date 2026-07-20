# AppointBot

A multilingual WhatsApp appointment-booking bot built with Python, AWS, GCP, and Google Calendar.

> **Demo project.** Treat this repository as a reference implementation. Review its security, privacy, operational, and cloud settings before using it in production.

AppointBot detects English and Spanish for each conversation. It supports generic locations and services, rather than a particular business vertical.

## Architecture

| Layer | Technology |
| --- | --- |
| Messaging | WhatsApp Business API webhooks |
| Runtime | Python 3.12 on AWS Lambda or GCP |
| AI | AWS Bedrock / Strands Agents SDK |
| Data | DynamoDB or Firestore |
| Calendar | Google Calendar API |
| Reminders | EventBridge Scheduler + Lambda |
| Deployment | AWS SAM, Terraform, and CodeBuild |

## Quick start

1. Create a virtual environment and install development dependencies:

   ```bash
   uv venv && source .venv/bin/activate
   uv pip install -e ".[dev]"
   ```

2. Copy `.env.example` to `.env`, replacing every `REPLACE_ME` value with credentials from accounts you control. Do not commit `.env` or credential JSON files.
3. Set `TIMEZONE` for your business. The example is `America/Bogota`.
4. Run the test suite:

   ```bash
   pytest
   ```

## Deployment

AWS is the primary example. The SAM template and CodeBuild definition use one `production` demo environment and resource names prefixed with `appointbot-demo`. The Terraform configuration includes AWS and GCP building blocks. Supply your own cloud accounts, Meta WhatsApp settings, and Google Calendar credentials before deploying.

The deployment scripts create real cloud resources when run with valid credentials. Review their IAM permissions and costs first.

## Example data

The seed and simulation scripts use fictional `Example Services` locations and services. Replace them with your own data before deployment.

## License

MIT. See [LICENSE](LICENSE).
