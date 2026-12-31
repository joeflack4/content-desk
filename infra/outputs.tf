# For the repo's variables of the same names, which turn sending in the background on
output "TASKS_QUEUE" {
  value = google_cloud_tasks_queue.send.id
}

output "TASKS_ACCOUNT" {
  value = google_service_account.caller.email
}
