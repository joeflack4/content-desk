variable "project" {
  description = "The Google Cloud project's id"
  type        = string
}

variable "region" {
  description = "The region of the Cloud Run service. The queue and the job go there too"
  type        = string
  default     = "us-central1"
}

variable "app_url" {
  description = "The app's address, exactly as in the repo's variable APP_URL"
  type        = string

  validation {
    condition     = can(regex("^https://[^/]+$", var.app_url))
    error_message = "Write it as https://host, without a path or a slash at the end."
  }
}

variable "runtime_account" {
  description = "The email of the service account that the app runs as (the repo's variable GCP_RUN_AS)"
  type        = string
}

variable "schedule" {
  description = "When the daily job runs, as cron writes it, in UTC"
  type        = string
  default     = "17 6 * * *"
}
