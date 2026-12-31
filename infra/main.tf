# What Google Cloud needs so that the web version sends waiting changes when no page is open. See docs/web.md.
# Only new things: the Cloud Run service and everything else that exists isn't touched. State is kept in this folder.
terraform {
  required_version = ">= 1.13"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
  }
}

provider "google" {
  project = var.project
  region  = var.region
}

resource "google_project_service" "tasks" {
  service            = "cloudtasks.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "scheduler" {
  service            = "cloudscheduler.googleapis.com"
  disable_on_destroy = false
}

resource "google_cloud_tasks_queue" "send" {
  name     = "content-desk-send"
  location = var.region

  rate_limits {
    max_dispatches_per_second = 1
    max_concurrent_dispatches = 3
  }

  # About 15 minutes of retries. What still waits then goes with the daily job
  retry_config {
    max_attempts  = 6
    min_backoff   = "30s"
    max_backoff   = "600s"
    max_doublings = 4
  }

  depends_on = [google_project_service.tasks]
}

# Only says who calls. It has no role anywhere: the app itself checks that a call carries its token
resource "google_service_account" "caller" {
  account_id   = "content-desk-tasks"
  display_name = "Content Desk: calls from Cloud Tasks and Cloud Scheduler"
}

resource "google_cloud_tasks_queue_iam_member" "app_adds_tasks" {
  name     = google_cloud_tasks_queue.send.name
  location = google_cloud_tasks_queue.send.location
  role     = "roles/cloudtasks.enqueuer"
  member   = "serviceAccount:${var.runtime_account}"
}

# So that the app may put the caller's name on a task. For this one account only
resource "google_service_account_iam_member" "app_names_caller" {
  service_account_id = google_service_account.caller.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${var.runtime_account}"
}

resource "google_cloud_scheduler_job" "daily" {
  name             = "content-desk-daily-send"
  description      = "Sends what still waits"
  region           = var.region
  schedule         = var.schedule
  time_zone        = "Etc/UTC"
  attempt_deadline = "120s"

  retry_config {
    retry_count          = 2
    min_backoff_duration = "300s"
  }

  http_target {
    uri         = "${var.app_url}/api/internal/daily"
    http_method = "POST"
    headers     = { "Content-Type" = "application/json" }
    body        = base64encode("{}")

    oidc_token {
      service_account_email = google_service_account.caller.email
      audience              = var.app_url
    }
  }

  depends_on = [google_project_service.scheduler]
}
