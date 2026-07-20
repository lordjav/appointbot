# Service Account for Cloud Run
resource "google_service_account" "cloud_run" {
  project      = google_project.main.project_id
  account_id   = "moto-workshops-runner"
  display_name = "Moto-Workshops Cloud Run Service Account"
  description  = "Service account for the moto-workshops backend Cloud Run service"

  depends_on = [google_project_service.apis]
}

# IAM roles for the service account
resource "google_project_iam_member" "firestore_user" {
  project = google_project.main.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.cloud_run.email}"
}

resource "google_project_iam_member" "vertex_ai_user" {
  project = google_project.main.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.cloud_run.email}"
}

resource "google_project_iam_member" "secret_accessor" {
  project = google_project.main.project_id
  role    = "roles/secretmanager.secretAccessor"
  member  = "serviceAccount:${google_service_account.cloud_run.email}"
}

# Allow Cloud Run to write logs
resource "google_project_iam_member" "log_writer" {
  project = google_project.main.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.cloud_run.email}"
}

# Allow Cloud Run to write metrics
resource "google_project_iam_member" "metric_writer" {
  project = google_project.main.project_id
  role    = "roles/monitoring.metricWriter"
  member  = "serviceAccount:${google_service_account.cloud_run.email}"
}

# Output the service account email
output "service_account_email" {
  value       = google_service_account.cloud_run.email
  description = "Email of the Cloud Run service account"
}
