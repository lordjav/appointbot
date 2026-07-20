# Moto-Workshops Terraform Infrastructure

This directory contains Terraform configurations to deploy the complete GCP infrastructure for the Moto-Workshops backend.

## Prerequisites

1. **Terraform CLI** (v1.5+): [Install Terraform](https://developer.hashicorp.com/terraform/install)
2. **Google Cloud SDK**: [Install gcloud](https://cloud.google.com/sdk/docs/install)
3. **GCP Billing Account**: Required for project creation

## Quick Start

### 1. Authenticate with GCP

```bash
# Login to GCP
gcloud auth login
gcloud auth application-default login
```

### 2. Configure Variables

```bash
# Copy example file
cp terraform.tfvars.example terraform.tfvars

# Edit with your values:
# - project_id: Unique project ID
# - billing_account: Your billing account ID
# - meta_whatsapp_token: WhatsApp API token
# - meta_verify_token: Webhook verification token
# - meta_phone_number_id: WhatsApp phone number ID
# - google_calendar_credentials_json: Calendar service account JSON
```

### 3. Deploy Infrastructure

```bash
# Initialize Terraform
terraform init

# Preview changes
terraform plan

# Apply changes (secrets are created with real values!)
terraform apply
```

> **Note**: All secrets are now configured via `terraform.tfvars` and deployed with real values on the first apply. No need to update them manually afterwards!

## Resources Created

| Resource | Description |
|----------|-------------|
| GCP Project | New project with billing enabled |
| Cloud Run | Serverless container service |
| Firestore | Native mode database with indexes |
| Secret Manager | Secure storage for API credentials |
| IAM | Service account with minimal permissions |
| Artifact Registry | Docker image repository |

## Outputs

After `terraform apply`, you'll see:

- `cloud_run_url`: URL for your backend service
- `service_account_email`: Email for the Cloud Run service account
- `artifact_registry_repository`: Path for pushing Docker images

## Deploying the Application

```bash
# Build and push Docker image
docker build -t us-central1-docker.pkg.dev/YOUR_PROJECT/moto-workshops/backend:latest .
docker push us-central1-docker.pkg.dev/YOUR_PROJECT/moto-workshops/backend:latest

# Update Cloud Run to use new image
gcloud run deploy moto-workshops-backend \
  --image=us-central1-docker.pkg.dev/YOUR_PROJECT/moto-workshops/backend:latest \
  --region=us-central1
```

## Cleanup

To destroy all resources:

```bash
terraform destroy
```

⚠️ **Warning**: This will delete all data including Firestore databases.
