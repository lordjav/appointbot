# Artifact Registry for Docker images
resource "google_artifact_registry_repository" "main" {
  project       = google_project.main.project_id
  location      = var.region
  repository_id = "moto-workshops"
  format        = "DOCKER"
  description   = "Docker repository for moto-workshops backend"

  labels = {
    app = "moto-workshops"
  }

  depends_on = [google_project_service.apis]
}

# Cloud Run Service
resource "google_cloud_run_v2_service" "main" {
  project  = google_project.main.project_id
  name     = "moto-workshops-backend"
  location = var.region

  template {
    service_account = google_service_account.cloud_run.email

    scaling {
      min_instance_count = 0
      max_instance_count = 10
    }

    containers {
      # Backend image - update tag for new deployments
      image = "${var.region}-docker.pkg.dev/${google_project.main.project_id}/moto-workshops/backend:v1"

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle = true  # Scale to zero
      }

      # Environment variables from secrets
      env {
        name  = "GCP_PROJECT_ID"
        value = google_project.main.project_id
      }

      env {
        name  = "GCP_REGION"
        value = var.region
      }

      env {
        name  = "APP_ENV"
        value = "production"
      }

      env {
        name  = "LOG_LEVEL"
        value = "INFO"
      }

      env {
        name = "META_WHATSAPP_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.meta_whatsapp_token.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "META_VERIFY_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.meta_verify_token.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "META_APP_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.meta_app_secret.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "META_PHONE_NUMBER_ID"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.meta_phone_number_id.secret_id
            version = "latest"
          }
        }
      }

      env {
        name  = "META_WHATSAPP_API_BASE"
        value = "https://graph.facebook.com/v18.0"
      }

      env {
        name = "GOOGLE_CALENDAR_CREDENTIALS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.google_calendar_credentials.secret_id
            version = "latest"
          }
        }
      }

      # Startup/liveness probes
      startup_probe {
        http_get {
          path = "/health"
          port = 8080
        }
        initial_delay_seconds = 5
        timeout_seconds       = 3
        period_seconds        = 10
        failure_threshold     = 3
      }

      liveness_probe {
        http_get {
          path = "/health"
          port = 8080
        }
        timeout_seconds   = 3
        period_seconds    = 30
        failure_threshold = 3
      }
    }

    # Maximum request timeout
    timeout = "60s"
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  depends_on = [
    google_project_service.apis,
    google_secret_manager_secret_version.meta_whatsapp_token_initial,
    google_secret_manager_secret_version.meta_verify_token_initial,
    google_secret_manager_secret_version.meta_phone_number_id_initial,
    google_secret_manager_secret_version.google_calendar_credentials_initial,
  ]
}

# Allow unauthenticated access (for WhatsApp webhook)
resource "google_cloud_run_v2_service_iam_member" "public_access" {
  project  = google_project.main.project_id
  location = google_cloud_run_v2_service.main.location
  name     = google_cloud_run_v2_service.main.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# Output Cloud Run URL
output "cloud_run_url" {
  value       = google_cloud_run_v2_service.main.uri
  description = "URL of the Cloud Run service"
}

output "artifact_registry_repository" {
  value       = "${var.region}-docker.pkg.dev/${google_project.main.project_id}/${google_artifact_registry_repository.main.repository_id}"
  description = "Artifact Registry repository path"
}
