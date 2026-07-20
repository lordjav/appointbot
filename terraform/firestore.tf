# Firestore Database (Native Mode)
resource "google_firestore_database" "main" {
  project     = google_project.main.project_id
  name        = "(default)"
  location_id = var.region
  type        = "FIRESTORE_NATIVE"

  # Enable point-in-time recovery
  point_in_time_recovery_enablement = "POINT_IN_TIME_RECOVERY_ENABLED"

  # Delete protection for production
  delete_protection_state = "DELETE_PROTECTION_ENABLED"

  depends_on = [google_project_service.apis]
}

# Firestore indexes for common queries
# Index for appointments by user
resource "google_firestore_index" "appointments_by_user" {
  project    = google_project.main.project_id
  database   = google_firestore_database.main.name
  collection = "appointments"

  fields {
    field_path = "user_id"
    order      = "ASCENDING"
  }
  fields {
    field_path = "scheduled_time"
    order      = "DESCENDING"
  }

  depends_on = [google_firestore_database.main]
}

# Index for appointments by workshop and time
resource "google_firestore_index" "appointments_by_workshop" {
  project    = google_project.main.project_id
  database   = google_firestore_database.main.name
  collection = "appointments"

  fields {
    field_path = "workshop_id"
    order      = "ASCENDING"
  }
  fields {
    field_path = "scheduled_time"
    order      = "ASCENDING"
  }
  fields {
    field_path = "status"
    order      = "ASCENDING"
  }

  depends_on = [google_firestore_database.main]
}

# Index for appointments by mechanic and time
resource "google_firestore_index" "appointments_by_mechanic" {
  project    = google_project.main.project_id
  database   = google_firestore_database.main.name
  collection = "appointments"

  fields {
    field_path = "mechanic_id"
    order      = "ASCENDING"
  }
  fields {
    field_path = "scheduled_time"
    order      = "ASCENDING"
  }
  fields {
    field_path = "status"
    order      = "ASCENDING"
  }

  depends_on = [google_firestore_database.main]
}

# Output Firestore database name
output "firestore_database" {
  value       = google_firestore_database.main.name
  description = "Firestore database name"
}
