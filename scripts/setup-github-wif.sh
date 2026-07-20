#!/bin/bash
# Script to configure Workload Identity Federation for GitHub Actions
# Run this script once to set up the connection between GitHub and GCP

set -e

# ==========================================
# CONFIGURATION - Update these values
# ==========================================
PROJECT_ID="REPLACE_ME"
GITHUB_ORG="lordjav"  # Your GitHub organization or username
GITHUB_REPO="appointbot"     # Your repository name
REGION="us-central1"
SERVICE_ACCOUNT_NAME="github-actions-runner"

# ==========================================
# DO NOT MODIFY BELOW THIS LINE
# ==========================================

echo "🔧 Configuring Workload Identity Federation for GitHub Actions"
echo "Project: $PROJECT_ID"
echo "GitHub: $GITHUB_ORG/$GITHUB_REPO"
echo ""

# Enable required APIs
echo "📦 Enabling required APIs..."
gcloud services enable iamcredentials.googleapis.com --project="$PROJECT_ID"
gcloud services enable cloudresourcemanager.googleapis.com --project="$PROJECT_ID"

# Create the service account for GitHub Actions
echo "👤 Creating service account..."
gcloud iam service-accounts create "$SERVICE_ACCOUNT_NAME" \
    --display-name="GitHub Actions Runner" \
    --project="$PROJECT_ID" 2>/dev/null || echo "  Service account already exists"

SERVICE_ACCOUNT_EMAIL="${SERVICE_ACCOUNT_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

# Grant necessary roles to the service account
echo "🔑 Granting roles to service account..."
ROLES=(
    "roles/run.admin"
    "roles/iam.serviceAccountUser"
    "roles/artifactregistry.writer"
    "roles/storage.admin"
)

for role in "${ROLES[@]}"; do
    gcloud projects add-iam-policy-binding "$PROJECT_ID" \
        --member="serviceAccount:${SERVICE_ACCOUNT_EMAIL}" \
        --role="$role" \
        --condition=None \
        --quiet
    echo "  ✓ Granted $role"
done

# Create Workload Identity Pool
echo "🏊 Creating Workload Identity Pool..."
POOL_NAME="github-pool"
gcloud iam workload-identity-pools create "$POOL_NAME" \
    --location="global" \
    --display-name="GitHub Actions Pool" \
    --project="$PROJECT_ID" 2>/dev/null || echo "  Pool already exists"

# Create Workload Identity Provider
echo "🔗 Creating Workload Identity Provider..."
PROVIDER_NAME="github-provider"
gcloud iam workload-identity-pools providers create-oidc "$PROVIDER_NAME" \
    --location="global" \
    --workload-identity-pool="$POOL_NAME" \
    --display-name="GitHub Provider" \
    --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository,attribute.repository_owner=assertion.repository_owner" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --project="$PROJECT_ID" 2>/dev/null || echo "  Provider already exists"

# Get the full provider name
WORKLOAD_IDENTITY_PROVIDER="projects/$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')/locations/global/workloadIdentityPools/${POOL_NAME}/providers/${PROVIDER_NAME}"

# Allow GitHub repo to impersonate the service account
echo "🔐 Configuring service account impersonation..."
gcloud iam service-accounts add-iam-policy-binding "${SERVICE_ACCOUNT_EMAIL}" \
    --project="$PROJECT_ID" \
    --role="roles/iam.workloadIdentityUser" \
    --member="principalSet://iam.googleapis.com/projects/$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')/locations/global/workloadIdentityPools/${POOL_NAME}/attribute.repository/${GITHUB_ORG}/${GITHUB_REPO}"

echo ""
echo "✅ Configuration complete!"
echo ""
echo "=========================================="
echo "Add these secrets to your GitHub repository:"
echo "=========================================="
echo ""
echo "GCP_PROJECT_ID:      $PROJECT_ID"
echo "WIF_PROVIDER:        $WORKLOAD_IDENTITY_PROVIDER"
echo "WIF_SERVICE_ACCOUNT: $SERVICE_ACCOUNT_EMAIL"
echo ""
echo "Go to: https://github.com/${GITHUB_ORG}/${GITHUB_REPO}/settings/secrets/actions"
echo ""
