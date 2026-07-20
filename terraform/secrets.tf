# Variables for secrets
variable "meta_whatsapp_token" {
  description = "WhatsApp Business API Token"
  type        = string
  sensitive   = true
}

variable "meta_verify_token" {
  description = "Webhook verification token"
  type        = string
  sensitive   = true
}

variable "meta_app_secret" {
  description = "Meta App Secret for webhook signature verification"
  type        = string
  sensitive   = true
}

variable "meta_phone_number_id" {
  description = "WhatsApp Phone Number ID"
  type        = string
  sensitive   = true
}

variable "google_calendar_credentials_json" {
  description = "Google Calendar service account credentials JSON"
  type        = string
  sensitive   = true
}

# Meta WhatsApp Token
resource "google_secret_manager_secret" "meta_whatsapp_token" {
  project   = google_project.main.project_id
  secret_id = "meta-whatsapp-token"

  replication {
    auto {}
  }

  labels = {
    app = "moto-workshops"
  }

  depends_on = [google_project_service.apis]
}

# Create initial empty version (placeholder)
resource "google_secret_manager_secret_version" "meta_whatsapp_token_initial" {
  secret      = google_secret_manager_secret.meta_whatsapp_token.id
  secret_data = var.meta_whatsapp_token
}

# Meta Verify Token
resource "google_secret_manager_secret" "meta_verify_token" {
  project   = google_project.main.project_id
  secret_id = "meta-verify-token"

  replication {
    auto {}
  }

  labels = {
    app = "moto-workshops"
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "meta_verify_token_initial" {
  secret      = google_secret_manager_secret.meta_verify_token.id
  secret_data = var.meta_verify_token
}

# Meta App Secret
resource "google_secret_manager_secret" "meta_app_secret" {
  project   = google_project.main.project_id
  secret_id = "meta-app-secret"

  replication {
    auto {}
  }

  labels = {
    app = "moto-workshops"
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "meta_app_secret_initial" {
  secret      = google_secret_manager_secret.meta_app_secret.id
  secret_data = var.meta_app_secret
}

# Meta Phone Number ID
resource "google_secret_manager_secret" "meta_phone_number_id" {
  project   = google_project.main.project_id
  secret_id = "meta-phone-number-id"

  replication {
    auto {}
  }

  labels = {
    app = "moto-workshops"
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "meta_phone_number_id_initial" {
  secret      = google_secret_manager_secret.meta_phone_number_id.id
  secret_data = var.meta_phone_number_id
}

# Google Calendar Credentials (Service Account JSON)
resource "google_secret_manager_secret" "google_calendar_credentials" {
  project   = google_project.main.project_id
  secret_id = "google-calendar-credentials"

  replication {
    auto {}
  }

  labels = {
    app = "moto-workshops"
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "google_calendar_credentials_initial" {
  secret      = google_secret_manager_secret.google_calendar_credentials.id
  secret_data = var.google_calendar_credentials_json
}

# Output secret names for reference
output "secrets" {
  value = {
    meta_whatsapp_token         = google_secret_manager_secret.meta_whatsapp_token.secret_id
    meta_verify_token           = google_secret_manager_secret.meta_verify_token.secret_id
    meta_app_secret             = google_secret_manager_secret.meta_app_secret.secret_id
    meta_phone_number_id        = google_secret_manager_secret.meta_phone_number_id.secret_id
    google_calendar_credentials = google_secret_manager_secret.google_calendar_credentials.secret_id
  }
  description = "Secret Manager secret names"
}
