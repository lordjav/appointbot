terraform {
  required_version = ">= 1.5.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 5.0"
    }
  }
}

# Variables
variable "project_id" {
  description = "GCP Project ID"
  type        = string
}

variable "project_name" {
  description = "Display name for the GCP project"
  type        = string
  default     = "Moto-Workshops Backend"
}

variable "region" {
  description = "GCP region for resources"
  type        = string
  default     = "us-central1"
}

variable "billing_account" {
  description = "Billing account ID for the project"
  type        = string
}

variable "org_id" {
  description = "Organization ID (optional, leave empty for standalone project)"
  type        = string
  default     = ""
}

# Create GCP Project from scratch
resource "google_project" "main" {
  name            = var.project_name
  project_id      = var.project_id
  billing_account = var.billing_account
  org_id          = var.org_id != "" ? var.org_id : null

  labels = {
    environment = "production"
    app         = "moto-workshops"
  }
}

# Enable required APIs
resource "google_project_service" "apis" {
  for_each = toset([
    "run.googleapis.com",           # Cloud Run
    "firestore.googleapis.com",     # Firestore
    "secretmanager.googleapis.com", # Secret Manager
    "aiplatform.googleapis.com",    # Vertex AI
    "calendar-json.googleapis.com", # Google Calendar API
    "iam.googleapis.com",           # IAM
    "cloudresourcemanager.googleapis.com",
    "artifactregistry.googleapis.com",
  ])

  project            = google_project.main.project_id
  service            = each.key
  disable_on_destroy = false

  depends_on = [google_project.main]
}

# Provider configuration
provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}

# Outputs
output "project_id" {
  value       = google_project.main.project_id
  description = "The project ID"
}

output "project_number" {
  value       = google_project.main.number
  description = "The project number"
}
